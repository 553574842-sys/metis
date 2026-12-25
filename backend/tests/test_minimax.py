import json
import httpx
import pytest
from sqlalchemy import select
from app.config import settings
from app.adapters import ProcessingError
from app.providers import MiniMaxProvider, MockProvider, provider_for
from app.models import Work, Embedding, Job
from app.jobs import run_until_idle
from app.db import now


@pytest.fixture
def minimax(monkeypatch):
    values = dict(ai_provider='minimax', cloud_calls_enabled=True, ai_api_key='test-minimax-key',
        ai_embedding_provider='api', ai_embedding_dimension=96,
        ai_base_url='https://api.minimax.cn/v1', ai_text_model='MiniMax-M3', ai_vision_model='MiniMax-M3',
        ai_asr_model='asr-1.0', ai_embedding_model='test-embedding',
        ai_embedding_base_url='https://embedding.example.invalid/v1', ai_embedding_api_key='test-embedding-key')
    for field, value in values.items():
        monkeypatch.setattr(settings, field, value)
    return MiniMaxProvider()


@pytest.fixture
def transport(monkeypatch):
    client_class = httpx.Client
    def install(handler):
        monkeypatch.setattr(httpx, 'Client', lambda **kwargs: client_class(
            transport=httpx.MockTransport(handler), **kwargs))
    return install


def completion(value, **extra):
    return {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(value, ensure_ascii=False),
            'reasoning_content': 'This reasoning must never become source material.'}}], **extra}


def test_token_plan_exhaustion_is_distinguished_from_short_rate_limits(minimax, transport):
    transport(lambda request: httpx.Response(429, json={'error': {
        'message': 'Token Plan limit reached. (2056)', 'type': 'rate_limit_error'}}))
    with pytest.raises(ProcessingError) as error:
        minimax.request('/chat/completions', json={})
    assert error.value.code == 'AI_QUOTA_EXCEEDED'
    assert error.value.retryable and error.value.retry_after == 1800


@pytest.mark.parametrize('still_truncated', [False, True])
def test_truncated_structured_reply_has_one_bounded_retry(minimax, transport, still_truncated):
    budgets = []

    def handler(request):
        budgets.append(json.loads(request.content)['max_completion_tokens'])
        if len(budgets) == 1 or still_truncated:
            return httpx.Response(200, json={'choices': [{'finish_reason': 'length',
                                                        'message': {'content': '{"partial":'}}]})
        return httpx.Response(200, json=completion({'verified': True}))

    transport(handler)
    if still_truncated:
        with pytest.raises(ProcessingError) as error:
            minimax.structured('资料', {})
        assert error.value.code == 'AI_OUTPUT_INCOMPLETE'
    else:
        assert minimax.structured('资料', {}) == {'verified': True}
    assert budgets == [8192, 16384]


@pytest.mark.parametrize('single_invalid', [False, True])
def test_missing_visual_field_retries_frames_individually_without_accepting_partial_data(minimax, monkeypatch, single_invalid):
    requests = []

    def structured(prompt, schema, model=None, images=None):
        refs = json.loads(prompt.split('\n', 1)[1])
        requests.append([r['id'] for r in refs])
        entries = [{'image_ref': r['id'], 'ocr_original': '逐字原文', 'ocr_zh': '逐字原文',
                    'description_zh': '画面描述', 'confidence': .9} for r in refs]
        if len(refs) > 1 or single_invalid:
            del entries[-1]['description_zh']
        return {'images': entries}

    monkeypatch.setattr(minimax, 'structured', structured)
    images = [{'id': str(i), 'path': 'unused.jpg', 'time_ms': i * 1000} for i in range(3)]
    if single_invalid:
        with pytest.raises(ProcessingError) as error:
            minimax.describe_visuals(images, {})
        assert error.value.code == 'AI_SCHEMA_INVALID'
        assert requests == [['0', '1', '2'], ['0']]
    else:
        result = minimax.describe_visuals(images, {})
        assert requests == [['0', '1', '2'], ['0'], ['1'], ['2']]
        assert [row['image_ref'] for row in result['ocr_segments']] == ['0', '1', '2']
        assert all(row['text_original'] == '逐字原文' for row in result['ocr_segments'])


