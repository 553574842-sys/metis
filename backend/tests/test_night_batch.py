from datetime import timedelta

import pytest
from sqlalchemy import select

from app import night_batch, pipeline
from app.adapters import ProcessingError
from app.config import settings
from app.db import now, utc
from app.jobs import process_job, due_jobs
from app.models import Creator, Job, Work


def setup_batch(db, monkeypatch, maximum=10, items=None):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')
    monkeypatch.setattr(settings, 'ai_provider', 'minimax')
    monkeypatch.setattr(settings, 'cloud_calls_enabled', True)
    creator = Creator(platform='douyin', platform_creator_id='fixture-public-creator', display_name='fixture',
                      profile_url='', normalized_profile_url='fixture:night', source_mode='real', tracking_state='tracking')
    db.add(creator); db.commit()
    entries = items if items is not None else [{'platform_work_id': str(7000000000000000000+i), 'content_type': 'video'} for i in range(25)]
    class Adapter:
        def list_creator_works(self, identity, cursor=None):
            return {'works': entries, 'next_cursor': None, 'coverage_state': 'platform_returned_end_not_completeness_proof'}
    monkeypatch.setattr(night_batch, 'adapter_for', lambda *args: Adapter())
    batch = night_batch.create(db, creator, maximum)
    return creator, batch


def test_limit_ten_skips_images_duplicates_and_existing_content(db, monkeypatch):
    entries = [{'platform_work_id':str(7000000000000000000+i),'content_type':'image' if i<5 else 'video'} for i in range(30)]
    creator,batch=setup_batch(db,monkeypatch,items=entries+entries)
    existing=Work(creator_id=creator.id,platform='douyin',platform_work_id=entries[5]['platform_work_id'],
                  title='已确认标题',body_text='逐字保留',source_mode='manual',processing_state='completed')
    db.add(existing);db.commit()
    process_job(batch.id);db.expire_all()
    batch=db.get(Job,batch.id)
    assert len(batch.payload['selected_work_ids'])==10
    assert len(set(batch.payload['selected_platform_ids']))==10
    assert existing.platform_work_id not in batch.payload['selected_platform_ids']
    assert db.get(Work,existing.id).body_text=='逐字保留'
    captures=list(db.scalars(select(Job).where(Job.job_type=='capture')))
    assert len(captures)==10 and all(job.payload['batch_id']==batch.id for job in captures)
    times=sorted(utc(job.next_retry_at) for job in captures)
    assert (times[-1]-times[0]).total_seconds()>=540
    assert db.get(Creator,creator.id).next_check_at is None


def test_repeated_start_cannot_authorize_another_ten(db,monkeypatch):
    creator,batch=setup_batch(db,monkeypatch)
    assert night_batch.create(db,creator).id==batch.id
    with pytest.raises(ProcessingError):night_batch.create(db,creator,5)
    assert len(list(db.scalars(select(Job).where(Job.job_type=='night_batch'))))==1


@pytest.mark.parametrize('maximum',[0,11,-1,True])
def test_invalid_limit_rejected(db,monkeypatch,maximum):
    with pytest.raises(ProcessingError) as error:setup_batch(db,monkeypatch,maximum)
    assert error.value.code=='BATCH_LIMIT_INVALID'


def test_deadline_cancels_before_any_download_or_model_call(db,monkeypatch):
    _,batch=setup_batch(db,monkeypatch)
    process_job(batch.id);db.expire_all();batch=db.get(Job,batch.id)
    batch.payload={**batch.payload,'deadline':(now()-timedelta(seconds=1)).isoformat()}
    capture=db.scalar(select(Job).where(Job.job_type=='capture'))
    db.commit()
    calls=[]
    monkeypatch.setattr(pipeline,'capture',lambda *args:calls.append(True))
    process_job(capture.id);db.expire_all()
    assert not calls and db.get(Job,capture.id).state=='canceled'
    assert db.get(Work,capture.work_id).processing_state=='canceled'


def test_verification_requirement_pauses_other_videos(db,monkeypatch):
    _,batch=setup_batch(db,monkeypatch)
    process_job(batch.id);db.expire_all()
    capture=db.scalar(select(Job).where(Job.job_type=='capture'))
    calls=[]
    def restricted(*args):
        calls.append(True)
        raise ProcessingError('PLATFORM_VERIFICATION_REQUIRED','人工验证',False,severe=True)
    monkeypatch.setattr(pipeline,'capture',restricted)
    process_job(capture.id);db.expire_all()
    assert calls==[True] and db.get(Job,batch.id).state=='blocked'
    assert not due_jobs(db,types=['capture'])
    assert all(job.state=='blocked' for job in db.scalars(select(Job).where(Job.job_type=='capture')))


def test_rate_limit_applies_to_remaining_capture_requests(db,monkeypatch):
    _,batch=setup_batch(db,monkeypatch)
    process_job(batch.id);db.expire_all()
    captures=list(db.scalars(select(Job).where(Job.job_type=='capture').order_by(Job.created_at)))
    calls=[]
    def limited(*args):
        calls.append(True)
        raise ProcessingError('PLATFORM_RATE_LIMITED','限流',True,1200)
    monkeypatch.setattr(pipeline,'capture',limited)
    process_job(captures[0].id)
    db.expire_all();second=db.get(Job,captures[1].id);second.next_retry_at=now();db.commit()
    process_job(second.id);db.expire_all()
    assert calls==[True]
    assert db.get(Job,second.id).state=='waiting'
    assert utc(db.get(Job,second.id).next_retry_at)>now()+timedelta(seconds=1100)


def test_brain_waits_for_all_video_generation_jobs(db,monkeypatch):
    creator,batch=setup_batch(db,monkeypatch)
    process_job(batch.id);db.expire_all();batch=db.get(Job,batch.id)
    work_id=batch.payload['selected_work_ids'][0]
    brain=pipeline.enqueue(db,'brain:fixture','brain_sync',creator.id,work_id,{'batch_id':batch.id})
    db.commit()
    assert brain.id not in due_jobs(db)
    for child in db.scalars(select(Job).where(Job.job_type=='capture')):child.state='completed'
    db.commit()
    assert brain.id in due_jobs(db)


def test_stop_cancels_queued_work_but_preserves_completed_knowledge(db,monkeypatch):
    _,batch=setup_batch(db,monkeypatch)
    process_job(batch.id);db.expire_all();batch=db.get(Job,batch.id)
    work=db.get(Work,batch.payload['selected_work_ids'][0]);work.processing_state='completed'
    db.commit()
    night_batch.stop(db,batch)
    assert work.processing_state=='completed'
    assert night_batch.summary(db,batch)['phase']=='stopped'
    assert not due_jobs(db,types=['capture'])


def test_admin_api_rejects_over_ten_and_reports_scope(client,db,monkeypatch):
    creator,batch=setup_batch(db,monkeypatch)
    assert client.post('/api/v1/night-batches',json={'creator_id':creator.id,'maximum':11}).status_code==422
    response=client.post('/api/v1/night-batches',json={'creator_id':creator.id,'maximum':10})
    assert response.status_code==200 and response.json()['id']==batch.id
    assert client.get('/api/v1/night-batches').json()['items'][0]['maximum']==10
    assert client.post('/api/v1/night-batches/'+batch.id+'/stop').json()['phase']=='stopped'
