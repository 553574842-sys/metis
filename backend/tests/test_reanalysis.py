from datetime import timedelta
import pytest
from sqlalchemy import select, func
from app.db import now
from app.models import Creator, Work, Job, Attempt
from app.pipeline import enqueue


@pytest.mark.parametrize('state', ['blocked', 'exhausted'])
def test_manual_reanalysis_can_retry_again_without_losing_failure_history(db, client, state):
    owner = Creator(platform='douyin', profile_url='', normalized_profile_url='manual:retry',
                    display_name='重试测试', source_mode='manual', tracking_state='stopped')
    db.add(owner); db.flush()
    work = Work(creator_id=owner.id, platform='douyin', title='解析失败作品', body_text='保留原文',
                source_mode='manual', processing_state='failed_retryable', version=1,
                media_context={'transcript_segments': [{'text_original': '已有转写'}]})
    db.add(work); db.flush()
    previous = enqueue(db, f'analyze:{work.id}:2', 'analyze', owner.id, work.id, {'reanalysis': True})
    previous.state, previous.attempt_count = state, 4
    previous.last_error_code = 'AI_REFERENCE_INVALID'
    previous.next_retry_at = now() + timedelta(hours=24)
    db.add(Attempt(job_id=previous.id, attempt_no=3, error_category='AI_REFERENCE_INVALID'))
    db.commit()
    original_context = dict(work.media_context)

    result = client.post(f'/api/v1/works/{work.id}/reanalyze')
    assert result.status_code == 200
    identity = result.json()['job_id']
    assert identity != previous.id
    assert client.post(f'/api/v1/works/{work.id}/reanalyze').json()['job_id'] == identity
    db.expire_all()
    assert previous.state == 'canceled' and previous.next_retry_at is None
    assert previous.attempt_count == 4 and previous.last_error_code == 'AI_REFERENCE_INVALID'
    assert db.scalar(select(func.count()).select_from(Attempt).where(Attempt.job_id == previous.id)) == 1
    assert work.processing_state == 'pending_analysis' and work.media_context == original_context
    assert db.get(Job, identity).payload == {'reanalysis': True}

    retried = db.get(Job, identity)
    retried.state, work.processing_state = 'exhausted', 'failed_retryable'
    db.commit()
    again = client.post(f'/api/v1/works/{work.id}/reanalyze')
    assert again.status_code == 200 and again.json()['job_id'] not in {identity, previous.id}
    db.expire_all()
    assert retried.state == 'canceled'
    assert db.scalar(select(func.count()).select_from(Job).where(Job.work_id == work.id, Job.state == 'queued')) == 1


@pytest.mark.parametrize('state', ['queued', 'running', 'waiting'])
def test_manual_reanalysis_reuses_an_active_job(db, client, state):
    owner = Creator(platform='douyin', profile_url='', normalized_profile_url='manual:active',
                    display_name='已有任务', source_mode='manual', tracking_state='stopped')
    db.add(owner); db.flush()
    work = Work(creator_id=owner.id, platform='douyin', title='已有解析任务', source_mode='manual')
    db.add(work); db.flush()
    job = enqueue(db, 'active-parse', 'analyze', owner.id, work.id)
    job.state = state
    db.commit()
    assert client.post(f'/api/v1/works/{work.id}/reanalyze').json()['job_id'] == job.id
    assert db.scalar(select(func.count()).select_from(Job).where(Job.work_id == work.id)) == 1