@pytest.mark.parametrize('first_invalid', [False, True])
def test_minimax_text_import_and_independent_embeddings(minimax, transport, client, db, first_invalid):
    response = client.post('/api/v1/works/import', data={'platform': 'douyin', 'title': '真实资料测试',
        'body_text': '先保留原文证据。再检查来源。', 'rights_statement': '本测试使用自写资料',
        'original_url': 'https://www.douyin.com/video/1234567890123456789'})
    assert response.status_code == 200
    work_id = response.json()['work_id']
    source = {'id': work_id, 'platform': 'douyin', 'title': '真实资料测试',
        'body_text': '先保留原文证据。再检查来源。', 'original_url': 'https://www.douyin.com/video/1234567890123456789'}
    output = MockProvider().extract_knowledge(source)
    for key in ('transcript_segments', 'ocr_segments', 'visual_segments'):
        del output[key]
    for item in output['knowledge_items']:
        del item['content_original']
        item['source_segment_ref'] = item.pop('source_segment_refs')[0]
    output['limitations'] = ['这是离线契约测试，未真实调用 MiniMax。']
    calls = []
    def handler(request):
        calls.append(request.url.host)
        body = json.loads(request.content)
        if request.url.host == 'api.minimax.cn':
            assert request.url.path == '/v1/chat/completions'
            assert request.headers['authorization'] == 'Bearer test-minimax-key'
            assert body['model'] == 'MiniMax-M3' and body['reasoning_split'] is True
            assert 'response_format' not in body and 'text' not in body
            tool = body['tools'][0]['function']
            assert tool['name'] == 'submit_evidence' and tool['parameters']['type'] == 'object'
            assert work_id in body['messages'][1]['content'][0]['text']
            source_context = json.loads(body['messages'][1]['content'][0]['text'].split('\n', 1)[1])
            assert source_context['content_type'] == 'text'
            assert source_context['reanalysis_limit'].startswith('本次没有可用原视频')
            assert '原视频已删除' not in source_context['reanalysis_limit']
            if first_invalid and len(calls) == 1:
                return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': '{invalid-json'}}]})
            return httpx.Response(200, json={'choices': [{'finish_reason': 'tool_calls', 'message': {'content': None,
                'reasoning_content': 'This reasoning must never become source material.', 'tool_calls': [
                    {'type': 'function', 'function': {'name': 'submit_evidence', 'arguments': json.dumps(output,ensure_ascii=False)}}]}}]})
        assert request.url.host == 'embedding.example.invalid'
        assert request.url.path == '/v1/embeddings'
        assert request.headers['authorization'] == 'Bearer test-embedding-key'
        assert body['model'] == 'test-embedding'
        return httpx.Response(200, json={'data': [{'index': i, 'embedding': [1.0] + [0.0] * (settings.ai_embedding_dimension-1)}
                                               for i in range(len(body['input']))]})
    transport(handler)
    run_until_idle(); db.expire_all()
    if first_invalid:
        job = db.scalar(select(Job).where(Job.work_id == work_id))
        assert job.state == 'waiting' and job.attempt_count == 1 and job.last_error_code == 'AI_SCHEMA_INVALID'
        assert db.get(Work, work_id).current_analysis_id is None
        job.next_retry_at = now(); db.commit()
        run_until_idle(); db.expire_all()
    result = client.get('/api/v1/works/' + work_id).json()
    assert result['processing_state'] == 'completed' and result['analysis']['provider'] == 'minimax'
    assert result['knowledge_items'][0]['content_original'] == source['body_text']
    assert result['segments'] and all('This reasoning' not in s['raw_text'] for s in result['segments'])
    assert db.scalar(select(Embedding)).embedding_model == 'test-embedding'
    assert calls == ['api.minimax.cn'] * (2 if first_invalid else 1) + ['embedding.example.invalid']


def test_minimax_audio_and_images_use_documented_payloads(minimax, transport, tmp_path):
    audio = tmp_path / 'private-name.wav'; audio.write_bytes(b'fixture-audio')
    picture = tmp_path / 'frame.png'; picture.write_bytes(b'fixture-image')
    def handler(request):
        assert request.headers['authorization'] == 'Bearer test-minimax-key'
        if request.url.path == '/v1/speech_to_text':
            body = request.read()
            assert b'name="model"\r\n\r\nasr-1.0' in body
            assert b'name="stream"\r\n\r\nfalse' in body
            assert b'filename="audio.wav"' in body and b'private-name' not in body
            return httpx.Response(200, json={'text': '音频原文。', 'duration': 1.0})
        assert request.url.path == '/v1/chat/completions'
        content = json.loads(request.content)['messages'][1]['content']
        assert content[1]['type'] == 'image_url'
        assert content[1]['image_url']['url'].startswith('data:image/png;base64,')
        return httpx.Response(200, json=completion({'images': [{'image_ref': 'frame-1', 'ocr_original': '原图文字',
            'ocr_zh': '原图文字', 'description_zh': '画面描述', 'confidence': 0.8}]}))
    transport(handler)
    assert minimax.transcribe_audio(str(audio)) == {'text': '音频原文。'}
    visual = minimax.describe_visuals([{'id': 'frame-1', 'path': str(picture), 'time_ms': 2000}], {})
    assert visual['ocr_segments'][0]['image_ref'] == 'frame-1'
    assert visual['visual_segments'][0]['start_ms'] == 2000


@pytest.mark.parametrize('field,value,code', [
    ('cloud_calls_enabled', False, 'AI_WAITING_CONFIGURATION'),
    ('ai_embedding_api_key', '', 'AI_EMBEDDING_WAITING_CONFIGURATION'),
    ('ai_embedding_base_url', '', 'AI_EMBEDDING_WAITING_CONFIGURATION'),
    ('ai_embedding_base_url', 'http://example.invalid/v1', 'AI_CONFIG_INVALID'),
    ('ai_base_url', 'https://api.openai.com/v1', 'AI_CONFIG_INVALID'),
    ('ai_base_url', 'https://api.minimax.cn:invalid/v1', 'AI_CONFIG_INVALID'),
])
def test_minimax_blocks_before_network_when_configuration_missing(minimax, monkeypatch, field, value, code):
    monkeypatch.setattr(settings, field, value)
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: pytest.fail('Must not contact any cloud API'))
    with pytest.raises(ProcessingError) as error:
        provider_for('manual')
    assert error.value.code == code
    assert isinstance(provider_for('mock'), MockProvider)


