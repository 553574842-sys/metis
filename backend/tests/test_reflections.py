import copy
import json

import httpx
import pytest
from sqlalchemy import select, func

from app import reflections
from app.adapters import ProcessingError
from app.config import settings
from app.db import now
from app.jobs import process_job
from app.knowledge import search
from app.models import Analysis, Creator, Job, Knowledge, LearningReflection, Segment, Work


def completed_work(db):
    creator = Creator(platform='douyin', normalized_profile_url='reflection-source', profile_url='',
                      display_name='来源作者', source_mode='real')
    db.add(creator); db.flush()
    work = Work(creator_id=creator.id, platform='douyin', title='服装参考图库', body_text='图片用于视觉参考。',
                original_url='https://www.douyin.com/video/7000000000000000003', source_mode='real', processing_state='completed')
    db.add(work); db.flush()
    analysis = Analysis(work_id=work.id, provider='minimax', model='test', status='success', completed_at=now())
    db.add(analysis); db.flush()
    work.current_analysis_id = analysis.id
    segment = Segment(work_id=work.id, analysis_id=analysis.id, segment_type='body', raw_text='图片用于视觉参考。', zh_text='图片用于视觉参考。', sequence_no=0)
    db.add(segment); db.flush()
    item = Knowledge(work_id=work.id, analysis_id=analysis.id, title='服装参考图库', content_zh='图片可供设计参考，未确认提供模型下载。',
                     content_original=segment.raw_text, claim_kind='source_claim', item_type='knowledge', confidence=.9, source_segment_ids=[segment.id])
    db.add(item); db.commit()
    return work, item


def output(source_id):
    return {'summary': '以下是基于服装参考资料的待验证延伸，不代表已经验证网站能力。', 'insights': [
        {'kind': kind, 'title': title, 'conclusion': '可把服装图片作为参考，但还需核对实际来源与使用条件。',
         'reasoning_summary': '资料展示图片参考，不能据此推定存在可下载的模型或使用授权。',
         'source_knowledge_ids': [source_id], 'context_fact_ids': [], 'assumptions': ['图片来源可核对'],
         'alternative_explanations': ['也可能只是图片展示页，没有资源下载服务。'],
         'next_action': '选一张图片核对原始出处和具体用途。', 'success_criteria': '记录实际可访问的出处与使用条件。',
         'verification_limit': '只确认该条资料的来源，不推定全部资料的授权与可用性。'}
        for kind, title in [('critique', '区分图片与模型'), ('extension', '迁移到参考资料检索'), ('experiment', '做一次来源核对实验')]],
        'open_questions': ['是否有可核对的原始网站地址？'], 'limitations': ['未联网核实，全部为AI推论。'],
        'personal_relevance': {'status': 'unclear', 'explanation': '目前没有确认具体使用任务，暂不推定用户需要下载模型。', 'context_fact_ids': []}}


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(settings, 'reflection_enabled', True)
    monkeypatch.setattr(settings, 'reflection_provider', 'local')
    monkeypatch.setattr(settings, 'reflection_base_url', 'http://127.0.0.1:1234/v1')
    reflections.save_context(reflections.LearningContext(notes='我正在建设知识库和脑图。'))


@pytest.mark.parametrize('bad', ['citation', 'context', 'application', 'experiment', 'missing_critique'])
def test_unverified_or_untraceable_claims_are_rejected(enabled, monkeypatch, bad):
    data = output('k1')
    if bad == 'citation': data['insights'][0]['source_knowledge_ids'] = ['invented-source']
    elif bad == 'context': data['insights'][0]['context_fact_ids'] = ['invented-user-profile']
    elif bad == 'application': data['insights'].append({**data['insights'][0], 'kind': 'application'})
    elif bad == 'experiment': data['insights'][2]['success_criteria'] = ''
    elif bad == 'missing_critique': data['insights'][0]['kind'] = 'extension'
    generated = {key: value for key, value in data.items() if key != 'insights'}
    generated['personal_relevance'] = {key: value for key, value in data['personal_relevance'].items() if key != 'status'}
    generated.update({kind: next(({key: value for key, value in item.items() if key != 'kind'}
                                for item in data['insights'] if item['kind'] == kind), None)
                      for kind in ['critique', 'extension', 'experiment', 'application']})
    original = httpx.Client
    monkeypatch.setattr(reflections.httpx, 'Client', lambda **kwargs: original(**kwargs,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(generated)}}]}))))
    with pytest.raises(ProcessingError) as caught:
        reflections.generate([{'id': 'k1', 'related': False, 'content': '来源'}], reflections.context_snapshot())
    assert caught.value.code in {'REFLECTION_REFERENCE_INVALID', 'REFLECTION_SCHEMA_INVALID'}


