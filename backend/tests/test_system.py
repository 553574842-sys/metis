import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import pytest
from sqlalchemy import select, func, update, create_engine
from fastapi.testclient import TestClient
from app.config import settings
from app.db import now, utc, Session
from app.models import Creator, Work, Knowledge, Job, Scan, Analysis, Alert, Attempt, Asset, Key, Segment, Embedding
from app.adapters import parse_profile, content_whitelist, ProcessingError, RestrictedAdapter
from app.main import app, add_creator
from app.schemas import CreatorInput
from app.jobs import run_until_idle, process_job, schedule, failure, recover, RETRY_DELAYS
from app.pipeline import enqueue, enqueue_scan, assert_owner, analyze, validate_output
from app.knowledge import daily_report, search, compare
from app.providers import MockProvider, CloudProvider
from app.media import clean_video, under
from app.backup import create_backup, restore_backup


def creator(db, identity='test', platform='douyin'):
    row, _ = add_creator(db,CreatorInput(profile_url=f'https://example.invalid/mock/{platform}/user/{identity}',display_name='演示 · '+identity))
    return row


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_minimax_long_video_audio_limits_and_timestamps(db, monkeypatch):
    import wave
    from app import pipeline
    from app.media import ffmpeg
    owner = Creator(platform='douyin', profile_url='', normalized_profile_url='manual:audio-boundary',
                    display_name='音轨边界测试', source_mode='manual', tracking_state='stopped')
    db.add(owner); db.flush()
    work = Work(id=str(uuid4()), creator_id=owner.id, platform='douyin', title='音轨边界测试',
                body_text='保留原始资料。检查引用。', source_mode='manual', content_type='video', processing_state='pending_analysis')
    directory = settings.data_dir / 'temporary_video' / work.id
    directory.mkdir(parents=True)
    video = directory / 'original.mp4'
    ffmpeg(['-f', 'lavfi', '-i', 'color=s=32x32:r=1:d=481', '-f', 'lavfi', '-i',
            'anullsrc=r=16000:cl=mono', '-t', '481', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(video)])
    work.temporary_video = video.relative_to(settings.data_dir).as_posix()
    db.add(work); db.flush()
    job = enqueue(db, 'audio-boundary', 'analyze', owner.id, work.id); db.commit()
    monkeypatch.setattr(settings, 'ai_provider', 'minimax')
    monkeypatch.setattr(pipeline, 'provider_for', lambda mode: MockProvider())
    process_job(job.id); db.expire_all()
    assert db.get(Job, job.id).state == 'completed'
    work = db.get(Work, work.id)
    audio = work.media_context['audio_files']
    assert len(audio) == 2
    durations = []
    for path in audio:
        with wave.open(path) as stream:
            durations.append(stream.getnframes() / stream.getframerate())
            assert stream.getnchannels() == 1 and stream.getframerate() == 16000
    assert all(0 < duration < 500 for duration in durations)
    assert durations[0] == pytest.approx(480, abs=.1)
    segments = db.scalars(select(Segment).where(Segment.work_id == work.id, Segment.segment_type == 'transcript').order_by(Segment.sequence_no)).all()
    assert len(segments) == 2 and segments[1].start_ms == 480000
    assert segments[1].end_ms == work.duration_ms


def test_full_mock_pipeline_and_video_lifecycle(db, client):
    row = creator(db)
    run_until_idle()
    db.expire_all()
    works = db.scalars(select(Work).where(Work.creator_id==row.id)).all()
    assert len(works)==6
    assert all(x.processing_state=='completed' for x in works)
    assert count(db, Knowledge)>=len(works)
    assert count(db, Embedding)==count(db, Knowledge)
    video = next(x for x in works if x.content_type=='video')
    assert video.temporary_video is None
    assert not list((settings.data_dir/'temporary_video'/video.id).glob('*.mp4'))
    assert db.scalar(select(Asset).where(Asset.work_id==video.id,Asset.asset_type=='keyframe'))
    assert db.scalar(select(Segment).where(Segment.work_id==video.id,Segment.segment_type=='transcript'))
    image = next(x for x in works if x.content_type=='image')
    assets = db.scalars(select(Asset).where(Asset.work_id==image.id,Asset.asset_type=='image').order_by(Asset.source_order)).all()
    assert [x.source_order for x in assets]==[0,1]
    assert all((settings.data_dir/x.file_path).is_file() for x in assets)
    response = client.get('/api/v1/works/'+video.id).json()
    assert response['analysis']['provider']=='mock'
    assert response['original_url'].startswith('https://example.invalid/mock/')
    assert response['analysis']['output']['limitations']
    assert 'temporary_video' not in response