@pytest.mark.parametrize('code,retryable', [(1002, True), (1004, False), (1008, False), (2049, False), (2013, False)])
def test_minimax_business_errors_are_classified_and_redacted(minimax, transport, code, retryable):
    transport(lambda request: httpx.Response(200, json={'base_resp': {
        'status_code': code, 'status_msg': 'must-not-log-secret'}}))
    with pytest.raises(ProcessingError) as error:
        minimax.structured('资料', {})
    assert error.value.code == f'MINIMAX_{code}' and error.value.retryable is retryable
    assert 'must-not-log-secret' not in error.value.message


@pytest.mark.parametrize('response,code', [
    (completion([]), 'AI_SCHEMA_INVALID'),
    ({'choices': [{'finish_reason': 'length', 'message': {'content': '{}'}}]}, 'AI_OUTPUT_INCOMPLETE'),
    ({'choices': [{'finish_reason': 'stop', 'message': {'content': '```json\n{}\n```'}}]}, 'AI_SCHEMA_INVALID'),
    ({'base_resp': {'status_code': {}}}, 'AI_RESPONSE_INVALID'),
])
def test_minimax_rejects_invalid_or_incomplete_results(minimax, transport, response, code):
    transport(lambda request: httpx.Response(200, json=response))
    with pytest.raises(ProcessingError) as error:
        minimax.structured('资料', {})
    assert error.value.code == code
    if code == 'AI_SCHEMA_INVALID':
        assert error.value.retryable is True


