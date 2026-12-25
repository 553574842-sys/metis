import hashlib

import httpx
import pytest
from sqlalchemy import select

from app import brain_sync
from app.adapters import ProcessingError
from app.config import settings
from app.db import now
from app.jobs import process_job
from app.models import Analysis, Creator, Job, Knowledge, Work


def saved_work(db, mode='manual', provider='minimax', count=2):
    creator = Creator(platform='douyin', normalized_profile_url='brain-test:' + mode + provider,
                      profile_url='', display_name='用户提供的出处', source_mode=mode, tracking_state='stopped')
    db.add(creator)
    db.flush()
    work = Work(creator_id=creator.id, platform='douyin', title='原题：交互设计', body_text='原文，逐字保留。',
                original_url='https://www.douyin.com/video/7000000000000000001', source_mode=mode,
                processing_state='completed', media_context={'provider': provider})
    db.add(work)
    db.flush()
    run = Analysis(work_id=work.id, status='success', provider=provider, model='test', completed_at=now())
    db.add(run)
    db.flush()
    work.current_analysis_id = run.id
    for index in range(count):
        db.add(Knowledge(work_id=work.id, analysis_id=run.id, title=f'知识 {index}', content_zh='原句，不做润色。',
                         content_original='原文，逐字保留。', claim_kind='inference', item_type='method',
                         confidence=.8, source_segment_ids=['body:0']))
    db.commit()
    return work


def fake_brain(monkeypatch, documents=None, missing_chunks=False, disconnect=False, recover_existing=False):
    documents = documents if documents is not None else {}
    calls = []
    disconnected = False
    original_client = httpx.Client

    def handler(request):
        nonlocal disconnected, missing_chunks
        calls.append((request.method, request.url.path))
        if request.url.path == '/documents':
            return httpx.Response(200, json=[{'name': name, 'document_id': value['id']} for name, value in documents.items()])
        if request.url.path == '/ingest/knowledge':
            import json
            data = json.loads(request.content)
            previous = documents.get(data['source_name'])
            documents[data['source_name']] = {'id': previous['id'] if previous else str(len(documents)), 'text': data['text']}
            if recover_existing:
                missing_chunks = False
            if disconnect and not disconnected:
                disconnected = True
                raise httpx.ReadTimeout('sensitive-key-must-not-leak', request=request)
            return httpx.Response(200, json={})
        if request.url.path == '/graph':
            return httpx.Response(200, json={'nodes': [] if missing_chunks else [
                {'refs': [{'engine': 'cognee', 'engine_id': value['id'], 'properties': {
                    'type': 'DocumentChunk', 'document_id': value['id'], 'chunk_index': 0}}]}
                for value in documents.values()]})
        if request.url.path.startswith('/source/cognee/'):
            identity = request.url.path.rsplit('/', 1)[1]
            value = next(value for value in documents.values() if value['id'] == identity)
            return httpx.Response(200, json={'hash_verified': True, 'source_resolved': True,
                                           'text': value['text'], 'source': {'document_id': identity}})
        raise AssertionError(request.url.path)

    monkeypatch.setattr(brain_sync.httpx, 'Client', lambda **kwargs: original_client(
        **kwargs, transport=httpx.MockTransport(handler)))
    return documents, calls


def enable(monkeypatch):
    monkeypatch.setattr(settings, 'brain_sync_enabled', True)
    monkeypatch.setattr(settings, 'brain_base_url', 'http://127.0.0.1:8001')


def test_only_completed_current_non_mock_knowledge_is_selected(db, monkeypatch):
    enable(monkeypatch)
    real = saved_work(db)
    saved_work(db, 'mock', 'mock')
    saved_work(db, 'manual', 'mock')
    assert list(db.scalars(brain_sync.eligible())) == [real]
    result = brain_sync.enqueue_all(db)
    assert len(result['jobs']) == 1
    assert brain_sync.status(db)['eligible_knowledge_count'] == 2


def test_snapshot_preserves_words_attribution_and_identity(db):
    work = saved_work(db)
    item = db.scalar(select(Knowledge))
    snapshot = brain_sync.document(item, work, db.get(Creator, work.creator_id), db.get(Analysis, work.current_analysis_id))
    assert item.content_zh in snapshot['text'] and item.content_original in snapshot['text']
    assert 'inference' in snapshot['text'] and '未提供' in snapshot['text']
    assert item.id in snapshot['source_name'] and work.id in snapshot['source_name']
    assert snapshot['source_name'].endswith(hashlib.sha256(snapshot['text'].encode()).hexdigest())
    assert 'embedding' not in snapshot