def test_batch_validation_dedup_and_cross_platform(client, db):
    value='platform,profile_url\ndouyin,https://www.douyin.com/user/1234567890123456789\ndouyin,https://www.douyin.com/user/1234567890123456789?x=2\ninvalid,garbage\nxiaohongshu,https://www.xiaohongshu.com/user/profile/abc'
    result=client.post('/api/v1/creators/import',json={'text':value})
    assert result.status_code==200
    assert [x['status'] for x in result.json()['rows']]==['added','duplicate','invalid','added']
    assert count(db,Creator)==2
    real_ids = [row.id for row in db.scalars(select(Creator))]
    assert all(db.get(Creator, identity).source_mode == 'real' for identity in real_ids)
    a=creator(db,'same','douyin'); b=creator(db,'same','xiaohongshu')
    run_until_idle()
    db.expire_all()
    assert count(db,Work)==12
    assert not db.scalar(select(Work).where(Work.creator_id.in_(real_ids)))
    assert all(db.get(Creator, identity).access_state == 'access_not_configured' for identity in real_ids)
    blocked = db.scalars(select(Job).where(Job.creator_id.in_(real_ids))).all()
    assert len(blocked)==2 and all(job.state == 'blocked' for job in blocked)
    assert db.scalar(select(Work).where(Work.creator_id==a.id)).platform!=db.scalar(select(Work).where(Work.creator_id==b.id)).platform


def test_no_old_body_recapture_and_24h_idempotency(db, monkeypatch):
    row=creator(db)
    run_until_idle()
    from app.adapters import MockAdapter
    def forbidden(*args):
        raise AssertionError('old detail must not be requested')
    monkeypatch.setattr(MockAdapter,'fetch_work_detail',forbidden)
    row=db.get(Creator,row.id)
    row.next_check_at=now()-timedelta(days=2)
    db.commit()
    schedule(db); schedule(db)
    run_until_idle(); db.expire_all()
    assert count(db,Work)==6
    scans=db.scalars(select(Scan).where(Scan.scan_type=='incremental')).all()
    assert len(scans)==1 and scans[0].known_count==6
    assert utc(db.get(Creator,row.id).next_check_at)>now()+timedelta(hours=23)


def test_stop_preserves_history_and_cancels_future(db, client):
    row=creator(db)
    run_until_idle()
    initial=count(db,Knowledge)
    result=client.post(f'/api/v1/creators/{row.id}/stop')
    assert result.status_code==200 and result.json()['history_retained']
    schedule(db)
    db.expire_all()
    assert db.get(Creator,row.id).tracking_state=='stopped'
    assert count(db,Knowledge)==initial
    assert search(db,'引用',{'creator_ids':[row.id]})['items']
    assert client.post(f'/api/v1/creators/{row.id}/scan').status_code==409
    assert client.post(f'/api/v1/creators/{row.id}/resume').status_code==200


@pytest.mark.parametrize('delay,attempt',[(600,0),(1800,1),(3600,2)])
def test_exact_retry_sequence(db,delay,attempt):
    row=creator(db)
    job=db.scalar(select(Job))
    job.state='running'; job.attempt_count=attempt
    before=now()
    failure(db,job,ProcessingError('NETWORK','连接暂时中断'))
    assert job.state=='waiting'
    difference=(utc(job.next_retry_at)-before).total_seconds()
    assert delay<=difference<delay+5
    assert count(db,Alert)==0