@pytest.mark.parametrize('calls', [
    [{'type': 'function', 'function': {'name': 'unexpected', 'arguments': '{}'}}],
    [{'type': 'function', 'function': {'name': 'submit_evidence', 'arguments': '{}'}}] * 2,
    [{'type': 'function', 'function': {'name': 'submit_evidence', 'arguments': 'invalid-json'}}],
    [{'type': 'function', 'function': {'name': 'submit_evidence', 'arguments': '[]'}}],
    [{'type': 'function', 'function': None}],
    'invalid-calls',
])
def test_minimax_rejects_invalid_tool_results(minimax, transport, calls):
    transport(lambda request: httpx.Response(200, json={'choices': [{'finish_reason': 'tool_calls',
        'message': {'content': '{"must_not_override_invalid_tool": true}', 'tool_calls': calls}}]}))
    with pytest.raises(ProcessingError) as error:
        minimax.structured('验证来源', {'type': 'object'})
    assert error.value.code == 'AI_SCHEMA_INVALID' and error.value.retryable


def test_minimax_empty_images_do_not_call_cloud(minimax, monkeypatch):
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: pytest.fail('Empty images must not cause a request'))
    assert minimax.describe_visuals([], {}) == {'ocr_segments': [], 'visual_segments': []}


def test_minimax_rejects_missing_visual_fields_without_keyerror(minimax, monkeypatch):
    monkeypatch.setattr(minimax, 'structured', lambda *args: {
        'images': [{'image_ref': 'frame-1', 'ocr_original': '可见文字'}]})
    with pytest.raises(ProcessingError) as error:
        minimax.describe_visuals([{'id': 'frame-1', 'path': 'unused.jpg'}], {})
    assert error.value.code == 'AI_SCHEMA_INVALID' and error.value.retryable


def test_minimax_visual_batches_preserve_all_frame_references(minimax, monkeypatch):
    calls = []
    def structured(prompt, schema, model, paths):
        calls.append(paths)
        assert len(paths) <= 3
        return {'images': [{'image_ref': path, 'ocr_original': '文字', 'ocr_zh': '文字',
                            'description_zh': '画面', 'confidence': 1} for path in paths]}
    monkeypatch.setattr(minimax, 'structured', structured)
    images = [{'id': str(i), 'path': str(i), 'time_ms': i * 1000} for i in range(9)]
    result = minimax.describe_visuals(images, {})
    assert len(calls) == 3
    assert [x['image_ref'] for x in result['ocr_segments']] == [x['id'] for x in images]
    assert [x['start_ms'] for x in result['visual_segments']] == [x['time_ms'] for x in images]