def test_versions_are_idempotent_and_context_changes_create_new_records(db, enabled):
    work, item = completed_work(db)
    first, job = reflections.enqueue_reflection(db, work)
    db.commit()
    same, same_job = reflections.enqueue_reflection(db, work)
    assert same.id == first.id and same_job.id == job.id
    reflections.save_context(reflections.LearningContext(notes='我关注任何主题，也想改善资料检索。'))
    changed, _ = reflections.enqueue_reflection(db, work)
    assert changed.id != first.id
    assert first.context['notes'] == '我正在建设知识库和脑图。'
    assert db.scalar(select(func.count()).select_from(Knowledge)) == 1


def test_saved_reflection_is_searchable_separate_inference_and_sources_unchanged(db, enabled, monkeypatch, client):
    work, item = completed_work(db)
    original = (item.content_zh, item.content_original, item.source_segment_ids[:], work.current_analysis_id)
    row, job = reflections.enqueue_reflection(db, work)
    db.commit()
    monkeypatch.setattr(reflections, 'generate', lambda sources, context, model=None, provider=None: output(item.id))
    monkeypatch.setattr('app.local_embeddings.embed_local', lambda texts: [[0.] * settings.ai_embedding_dimension for _ in texts])
    assert process_job(job.id)
    db.expire_all(); row = db.get(LearningReflection, row.id)
    assert row.status == 'completed' and row.output['claim_kind'] == 'inference' and row.output['web_verified'] is False
    results = search(db, '服装参考')
    record = next(x for x in results['items'] if x['knowledge_item_id'] == 'reflection:' + row.id)
    assert record['source_mode'] == 'ai_reflection' and record['analysis_mode'] == 'local'
    assert record['creator'] != '来源作者' and record['claim_kind'] == 'inference'
    result = client.get('/api/v1/knowledge/items/reflection:' + row.id)
    assert result.status_code == 200 and result.json()['segments'][0]['raw_text'] == '图片用于视觉参考。'
    db.refresh(item); db.refresh(work)
    assert (item.content_zh, item.content_original, item.source_segment_ids, work.current_analysis_id) == original
    assert db.scalar(select(func.count()).select_from(Knowledge)) == 1


def test_old_source_version_is_canceled_without_model_call(db, enabled, monkeypatch):
    work, _ = completed_work(db)
    row, job = reflections.enqueue_reflection(db, work)
    work.current_analysis_id = None
    db.commit()
    monkeypatch.setattr(reflections, 'generate', lambda *args: pytest.fail('stale evidence must not be processed'))
    process_job(job.id)
    db.refresh(job)
    assert job.state == 'canceled'


def test_mock_sources_are_not_reflected_as_real_learning(db, enabled):
    work, _ = completed_work(db)
    work.source_mode = 'mock'
    with pytest.raises(ProcessingError) as caught:
        reflections.enqueue_reflection(db, work)
    assert caught.value.code == 'REFLECTION_SOURCE_NOT_READY'


