import json
from datetime import timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import select
from app import douyin_cli, pipeline
from app.adapters import ProcessingError
from app.config import settings
from app.db import now
from app.douyin_cli import DouyinCLI
from app.favorites import enqueue_sync
from app.jobs import process_job
from app.models import Creator, Work, Job, FavoriteSync, FavoriteReceipt, WorkTextSource, Segment

ID = '7000000000000000002'


def cli_enabled(monkeypatch):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'douyin_cli_enabled', True)
    monkeypatch.setattr(settings, 'douyin_cli_path', 'official.exe')


def test_business_error_inside_success_is_rejected(monkeypatch):
    cli_enabled(monkeypatch)
    monkeypatch.setattr(douyin_cli.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=0,
        stdout=json.dumps({'ok': True, 'data': {'err_no': 403, 'log_id': 'trace', 'data': {}}})))
    with pytest.raises(ProcessingError) as error:
        DouyinCLI().fetch_video_text(ID)
    assert error.value.code == 'CLI_BUSINESS_ERROR' and error.value.log_id == 'trace'


def test_large_id_and_raw_text_preserved(monkeypatch):
    cli_enabled(monkeypatch)
    calls = []
    raw = '逐字保留\n  有空格的原文。'
    def run(args, **kw):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps({'ok': True, 'data': {'err_no': 0, 'data': {'high_quality_text': raw}}}))
    monkeypatch.setattr(douyin_cli.subprocess, 'run', run)
    assert DouyinCLI().fetch_video_text(ID)['text'] == raw
    assert calls[0][-1] == ID and '--yes' not in calls[0]


def test_cursor_stall_and_missing_schema_do_not_prove_end(monkeypatch):
    client = DouyinCLI()
    monkeypatch.setattr(client, 'business', lambda *a: ({'Items': [], 'HasMore': True, 'Cursor': 100}, ''))
    with pytest.raises(ProcessingError, match='CLI_CURSOR_STALLED'):
        client.list_favorites(100)
    monkeypatch.setattr(client, 'business', lambda *a: ({'Items': []}, ''))
    with pytest.raises(ProcessingError, match='CLI_SCHEMA_CHANGED'):
        client.list_favorites(100)


def make_work(db):
    c = Creator(platform='douyin', platform_creator_id='test', profile_url='', normalized_profile_url='test',
                display_name='测试作者', source_mode='real', next_check_at=now()+timedelta(days=1))
    db.add(c); db.flush()
    w = Work(creator_id=c.id, platform='douyin', platform_work_id=ID, title='标题', body_text='发布文案',
             original_url='https://www.douyin.com/video/'+ID, source_mode='real', content_type='video')
    db.add(w); db.flush()
    return w


def test_official_text_skips_browser_and_has_untimed_evidence(db, monkeypatch):
    cli_enabled(monkeypatch)
    raw = '这里是一段可以保留并引用的口播原始文本。'*5
    monkeypatch.setattr(DouyinCLI, 'fetch_video_text', lambda *a: {'text': raw, 'log_id': 'trace'})
    monkeypatch.setattr(pipeline, 'adapter_for', lambda *a: pytest.fail('text route must not launch browser'))
    w = make_work(db)
    j = pipeline.enqueue(db, 'capture:'+w.id, 'capture', w.creator_id, w.id, {'processing_mode': 'text'})
    db.commit(); process_job(j.id); db.expire_all()
    w = db.get(Work, w.id)
    assert w.processing_state == 'pending_analysis' and not w.temporary_video
    assert w.body_text == '发布文案'
    source = db.scalar(select(WorkTextSource).where(WorkTextSource.work_id==w.id))
    assert source.raw_text == raw and source.quality['timestamps_available'] is False
    # Extractor references official text; no fabricated transcript times.
    from app.providers import MockProvider
    provider = MockProvider()
    original = provider.extract_knowledge
    def extract(source):
        output = original(source)
        output['knowledge_items'][0].update(content_original=raw, source_segment_refs=['official_text:0'])
        return output
    monkeypatch.setattr(provider, 'extract_knowledge', extract)
    monkeypatch.setattr(pipeline, 'provider_for', lambda *a: provider)
    analysis = db.scalar(select(Job).where(Job.work_id==w.id, Job.job_type=='analyze'))
    process_job(analysis.id); db.expire_all()
    assert db.get(Work, w.id).processing_state == 'completed'
    segment = db.scalar(select(Segment).where(Segment.work_id==w.id, Segment.segment_type=='official_text'))
    assert segment.raw_text == raw and segment.start_ms is None and segment.end_ms is None