def test_retry_after_and_exhaustion(db):
    creator(db)
    job=db.scalar(select(Job))
    job.state='running'; job.attempt_count=0
    before=now()
    failure(db,job,ProcessingError('RATE_LIMIT','平台要求暂停',True,7200))
    assert (utc(job.next_retry_at)-before).total_seconds()>=7200
    job.state='running'; job.attempt_count=3
    failure(db,job,ProcessingError('NETWORK','临时中断'))
    assert job.state=='exhausted' and count(db,Alert)==1
    assert (utc(job.next_retry_at)-now()).total_seconds()>23*3600


def test_access_denied_is_blocked_without_unlimited_retry(db):
    row=creator(db); row.source_mode='restricted'; db.commit()
    job=db.scalar(select(Job))
    process_job(job.id); db.expire_all()
    assert db.get(Job,job.id).state=='blocked'
    assert db.get(Job,job.id).next_retry_at is None
    assert count(db,Alert)==1
    assert count(db,Work)==0
    with pytest.raises(ProcessingError):
        RestrictedAdapter('douyin').list_creator_works('id')


def test_lease_recovery_and_duplicate_delivery(db):
    row=creator(db)
    job=db.scalar(select(Job))
    job.state='running'; job.lease_token='old'; job.lease_expires_at=now()-timedelta(minutes=1); db.commit()
    recover(db)
    assert job.state=='queued'
    assert process_job(job.id)
    assert not process_job(job.id)
    run_until_idle(); db.expire_all()
    assert count(db,Work)==6
    assert count(db,Knowledge)>=6


def test_analysis_commit_failure_keeps_video(db,monkeypatch):
    row=creator(db)
    scan=db.scalar(select(Job)); process_job(scan.id)
    video=db.scalar(select(Work).where(Work.platform_work_id.like('%-0')))
    capture_job=db.scalar(select(Job).where(Job.work_id==video.id,Job.job_type=='capture'))
    process_job(capture_job.id); db.expire_all(); db.refresh(video)
    path=settings.data_dir/video.temporary_video
    assert path.is_file()
    import app.pipeline as pipeline
    def fail_persist(*args):
        raise RuntimeError('simulated commit stage failure')
    monkeypatch.setattr(pipeline,'link_knowledge',fail_persist)
    job=db.scalar(select(Job).where(Job.work_id==video.id,Job.job_type=='analyze'))
    process_job(job.id); db.expire_all()
    assert path.is_file()
    assert db.get(Work,video.id).processing_state=='failed_retryable'
    assert not db.get(Work,video.id).current_analysis_id
    assert count(db,Knowledge)==0
    with pytest.raises(ValueError):
        clean_video(db,db.get(Work,video.id))


def test_video_path_guard_and_asset_protection(db):
    row=creator(db); run_until_idle(); db.expire_all()
    work=db.scalar(select(Work).where(Work.content_type=='video'))
    protected=settings.data_dir/'images'/'do-not-delete.txt'
    protected.parent.mkdir(parents=True,exist_ok=True); protected.write_text('keep',encoding='utf-8')
    work.temporary_video=protected.relative_to(settings.data_dir).as_posix(); db.commit()
    with pytest.raises(ValueError):
        clean_video(db,work)
    assert protected.is_file()
    with pytest.raises(ValueError):
        under(settings.data_dir,settings.data_dir/'..'/'outside')


def test_no_interactions_keys_or_raw_input_in_persistence(db,client):
    filtered=content_whitelist({'title':'正文','body_text':'仅正文','hashtags':['AI'], 'comments':['secret-comment'],
                                'like_count':99,'reply_text':'private','access_token':'secret-token'})
    assert set(filtered)=={'title','body_text','hashtags'}
    row=creator(db); run_until_idle(); db.expire_all()
    stored=json.dumps([record_output.output for record_output in db.scalars(select(Analysis))],ensure_ascii=False)
    assert 'secret-comment' not in stored and 'secret-token' not in stored
    from app.db import Base
    forbidden={'like_count','play_count','comments','comment_count','reply_text'}
    assert not any(forbidden & set(table.c.keys()) for table in Base.metadata.tables.values())


