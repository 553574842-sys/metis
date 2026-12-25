import json
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from app.config import settings
from app.adapters import DouyinAdapter, MockAdapter, ProcessingError
from app.douyin import BrowserDouyinAdapter
from app import downloads
from app.jobs import process_job
from app.models import Creator, Work, Job, Scan
from app.pipeline import enqueue, enqueue_scan

ID = '7000000000000000001'
MEDIA = 'https://v.example.douyinvod.com/video.mp4'


def enabled(monkeypatch):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')


def test_disabled_collector_makes_no_network_call():
    with pytest.raises(ProcessingError, match='ACCESS_NOT_CONFIGURED'):
        DouyinAdapter().fetch_work_detail(ID)


def test_detail_whitelist_and_media_cache(monkeypatch):
    enabled(monkeypatch)
    client = BrowserDouyinAdapter()
    calls = []
    def response(*args):
        calls.append(args)
        return {'platform_work_id': ID, 'original_url': 'https://www.douyin.com/video/'+ID,
                'title': '标题', 'body_text': '正文', 'content_type': 'video', 'published_at': 1780000000,
                'statistics': {'digg_count': 1}, 'comments': ['excluded'],
                'media': [{'asset_type': 'video', 'urls': [MEDIA]}]}
    monkeypatch.setattr(client, '_request', response)
    content = client.fetch_work_detail(ID)
    assert set(content) == {'platform', 'platform_work_id', 'original_url', 'title', 'body_text', 'content_type', 'published_at', 'hashtags'}
    assert content['published_at'] == datetime.fromtimestamp(1780000000, timezone.utc)
    assert client.obtain_authorized_media(ID)[0]['urls'] == [MEDIA]
    assert len(calls) == 1


def test_wrong_detail_identity_is_refused(monkeypatch):
    enabled(monkeypatch)
    client = BrowserDouyinAdapter()
    monkeypatch.setattr(client, '_request', lambda *args: {'platform_work_id': '1234567890123456789'})
    with pytest.raises(ProcessingError) as error:
        client.fetch_work_detail(ID)
    assert error.value.code == 'ADAPTER_IDENTITY_INVALID'


def test_repeated_cursor_is_refused(monkeypatch):
    enabled(monkeypatch)
    client = BrowserDouyinAdapter()
    monkeypatch.setattr(client, '_request', lambda *args: {'works': [], 'next_cursor': '123', 'coverage_state': 'more_available'})
    with pytest.raises(ProcessingError) as error:
        client.list_creator_works('creator-1', '123')
    assert error.value.code == 'PLATFORM_CURSOR_STALLED'


@pytest.mark.parametrize('url', ['http://www.douyin.com/video/'+ID, 'https://www.douyin.com.evil.invalid/video/'+ID, 'https://127.0.0.1/video/'+ID])
def test_untrusted_source_links_are_refused(monkeypatch, url):
    enabled(monkeypatch)
    with pytest.raises(ProcessingError) as error:
        BrowserDouyinAdapter().normalize_source_url(url)
    assert error.value.code == 'SOURCE_URL_INVALID'