@pytest.mark.parametrize('failure', ['AUTH_REQUIRED', 'CLI_TEXT_EMPTY', 'CLI_TIMEOUT'])
def test_text_failure_falls_back_and_is_recorded(db, monkeypatch, failure):
    cli_enabled(monkeypatch)
    def fail(*a):
        raise ProcessingError(failure, '不能获取文本', False)
    monkeypatch.setattr(DouyinCLI, 'fetch_video_text', fail)
    class Browser:
        def fetch_work_detail(self, identity):
            return {'platform':'douyin', 'platform_work_id':ID, 'original_url':'https://www.douyin.com/video/'+ID,
                    'title':'浏览器标题', 'body_text':'正文', 'content_type':'video'}
        def obtain_authorized_media(self, identity):
            return []
    monkeypatch.setattr(pipeline, 'adapter_for', lambda *a: Browser())
    from app import downloads
    downloaded = []
    monkeypatch.setattr(downloads, 'capture_media', lambda *a: downloaded.append(True))
    w = make_work(db)
    j = pipeline.enqueue(db, 'capture:'+w.id, 'capture', w.creator_id, w.id, {'processing_mode':'text'})
    db.commit(); process_job(j.id); db.expire_all()
    assert downloaded and db.get(Job, j.id).state=='completed'
    assert db.scalar(select(WorkTextSource).where(WorkTextSource.work_id==w.id)).error_code == failure


def test_resume_overlap_dedup_and_transaction_checkpoint(db, monkeypatch):
    monkeypatch.setattr(DouyinCLI, 'account_key', lambda *a: 'account')
    item = {'id':ID, 'title':'视频', 'body_text':'正文', 'published_at':1714108620,
            'author':{'OpenId':'author','Nickname':'陶勇医生','UniqueId':'drtaoyong'}}
    calls=[]
    def page(self, cursor, since=0, count=30):
        calls.append((cursor,since))
        return {'items':[item], 'cursor':100, 'has_more':len(calls)==1, 'log_id':'trace'}
    monkeypatch.setattr(DouyinCLI, 'list_favorites', page)
    job=enqueue_sync(db); assert enqueue_sync(db).id == job.id
    process_job(job.id); db.expire_all()
    state=db.scalar(select(FavoriteSync))
    assert state.cursor_us==101 and state.since_us==0
    other=enqueue_sync(db); process_job(other.id); db.expire_all()
    state=db.scalar(select(FavoriteSync))
    assert state.cursor_us is None and state.since_us>0
    assert len(list(db.scalars(select(Work)))) == 1
    assert len(list(db.scalars(select(FavoriteReceipt)))) == 1
    assert db.get(Job,other.id).payload['known_count']==1
    assert calls[1][0]==101


def test_failed_page_does_not_advance_checkpoint(db, monkeypatch):
    monkeypatch.setattr(DouyinCLI, 'account_key', lambda *a:'account')
    def fail(*a):raise ProcessingError('CLI_CURSOR_STALLED','游标异常',False)
    monkeypatch.setattr(DouyinCLI, 'list_favorites', fail)
    job=enqueue_sync(db); state=db.scalar(select(FavoriteSync)); previous=state.cursor_us
    process_job(job.id);db.expire_all()
    assert db.get(FavoriteSync,state.id).cursor_us==previous
    assert db.get(Job,job.id).state=='blocked'