def test_session_csrf_agent_scope_and_revocation(client,db):
    with TestClient(app) as anonymous:
        assert anonymous.get('/api/v1/works').status_code==401
        assert anonymous.get('/api/v1/assets/missing').status_code==401
    result=client.post('/api/v1/system/api-keys',json={'name':'test-agent'}).json()
    with TestClient(app) as agent:
        agent.headers.update({'Authorization':'Bearer '+result['key']})
        assert agent.get('/api/v1/knowledge/search?q=RAG').status_code==200
        assert agent.post('/api/v1/knowledge/ask',json={'question':'没有资料'}).status_code==200
        assert agent.post('/api/v1/creators',json={'profile_url':'https://www.douyin.com/user/x'}).status_code==403
        assert agent.get('/api/v1/system/api-keys').status_code==403
        assert client.post('/api/v1/system/api-keys/'+result['id']+'/revoke').status_code==200
        assert agent.get('/api/v1/knowledge/search').status_code==401
    headers=dict(client.headers); client.headers.pop('x-csrf-token',None)
    assert client.post('/api/v1/creators',json={'profile_url':'https://www.douyin.com/user/x'}).status_code==403
    client.headers.update(headers)
    assert client.post('/api/v1/creators',headers={'Origin':'https://attacker.invalid'},json={'profile_url':'https://www.douyin.com/user/x'}).status_code==403
    assert result['key'] not in db.get(Key,result['id']).key_hash


def test_login_rate_limit(client):
    with TestClient(app) as anonymous:
        for _ in range(5):
            assert anonymous.post('/api/v1/auth/login',json={'password':'wrong'}).status_code==401
        assert anonymous.post('/api/v1/auth/login',json={'password':'wrong'}).status_code==429


def test_url_validation_no_ssrf_or_invented_short_link():
    assert parse_profile('https://www.douyin.com/user/long-id?query=x')['platform_creator_id']=='long-id'
    for url in ['https://www.douyin.com.attacker.invalid/user/id','https://localhost/user/id','javascript:alert(1)','https://www.douyin.com@evil.invalid/user/id','https://v.douyin.com/short']:
        with pytest.raises(ValueError):
            parse_profile(url)


def test_manual_text_without_url_is_marked_and_not_faked(client,db):
    response=client.post('/api/v1/works/import',data={'platform':'douyin','title':'人工资料','body_text':'先整理证据。再检查引用。','rights_statement':'本人有权使用此素材'})
    assert response.status_code==200 and response.json()['source_missing']
    run_until_idle(); db.expire_all()
    work=db.get(Work,response.json()['work_id'])
    assert work.source_mode=='manual' and work.original_url==''
    assert work.published_at is None and work.discovered_at is not None
    assert work.processing_state=='completed'
    assert work.identity_unverified
    assert client.get('/api/v1/works/'+work.id).json()['analysis']['provider']=='mock'


def test_manual_id_dedup_not_title(client,db):
    body={'platform':'douyin','title':'同名资料','body_text':'不同作品不能凭标题去重。','rights_statement':'本人授权素材解析','original_url':'https://www.douyin.com/video/12345678901234567890'}
    for _ in range(2):
        assert client.post('/api/v1/works/import',data=body).status_code==200
    assert count(db,Work)==2
    body['platform_work_id']='12345678901234567890'
    assert client.post('/api/v1/works/import',data=body).status_code==200
    body['original_url']='https://v.douyin.com/user-supplied-short/'
    assert client.post('/api/v1/works/import',data=body).status_code==409
    assert count(db,Work)==3


def test_wrong_mime_path_traversal_and_upload_limit(client,db,monkeypatch):
    body={'platform':'douyin','title':'文件','rights_statement':'本人授权使用文件'}
    response=client.post('/api/v1/works/import',data=body,files={'files':('../../escape.exe',b'bad','application/octet-stream')})
    assert response.status_code==422 and count(db,Work)==0
    monkeypatch.setattr(settings,'max_upload_mb',0)
    response=client.post('/api/v1/works/import',data=body,files={'files':('../../escape.png',b'bad','image/png')})
    assert response.status_code==413 and count(db,Work)==0