def test_video_retry_reuses_saved_audio_and_transcript(db, monkeypatch, tmp_path):
    from app import pipeline
    from app.jobs import process_job
    from app.models import Creator
    owner = Creator(platform='douyin', profile_url='', normalized_profile_url='fixture:retry-cache',
                    display_name='缓存测试', source_mode='manual', tracking_state='stopped')
    db.add(owner); db.flush()
    work = Work(creator_id=owner.id, platform='douyin', title='保存转写', body_text='核对原文。',
                content_type='video', source_mode='manual', temporary_video='fixture/original.mp4',
                processing_state='pending_analysis')
    db.add(work); db.flush()
    job = pipeline.enqueue(db, 'fixture:retry-cache', 'analyze', owner.id, work.id)
    db.commit()
    audio = tmp_path / 'part.wav'; audio.write_bytes(b'fixture')
    calls = {'prepare': 0, 'asr': 0, 'vision': 0}
    def prepare(db, work):
        calls['prepare'] += 1
        work.duration_ms = 1000
        return {'audio_files': [str(audio)], 'images': []}
    def transcribe(*args):
        calls['asr'] += 1
        return {'text': '已保存的真实输入转写。'}
    def visuals(*args):
        calls['vision'] += 1
        if calls['vision'] == 1:
            raise ProcessingError('AI_OUTPUT_INCOMPLETE', '测试：画面结果不完整。', False)
        return {'ocr_segments': [], 'visual_segments': []}
    provider = MockProvider()
    monkeypatch.setattr(pipeline, 'prepare_video', prepare)
    monkeypatch.setattr(pipeline, 'provider_for', lambda mode: provider)
    monkeypatch.setattr(provider, 'transcribe_audio', transcribe)
    monkeypatch.setattr(provider, 'describe_visuals', visuals)
    process_job(job.id); db.expire_all()
    assert db.get(Work, work.id).media_context['transcript_segments'][0]['text_original'] == '已保存的真实输入转写。'
    job = db.get(Job, job.id)
    job.state, job.next_retry_at = 'queued', now(); db.commit()
    process_job(job.id); db.expire_all()
    assert db.get(Work, work.id).processing_state == 'completed'
    assert calls == {'prepare': 1, 'asr': 1, 'vision': 2}


def test_text_only_analysis_rejects_fabricated_video_evidence():
    from app.pipeline import validate_output
    source = {'id': 'text-only', 'platform': 'douyin', 'original_url': '', 'title': '交互动效',
              'body_text': '用术语描述设计需求。', 'images': [], 'transcript_segments': [],
              'ocr_segments': [], 'visual_segments': []}
    output = MockProvider().extract_knowledge(source)
    output['visual_segments'] = [{'start_ms': 0, 'end_ms': 1000, 'frame_ref': 'invented-frame',
                                  'description_zh': '未提供视频却生成的画面描述'}]
    with pytest.raises(ProcessingError) as error:
        validate_output(output, source)
    assert error.value.code == 'AI_REFERENCE_INVALID'


def test_minimax_preserves_evidence_outside_model_output(minimax, monkeypatch):
    source = {'id': 'saved-source', 'platform': 'douyin', 'original_url': '', 'title': '资料',
              'body_text': '先核对来源。', 'images': [],
              'transcript_segments': [{'start_ms': 0, 'end_ms': 1000, 'text_original': '实际转写。', 'text_zh': '实际转写。'}], 'ocr_segments': [],
              'visual_segments': []}
    output = MockProvider().extract_knowledge(source)
    for key in ('transcript_segments', 'ocr_segments', 'visual_segments'):
        del output[key]
    for item in output['knowledge_items']:
        del item['content_original']
        item['source_segment_ref'] = item.pop('source_segment_refs')[0]
    def structured(prompt, schema):
        assert all(key not in schema['properties'] for key in ('transcript_segments', 'ocr_segments', 'visual_segments'))
        assert set(schema['$defs']) == {'Item'}
        assert 'content_original' not in schema['$defs']['Item']['properties']
        return json.loads(json.dumps(output))
    monkeypatch.setattr(minimax, 'structured', structured)
    extracted = minimax.extract_knowledge(source)
    assert extracted['visual_segments'] == []
    assert extracted['transcript_segments'] == source['transcript_segments']
    assert extracted['knowledge_items'][0]['content_original'] == source['body_text']
    output['visual_segments'] = [{'frame_ref': 'invented-frame'}]
    with pytest.raises(ProcessingError) as error:
        minimax.extract_knowledge(source)
    assert error.value.code == 'AI_EVIDENCE_CHANGED'
    del output['visual_segments']
    output['knowledge_items'][0]['source_segment_ref'] = 'visual:99'
    with pytest.raises(ProcessingError) as error:
        minimax.extract_knowledge(source)
    assert error.value.code == 'AI_REFERENCE_INVALID'
    output['knowledge_items'][0]['source_segment_ref'] = {'0': 'body:0'}
    with pytest.raises(ProcessingError) as error:
        minimax.extract_knowledge(source)
    assert error.value.code == 'AI_REFERENCE_INVALID'
    output['knowledge_items'] = {'0': output['knowledge_items'][0]}
    with pytest.raises(ProcessingError) as error:
        minimax.extract_knowledge(source)
    assert error.value.code == 'AI_SCHEMA_INVALID'