def test_new_endpoints_require_admin_and_omit_account_id(client, monkeypatch):
    monkeypatch.setattr(DouyinCLI, 'auth_status', lambda *a:{'logged_in':True,'open_id':'private-account','expires_at':'later'})
    monkeypatch.setattr(DouyinCLI, 'account_key', lambda *a:'account')
    response=client.get('/api/v1/douyin-cli/status')
    assert response.status_code==200 and 'private-account' not in response.text
    assert client.post('/api/v1/douyin-cli/sync-favorites',json={'processing_mode':'text'}).status_code==200

def test_own_only_restriction_has_specific_diagnostic(monkeypatch):
    cli_enabled(monkeypatch)
    monkeypatch.setattr(douyin_cli.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=1,
        stdout=json.dumps({'ok':False,'data':{'err_no':28001007,'err_msg':'只能查自己的视频','log_id':'trace'},
                           'error':{'code':'API_ERROR','details':{'phase':'response_validation','elapsed_ms':20}}})))
    with pytest.raises(ProcessingError) as error:
        DouyinCLI().fetch_video_text(ID)
    assert error.value.code=='CLI_TEXT_OWN_ONLY' and error.value.retryable is False
    assert error.value.diagnostic['service']['err_no']==28001007


def test_auth_login_parses_json_after_qr_preview(monkeypatch):
    cli_enabled(monkeypatch)
    raw = 'QR image: C:/temp/qr.png\n████ ▄▄▄▄ ████\n' + json.dumps({'ok': True, 'data': {'status': 'pending', 'qr_image_path': 'C:/temp/qr.png', 'expires_at': '2026-12-26T02:05:14+08:00'}})
    monkeypatch.setattr(douyin_cli.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=0, stdout=raw))
    result = DouyinCLI().auth_login_begin()
    assert result['status'] == 'pending' and result['qr_image_path'] == 'C:/temp/qr.png'


def test_short_text_preserved_but_not_used(db, monkeypatch):
    monkeypatch.setattr(DouyinCLI,'fetch_video_text',lambda *a:{'text':'太短','log_id':'trace'})
    w=make_work(db);db.commit()
    assert pipeline.official_text(db,w) is None
    source=db.scalar(select(WorkTextSource).where(WorkTextSource.work_id==w.id))
    assert source.raw_text=='太短' and source.quality['usable'] is False


def test_account_switch_does_not_import_or_advance(db, monkeypatch):
    monkeypatch.setattr(DouyinCLI,'account_key',lambda *a:'account')
    job=enqueue_sync(db);state=db.scalar(select(FavoriteSync));before=state.cursor_us
    monkeypatch.setattr(DouyinCLI,'account_key',lambda *a:'different-account')
    monkeypatch.setattr(DouyinCLI,'list_favorites',lambda *a:pytest.fail('must stop before reading another account'))
    process_job(job.id);db.expire_all()
    assert db.get(Job,job.id).last_error_code=='CLI_ACCOUNT_CHANGED'
    assert db.get(FavoriteSync,state.id).cursor_us==before


def test_text_sources_survive_backup(db, monkeypatch, tmp_path):
    from app.backup import create_backup, restore_backup
    from sqlalchemy import create_engine,text
    w=make_work(db)
    db.add(WorkTextSource(work_id=w.id,source='douyin_cli',raw_text='不可修改的来源文本',quality={'verified':False}))
    db.commit()
    backup=create_backup(); target=tmp_path/'restore'; url='sqlite:///'+(target/'atlas.db').as_posix()
    restore_backup(__import__('pathlib').Path(backup['directory']),target,url)
    engine=create_engine(url)
    with engine.connect() as c:
        assert c.scalar(text('select raw_text from work_text_sources'))=='不可修改的来源文本'
        assert c.scalar(text('select version_num from alembic_version'))=='0006'
    engine.dispose()