@pytest.mark.parametrize('missing_chunks', [False, True])
def test_reflection_sync_preserves_frozen_sources_and_requires_verified_chunks(db, monkeypatch, missing_chunks):
    from app import reflections
    enable(monkeypatch)
    monkeypatch.setattr(settings, 'reflection_enabled', True)
    monkeypatch.setattr(settings, 'reflection_provider', 'local')
    reflections.save_context(reflections.LearningContext(notes='我在改善知识库检索。'))
    work = saved_work(db, count=1)
    row, _ = reflections.enqueue_reflection(db, work)
    row.status, row.completed_at = 'completed', now()
    row.output = {'summary': '待验证的延伸结论，未完成实际实验。', 'insights': [], 'open_questions': []}
    from app.pipeline import enqueue
    job = enqueue(db, f'brain:reflection:{row.id}', 'brain_sync', work.creator_id, work.id,
                  {'reflection_id': row.id, 'analysis_id': row.analysis_id, 'documents': {}})
    source_url = work.original_url
    work.original_url = 'https://www.douyin.com/video/changed-after-learning'
    reflections.save_context(reflections.LearningContext(notes='这是后来修改的背景。'))
    db.commit()
    documents, calls = fake_brain(monkeypatch, missing_chunks=missing_chunks)
    process_job(job.id)
    db.refresh(job)
    assert job.state == ('blocked' if missing_chunks else 'completed')
    snapshot = next(iter(documents.values()))['text']
    assert 'inference' in snapshot and '不代表用户已经采纳' in snapshot
    assert source_url in snapshot and 'changed-after-learning' not in snapshot
    assert '我在改善知识库检索。' in snapshot and '这是后来修改的背景。' not in snapshot
    if not missing_chunks:
        process_job(job.id)
        assert sum(path == '/ingest/knowledge' for _, path in calls) == 1


@pytest.mark.parametrize('tamper', [False, True])
def test_v1_snapshot_is_reused_only_when_full_content_hash_matches(db, monkeypatch, tamper):
    enable(monkeypatch)
    work = saved_work(db, count=1)
    item = db.scalar(select(Knowledge))
    current = brain_sync.document(item, work, db.get(Creator, work.creator_id), db.get(Analysis, work.current_analysis_id))
    text = current['text'].replace('Creator Atlas 知识快照 v2', 'Creator Atlas 知识快照 v1', 1).replace(
        'source_claim 表示原文观点', 'original 表示原文观点', 1)
    digest = hashlib.sha256(text.encode()).hexdigest()
    label = current['source_name'].rsplit(':', 1)[0] + ':' + digest
    _, calls = fake_brain(monkeypatch, {label: {'id': 'legacy', 'text': text}})
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    job = db.get(Job, identity)
    job.payload = {**job.payload, 'documents': {item.id: {'source_name': label, 'text_sha256': digest}}}
    if tamper:
        item.content_zh = '内容已改变，禁止用兼容规则放行。'
    db.commit()
    process_job(identity)
    db.expire_all()
    job = db.get(Job, identity)
    assert ('POST', '/ingest/knowledge') not in calls
    assert job.state == ('blocked' if tamper else 'completed')
    if tamper:
        assert job.last_error_code == 'BRAIN_SOURCE_CHANGED'
    else:
        assert job.payload['documents'][item.id]['source_name'] == label


def test_sync_verifies_each_source_and_retry_does_not_reimport(db, monkeypatch):
    enable(monkeypatch)
    work = saved_work(db)
    _, calls = fake_brain(monkeypatch)
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    assert process_job(identity)
    db.expire_all()
    job = db.get(Job, identity)
    assert job.state == 'completed' and len(job.payload['documents']) == 2
    assert calls.count(('POST', '/ingest/knowledge')) == 2
    job.state, job.next_retry_at = 'queued', now()
    db.commit()
    assert process_job(identity)
    assert calls.count(('POST', '/ingest/knowledge')) == 2
    db.expire_all()
    assert db.get(Work, work.id).body_text == '原文，逐字保留。'
    assert brain_sync.enqueue_all(db)['jobs'][0]['id'] == identity


def test_interrupted_response_is_reconciled_without_duplicate_import(db, monkeypatch):
    enable(monkeypatch)
    work = saved_work(db, count=1)
    _, calls = fake_brain(monkeypatch, disconnect=True)
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    process_job(identity)
    db.expire_all()
    job = db.get(Job, identity)
    assert job.state == 'waiting' and 'sensitive-key' not in job.last_error_message
    assert db.get(Work, work.id).processing_state == 'completed'
    job.next_retry_at = now()
    db.commit()
    process_job(identity)
    db.expire_all()
    assert db.get(Job, identity).state == 'completed'
    assert calls.count(('POST', '/ingest/knowledge')) == 1