def test_minimax_visual_only_knowledge_is_always_inference(minimax, monkeypatch):
    from app.pipeline import validate_output
    source = {'id': 'visual-source', 'platform': 'douyin', 'original_url': '', 'title': '画面验收',
              'body_text': '', 'images': [{'id': 'frame-1'}], 'transcript_segments': [], 'ocr_segments': [],
              'visual_segments': [{'start_ms': 0, 'end_ms': 1000, 'frame_ref': 'frame-1', 'description_zh': '绿色背景。'}]}
    output = MockProvider().extract_knowledge(source)
    for key in ('transcript_segments', 'ocr_segments', 'visual_segments'):
        del output[key]
    item = output['knowledge_items'][0]
    del item['content_original']
    del item['source_segment_refs']
    item['source_segment_ref'] = 'visual:0'
    item['claim_kind'] = 'source_claim'
    monkeypatch.setattr(minimax, 'structured', lambda prompt, schema: output)
    result = validate_output(minimax.extract_knowledge(source), source)
    assert result.knowledge_items[0].claim_kind == 'inference'
    assert result.knowledge_items[0].content_original == '绿色背景。'


def test_minimax_local_embeddings_never_contact_cloud(minimax, monkeypatch):
    from app import local_embeddings
    class Vector:
        def tolist(self):
            return [1.0] + [0.0] * 511
    class Model:
        def embed(self, texts):
            return (Vector() for _ in texts)
    monkeypatch.setattr(settings, 'ai_embedding_provider', 'local')
    monkeypatch.setattr(settings, 'ai_embedding_model', local_embeddings.DEFAULT_MODEL)
    monkeypatch.setattr(settings, 'ai_embedding_dimension', 512)
    monkeypatch.setattr(settings, 'ai_embedding_api_key', '')
    monkeypatch.setattr(settings, 'ai_embedding_base_url', '')
    def load(name, cache, dimension):
        assert name == local_embeddings.DEFAULT_MODEL
        return Model()
    monkeypatch.setattr(local_embeddings, 'load_model', load)
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: pytest.fail('Local embeddings must stay offline'))
    provider = provider_for('manual')
    assert provider.embedding_model == 'local-fastembed:' + local_embeddings.DEFAULT_MODEL
    assert len(provider.embed_texts(['仅本机处理的文字'])[0]) == 512
    monkeypatch.setattr(settings, 'ai_embedding_dimension', 96)
    with pytest.raises(ProcessingError) as error:
        provider.embed_texts(['维度不匹配时禁止写入'])
    assert error.value.code == 'AI_EMBEDDING_INVALID'


def test_openai_transport_still_uses_its_own_endpoint(minimax, monkeypatch, transport):
    from app.providers import CloudProvider
    monkeypatch.setattr(settings, 'ai_base_url', 'https://api.openai.com/v1')
    monkeypatch.setattr(settings, 'ai_api_key', 'test-openai-key')
    def handler(request):
        assert request.url.host == 'api.openai.com'
        assert request.headers['authorization'] == 'Bearer test-openai-key'
        return httpx.Response(200, json={'output': [{'content': [{'type': 'output_text', 'text': '{"ok": true}'}]}]})
    transport(handler)
    assert CloudProvider().structured('验证兼容性', {}) == {'ok': True}