def test_source_schema_quote_validation_and_provider_gate(db,monkeypatch):
    source={'id':'work','platform':'douyin','original_url':'https://example.invalid/mock/work','title':'原文','body_text':'检查引用来源。','images':[]}
    output=MockProvider().extract_knowledge(source)
    validate_output(output,source)
    output['knowledge_items'][0]['content_original']='虚构原文'
    with pytest.raises(ProcessingError):
        validate_output(output,source)
    monkeypatch.setattr(settings,'cloud_calls_enabled',False)
    with pytest.raises(ProcessingError) as error:
        CloudProvider()
    assert error.value.code=='AI_WAITING_CONFIGURATION'


def test_report_empty_idempotency_and_sources(db):
    date=now().date().isoformat()
    first=daily_report(db,date)
    assert first.content_zh['summary_zh']=='当天暂无新增知识。'
    second=daily_report(db,date)
    assert first.id==second.id and second.revision==2
    creator(db); run_until_idle(); db.expire_all()
    report=daily_report(db,now().astimezone(__import__('zoneinfo').ZoneInfo(settings.app_timezone)).date().isoformat())
    assert report.content_zh['work_count']==6
    assert all(x['source_url'] for x in report.content_zh['highlights'])
    assert report.content_zh['contains_mock']


def test_comparison_missing_evidence_and_preserves_creator(db):
    a=creator(db,'a'); b=creator(db,'b','xiaohongshu'); run_until_idle()
    result=compare(db,'知识库引用',[a.id,b.id],{})
    assert result['status']=='mock'
    assert {x['creator_id'] for x in result['citations']}=={a.id,b.id}
    missing=compare(db,'绝无匹配随机词zzzxxxx',[a.id,b.id],{})
    assert missing['status']=='insufficient_evidence'


def test_backup_restore_integrity_and_no_credentials(db,client):
    creator(db); run_until_idle()
    db.expire_all()
    original_knowledge_count=count(db,Knowledge)
    key=client.post('/api/v1/system/api-keys',json={'name':'backup-test'}).json()['key']
    value=create_backup(); directory=Path(value['directory'])
    database=(directory/'database.json').read_text(encoding='utf-8')
    assert key not in database and settings.admin_password not in database
    assert 'api_keys' not in json.loads(database)
    target=settings.data_dir.parent/('restore-'+uuid4().hex)
    target_url='sqlite:///'+(target/'restored.db').as_posix()
    result=restore_backup(directory,target,target_url)
    assert result['counts']['works']==6 and result['counts']['knowledge_items']==original_knowledge_count
    assert not result['credentials_restored']
    assert list((target/'images').rglob('*.png'))
    assert not list(target.rglob('*.mp4'))
    assert result['status']=='restored_verified'
    with pytest.raises(ValueError):
        restore_backup(directory,target,target_url)
    (directory/'database.json').write_text('{}',encoding='utf-8')
    with pytest.raises(ValueError,match='校验失败'):
        restore_backup(directory,settings.data_dir.parent/('bad-'+uuid4().hex),'sqlite:///'+(settings.data_dir.parent/'bad.db').as_posix())


def test_50_accounts_scan_idempotency(db):
    for i in range(50):
        creator(db,'stress-'+str(i),'douyin' if i%2==0 else 'xiaohongshu')
    jobs=db.scalars(select(Job).where(Job.job_type=='scan')).all()
    for job in jobs:
        process_job(job.id); process_job(job.id)
    assert count(db,Work)==300
    assert count(db,Job)==350
    schedule(db); schedule(db)
    assert count(db,Scan)==50


def test_reanalysis_retains_versions_without_video(db,client):
    creator(db); run_until_idle(); db.expire_all()
    work=db.scalar(select(Work).where(Work.content_type=='video'))
    old_id=work.current_analysis_id
    assert client.post('/api/v1/works/'+work.id+'/reanalyze').status_code==200
    run_until_idle(); db.expire_all()
    assert db.get(Work,work.id).current_analysis_id!=old_id
    assert db.get(Analysis,old_id).status=='success'
    assert not db.get(Work,work.id).temporary_video