def test_incomplete_existing_document_is_not_marked_synced(db, monkeypatch):
    enable(monkeypatch)
    work = saved_work(db, count=1)
    item = db.scalar(select(Knowledge))
    payload = brain_sync.document(item, work, db.get(Creator, work.creator_id), db.get(Analysis, work.current_analysis_id))
    _, calls = fake_brain(monkeypatch, {payload['source_name']: {'id': 'existing', 'text': payload['text']}}, missing_chunks=True)
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    process_job(identity)
    db.expire_all()
    job = db.get(Job, identity)
    assert job.state == 'blocked' and job.last_error_code == 'BRAIN_IMPORT_UNCONFIRMED'
    assert ('POST', '/ingest/knowledge') not in calls
    assert db.get(Work, work.id).processing_state == 'completed'
    retried = brain_sync.enqueue_all(db)['jobs']
    assert retried == [{'id': identity, 'state': 'queued'}]
    assert calls.count(('POST', '/ingest/knowledge')) == 0


def test_old_analysis_job_is_canceled_without_sending(db, monkeypatch):
    enable(monkeypatch)
    work = saved_work(db)
    _, calls = fake_brain(monkeypatch)
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    work.current_analysis_id = None
    db.commit()
    process_job(identity)
    db.expire_all()
    assert db.get(Job, identity).state == 'canceled' and not calls


def test_explicit_recovery_resumes_the_same_document_and_verifies_it(db, monkeypatch):
    enable(monkeypatch)
    work = saved_work(db, count=1)
    item = db.scalar(select(Knowledge))
    payload = brain_sync.document(item, work, db.get(Creator, work.creator_id), db.get(Analysis, work.current_analysis_id))
    documents, calls = fake_brain(monkeypatch, {payload['source_name']: {'id': 'existing', 'text': payload['text']}},
                                  missing_chunks=True, recover_existing=True)
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    job = db.get(Job, identity)
    job.payload = {**job.payload, 'resume_unconfirmed': True}
    db.commit()
    process_job(identity)
    db.expire_all()
    job = db.get(Job, identity)
    assert job.state == 'completed' and len(job.payload['documents']) == 1
    assert len(documents) == 1 and documents[payload['source_name']]['id'] == 'existing'
    assert calls.count(('POST', '/ingest/knowledge')) == 1
    assert next(iter(job.payload['documents'].values()))['document_id'] == 'existing'


def test_explicit_recovery_still_stops_on_invalid_evidence(db, monkeypatch):
    enable(monkeypatch)
    saved_work(db, count=1)
    _, calls = fake_brain(monkeypatch)
    identity = brain_sync.enqueue_all(db)['jobs'][0]['id']
    job = db.get(Job, identity)
    job.payload = {**job.payload, 'resume_unconfirmed': True}
    db.commit()

    def invalid(*args):
        raise ProcessingError('BRAIN_EVIDENCE_INVALID', 'Invalid proof', False)

    monkeypatch.setattr(brain_sync, 'verify_document', invalid)
    process_job(identity)
    db.expire_all()
    assert db.get(Job, identity).state == 'blocked'
    assert db.get(Job, identity).last_error_code == 'BRAIN_EVIDENCE_INVALID'
    assert ('POST', '/ingest/knowledge') not in calls


@pytest.mark.parametrize('url', ['https://remote.example', 'http://127.0.0.1:8001/other',
                               'http://user:secret@127.0.0.1:8001', 'http://127.0.0.1:8001?token=secret'])
def test_target_must_be_local_without_credentials(monkeypatch, url):
    monkeypatch.setattr(settings, 'brain_base_url', url)
    with pytest.raises(ProcessingError) as error:
        brain_sync.brain_url()
    assert error.value.code == 'BRAIN_URL_INVALID'


def test_admin_api_queues_one_version_and_excludes_demo(client, db, monkeypatch):
    enable(monkeypatch)
    saved_work(db)
    response = client.post('/api/v1/brain/sync')
    assert response.status_code == 200 and len(response.json()['jobs']) == 1
    assert client.post('/api/v1/brain/sync').json()['jobs'] == response.json()['jobs']
    assert client.get('/api/v1/brain/status').json()['eligible_knowledge_count'] == 2


def test_completed_new_analysis_automatically_queues_sync(db, monkeypatch):
    from app import pipeline
    from app.providers import MockProvider
    enable(monkeypatch)
    work = saved_work(db)
    provider = MockProvider()
    provider.name = 'verified-test-provider'
    monkeypatch.setattr(pipeline, 'provider_for', lambda *args: provider)
    job = pipeline.enqueue(db, 'reanalyze-brain-test', 'analyze', work.creator_id, work.id, {'reanalysis': True})
    db.commit()
    process_job(job.id)
    db.expire_all()
    assert db.get(Job, job.id).state == 'completed'
    sync_job = db.scalar(select(Job).where(Job.job_type == 'brain_sync'))
    assert sync_job and sync_job.payload['analysis_id'] == db.get(Work, work.id).current_analysis_id
    assert sync_job.state == 'queued'