def test_short_link_redirect_to_private_host_is_refused(monkeypatch):
    enabled(monkeypatch)
    from app import douyin
    original = httpx.Client
    requested = []
    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(302, headers={'location': 'https://127.0.0.1/private'})
    monkeypatch.setattr(douyin.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(ProcessingError) as error:
        BrowserDouyinAdapter().normalize_source_url('https://v.douyin.com/example/')
    assert error.value.code == 'SOURCE_URL_INVALID' and len(requested) == 1


def test_raw_browser_error_is_redacted(monkeypatch):
    enabled(monkeypatch)
    from app import douyin
    monkeypatch.setattr(douyin.shutil, 'which', lambda _: 'node')
    monkeypatch.setattr(douyin.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(stdout='bad-json', stderr='secret-cookie'))
    with pytest.raises(ProcessingError) as error:
        BrowserDouyinAdapter().fetch_work_detail(ID)
    assert 'secret-cookie' not in str(error.value)
    assert error.value.code == 'BROWSER_RUNTIME_MISSING'


def test_media_private_address_is_refused(monkeypatch):
    monkeypatch.setattr(downloads.socket, 'getaddrinfo', lambda *args, **kwargs: [(2, 1, 6, '', ('127.0.0.1', 443))])
    with pytest.raises(ProcessingError) as error:
        downloads.public_media_url(MEDIA)
    assert error.value.code == 'MEDIA_ADDRESS_REJECTED'


def test_media_size_limit_leaves_no_partial_file(monkeypatch):
    monkeypatch.setattr(downloads, 'public_media_url', lambda value: value)
    monkeypatch.setattr(settings, 'max_upload_mb', 1)
    original = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b'x'*(1024*1024+1)))
    monkeypatch.setattr(downloads.httpx, 'Client', lambda **kwargs: original(transport=transport, **kwargs))
    target = settings.data_dir / 'temporary_video' / 'bounded-test' / 'original.mp4'
    with pytest.raises(ProcessingError) as error:
        downloads.download(MEDIA, target)
    assert error.value.code == 'MEDIA_TOO_LARGE'
    assert not target.exists() and not list(target.parent.glob('*.part'))


def test_media_redirect_is_checked_before_next_connection(monkeypatch):
    monkeypatch.setattr(downloads.socket, 'getaddrinfo', lambda *args, **kwargs: [(2, 1, 6, '', ('8.8.8.8', 443))])
    original = httpx.Client
    requests = []
    def handler(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={'location': 'https://localhost/private'})
    monkeypatch.setattr(downloads.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    target = settings.data_dir / 'temporary_video' / 'redirect-test' / 'original.mp4'
    with pytest.raises(ProcessingError) as error:
        downloads.download(MEDIA, target)
    assert error.value.code == 'MEDIA_ADDRESS_REJECTED' and len(requests) == 1
    assert not target.exists()


def test_scan_cursor_cycle_is_blocked(db, monkeypatch):
    creator = Creator(platform='douyin', platform_creator_id='test-cycle', profile_url='', normalized_profile_url='mock:cycle', display_name='cycle', source_mode='mock')
    db.add(creator); db.flush()
    scan = enqueue_scan(db, creator)
    job = db.scalar(select(Job).where(Job.payload['scan_id'].as_string() == scan.id))
    db.commit()
    pages = iter([{'works': [], 'next_cursor': '1', 'coverage_state': 'more_available'},
                  {'works': [], 'next_cursor': '2', 'coverage_state': 'more_available'},
                  {'works': [], 'next_cursor': '1', 'coverage_state': 'more_available'}])
    monkeypatch.setattr(MockAdapter, 'list_creator_works', lambda *args: next(pages))
    process_job(job.id); db.expire_all()
    assert db.get(Job, job.id).state == 'blocked'
    assert db.get(Job, job.id).last_error_code == 'PLATFORM_CURSOR_STALLED'
    assert db.get(Scan, scan.id).status == 'failed'


def test_real_capture_obtains_media_before_analysis(db, monkeypatch):
    creator = Creator(platform='douyin', profile_url='', normalized_profile_url='capture:test', display_name='test', source_mode='real', tracking_state='stopped')
    db.add(creator); db.flush()
    work = Work(creator_id=creator.id, platform='douyin', platform_work_id=ID, title='等待采集', source_mode='real')
    db.add(work); db.flush()
    job = enqueue(db, 'capture:test', 'capture', creator.id, work.id, {'single_capture': True})
    db.commit()
    monkeypatch.setattr(DouyinAdapter, 'fetch_work_detail', lambda *args: {'platform': 'douyin', 'platform_work_id': ID,
        'original_url': 'https://www.douyin.com/video/'+ID, 'title': '已采集', 'body_text': '公开正文', 'content_type': 'video'})
    monkeypatch.setattr(DouyinAdapter, 'obtain_authorized_media', lambda *args: [{'asset_type': 'video', 'urls': [MEDIA]}])
    def download(url, target, **kwargs):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'capture-stage-only-media')
    monkeypatch.setattr(downloads, 'download', download)
    process_job(job.id); db.expire_all()
    saved = db.get(Work, work.id)
    assert db.get(Job, job.id).state == 'completed'
    assert saved.processing_state == 'pending_analysis'
    assert saved.link_validation == 'page_identity_verified'
    assert (settings.data_dir / saved.temporary_video).exists()
    assert db.scalar(select(Job).where(Job.work_id == work.id, Job.job_type == 'analyze'))