def test_new_real_analysis_automatically_enqueues_reflection(db, enabled, monkeypatch):
    from app import pipeline
    from app.providers import MockProvider
    work, _ = completed_work(db)
    work.processing_state = 'pending_analysis'
    work.current_analysis_id = None
    provider = MockProvider()
    provider.name, provider.model = 'test-real', 'fixture'
    monkeypatch.setattr(pipeline, 'provider_for', lambda *args: provider)
    job = pipeline.enqueue(db, 'new-analysis-reflection', 'analyze', work.creator_id, work.id)
    db.commit()
    process_job(job.id)
    db.expire_all()
    assert db.get(Job, job.id).state == 'completed'
    row = db.scalar(select(LearningReflection).where(LearningReflection.work_id == work.id))
    assert row.analysis_id == db.get(Work, work.id).current_analysis_id
    assert db.scalar(select(Job).where(Job.idempotency_key == f'reflect:{row.id}')).state == 'queued'


def test_context_and_reflection_survive_normal_backup(db, enabled, monkeypatch, tmp_path):
    from app.backup import create_backup, restore_backup
    work, _ = completed_work(db)
    row, _ = reflections.enqueue_reflection(db, work)
    db.commit()
    backup = create_backup()
    target = tmp_path / 'restore'
    result = restore_backup(__import__('pathlib').Path(backup['directory']), target, 'sqlite:///' + str(tmp_path / 'restore.db'))
    assert result['counts']['learning_reflections'] == 1
    assert json.loads((target / 'learning-context.json').read_text(encoding='utf-8'))['notes'] == '我正在建设知识库和脑图。'


def test_reflection_queue_failure_does_not_undo_successful_source_analysis(db, enabled, monkeypatch):
    from app import pipeline
    from app.providers import MockProvider
    work, _ = completed_work(db)
    work.processing_state = 'pending_analysis'
    work.current_analysis_id = None
    provider = MockProvider()
    provider.name, provider.model = 'test-real', 'fixture'
    monkeypatch.setattr(pipeline, 'provider_for', lambda *args: provider)
    def unavailable(*args):
        raise ProcessingError('LEARNING_CONTEXT_INVALID', 'context invalid', False)
    monkeypatch.setattr(reflections, 'enqueue_reflection', unavailable)
    job = pipeline.enqueue(db, 'analysis-reflection-isolated', 'analyze', work.creator_id, work.id)
    db.commit()
    process_job(job.id)
    db.expire_all()
    assert db.get(Job, job.id).state == 'completed'
    work = db.get(Work, work.id)
    assert work.processing_state == 'completed'
    assert db.get(Analysis, work.current_analysis_id).status == 'success'


@pytest.mark.parametrize('repair_succeeds', [True, False])
def test_configured_model_repairs_schema_once_without_filling_semantic_content(enabled, monkeypatch, repair_succeeds):
    import app.providers
    monkeypatch.setattr(settings, 'ai_provider', 'minimax')
    data = output('k1')
    generated = {key: value for key, value in data.items() if key not in {'insights', 'personal_relevance'}}
    generated['personal_relevance'] = {'explanation': data['personal_relevance']['explanation'], 'context_fact_ids': None}
    for item in data['insights']:
        generated[item['kind']] = {key: value for key, value in item.items() if key not in {'kind', 'title'}}
    generated['extension']['context_fact_ids'] = ''
    invalid = copy.deepcopy(generated)
    del invalid['experiment']['success_criteria']
    prompts = []
    class Provider:
        model = 'configured-fixture'
        def structured(self, prompt, schema, model):
            prompts.append(prompt)
            return copy.deepcopy(generated if repair_succeeds and len(prompts) > 1 else invalid)
    monkeypatch.setattr(app.providers, 'provider_for', lambda: Provider())
    if repair_succeeds:
        result = reflections.generate([{'id': 'k1', 'related': False, 'content': '来源'}], reflections.context_snapshot(), provider='minimax')
        assert result['personal_relevance']['status'] == 'unclear'
        assert {item['kind'] for item in result['insights']} == {'critique', 'extension', 'experiment'}
        assert all(item['title'] for item in result['insights'])
    else:
        with pytest.raises(ProcessingError) as caught:
            reflections.generate([{'id': 'k1', 'related': False, 'content': '来源'}], reflections.context_snapshot(), provider='minimax')
        assert caught.value.code == 'REFLECTION_SCHEMA_INVALID'
    assert len(prompts) == 2
    assert 'experiment.success_criteria' in prompts[1]