def test_capture_link_api_is_idempotent_and_keeps_existing_text(client, db, monkeypatch):
    enabled(monkeypatch)
    from app.douyin import BrowserDouyinAdapter
    monkeypatch.setattr(BrowserDouyinAdapter, 'normalize_source_url', lambda self, value: {
        'original_url': 'https://v.douyin.com/fixture/', 'canonical_url': 'https://www.douyin.com/video/'+ID,
        'platform_work_id': ID})
    response = client.post('/api/v1/works/capture-link', json={'share_text': 'fixture'})
    assert response.status_code == 200 and not response.json()['existing']
    work_id = response.json()['work_id']
    work = db.get(Work, work_id)
    assert work.source_mode == 'real' and work.processing_state == 'pending_capture'
    work.title, work.body_text = '已确认标题', '已确认正文'
    db.commit()
    duplicate = client.post('/api/v1/works/capture-link', json={'share_text': 'fixture'})
    assert duplicate.status_code == 200 and duplicate.json()['existing']
    assert duplicate.json()['work_id'] == work_id
    db.expire_all()
    assert (db.get(Work, work_id).title, db.get(Work, work_id).body_text) == ('已确认标题', '已确认正文')
    assert len(db.scalars(select(Job).where(Job.work_id == work_id)).all()) == 1


def test_capture_link_api_is_disabled_by_default(client):
    response = client.post('/api/v1/works/capture-link', json={'share_text': 'https://www.douyin.com/video/'+ID})
    assert response.status_code == 409 and response.json()['error']['code'] == 'ACCESS_NOT_CONFIGURED'


def test_image_work_obeys_combined_media_budget(db, monkeypatch):
    import io
    import random
    from PIL import Image
    monkeypatch.setattr(settings, 'max_upload_mb', 1)
    monkeypatch.setattr(downloads, 'public_media_url', lambda value: value)
    image = Image.frombytes('RGB', (512, 512), random.Random(1).randbytes(512*512*3))
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    content = buffer.getvalue()
    assert len(content) < 1024*1024 < 2*len(content)
    original = httpx.Client
    monkeypatch.setattr(downloads.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=content)), **kwargs))
    owner = Creator(platform='douyin', profile_url='', normalized_profile_url='capture:budget', display_name='test', source_mode='real')
    db.add(owner); db.flush()
    work = Work(creator_id=owner.id, platform='douyin', title='budget', content_type='image', source_mode='real')
    db.add(work); db.flush()
    with pytest.raises(ProcessingError) as error:
        downloads.capture_media(db, work, [{'asset_type': 'image', 'urls': [MEDIA]}, {'asset_type': 'image', 'urls': [MEDIA]}])
    assert error.value.code == 'MEDIA_TOO_LARGE'
    assert not (settings.data_dir / 'images' / work.id / '1.img').exists()


def test_media_http_date_retry_after_is_respected(monkeypatch):
    from datetime import timedelta
    from email.utils import format_datetime
    monkeypatch.setattr(downloads, 'public_media_url', lambda value: value)
    original = httpx.Client
    date = format_datetime(datetime.now(timezone.utc) + timedelta(hours=2), usegmt=True)
    monkeypatch.setattr(downloads.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(lambda request: httpx.Response(429, headers={'retry-after': date})), **kwargs))
    with pytest.raises(ProcessingError) as error:
        downloads.download(MEDIA, settings.data_dir / 'temporary_video' / 'retry-date' / 'original.mp4')
    assert error.value.code == 'PLATFORM_RATE_LIMITED' and error.value.retry_after >= 7199
