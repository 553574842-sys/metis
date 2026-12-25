import copy
from datetime import timedelta
import pytest
from sqlalchemy import select

from app import hook_lab, providers
from app.adapters import ProcessingError
from app.config import settings
from app.db import now
from app.jobs import run_until_idle
from app.models import Creator, HookLabAnalysis, Work
from app.pipeline import enqueue_scan


def make_xhs_creator(client, db, identity='xhs-hook-demo'):
    response = client.post('/api/v1/creators', json={
        'profile_url': f'https://example.invalid/mock/xiaohongshu/user/{identity}', 'display_name': '演示 · 小红书'})
    assert response.status_code == 200
    db.expire_all()
    return db.scalar(select(Creator).where(Creator.platform == 'xiaohongshu', Creator.platform_creator_id == identity))


def test_hook_lab_generates_structured_breakdown_for_completed_work(client, db):
    creator = make_xhs_creator(client, db)
    run_until_idle()
    db.expire_all()
    works = db.scalars(select(Work).where(Work.creator_id == creator.id, Work.source_mode == 'mock')).all()
    assert works and all(work.processing_state == 'completed' for work in works)
    work = next(item for item in works if item.title)
    before = client.get(f'/api/v1/works/{work.id}/hook-lab').json()
    assert before['enabled'] is True and before['supported'] is True and before['hook_lab'] is None
    assert work.id in {item['id'] for item in client.get('/api/v1/works?hook_lab=none').json()['items']}
    assert work.id not in {item['id'] for item in client.get('/api/v1/works?hook_lab=completed').json()['items']}

    response = client.post(f'/api/v1/works/{work.id}/hook-lab')
    assert response.status_code == 200
    job_id = response.json()['job_id']
    assert response.json()['hook_lab']['status'] == 'queued'
    # 重复点击复用同一幂等任务，不重复调用模型。
    assert client.post(f'/api/v1/works/{work.id}/hook-lab').json()['job_id'] == job_id

    run_until_idle()
    result = client.get(f'/api/v1/works/{work.id}/hook-lab').json()['hook_lab']
    assert result['status'] == 'completed' and result['provider'] == 'mock'
    output = result['output']
    assert output['schema_version'] == 'hook_lab_v1'
    assert output['hook']['hook_type'] in {'curiosity_gap', 'shocking_stat', 'bold_claim', 'question', 'visual_hook', 'pattern_interrupt', 'other'}
    assert 1 <= output['hook']['strength'] <= 5 and output['hook']['hook_text']
    assert 2 <= len(output['script_structure']) <= 8
    assert 2 <= len(output['viral_reasons']) <= 3
    assert len(output['rewrite_directions']) == 3
    for direction in output['rewrite_directions']:
        assert direction['suitable_platforms']
        assert direction['adaptations']['xiaohongshu']['title'] and direction['adaptations']['xiaohongshu']['hashtags']
        assert direction['adaptations']['shipinhao']['spoken_opening']
    assert output['limitations']
    db.expire_all()
    assert db.get(Work, work.id).processing_state == 'completed'
    assert db.scalar(select(HookLabAnalysis).where(HookLabAnalysis.work_id == work.id)).status == 'completed'
    listed = client.get('/api/v1/works?hook_lab=completed').json()
    assert work.id in {item['id'] for item in listed['items']}
    assert listed['total'] >= 1
    assert work.id not in {item['id'] for item in client.get('/api/v1/works?hook_lab=none').json()['items']}


def test_hook_lab_requires_completed_parse(client, db):
    creator = make_xhs_creator(client, db, 'xhs-pending')
    work = Work(creator_id=creator.id, platform='xiaohongshu', platform_work_id='pending-1',
                title='等待解析的小红书笔记', source_mode='mock', processing_state='pending_analysis')
    db.add(work)
    db.commit()
    status = client.get(f'/api/v1/works/{work.id}/hook-lab').json()
    assert status['supported'] is False and status['hook_lab'] is None
    response = client.post(f'/api/v1/works/{work.id}/hook-lab')
    assert response.status_code == 409 and response.json()['error']['code'] == 'HOOK_LAB_SOURCE_NOT_READY'


def test_hook_lab_can_be_disabled(client, db, monkeypatch):
    creator = make_xhs_creator(client, db, 'xhs-disabled')
    run_until_idle()
    work = db.scalar(select(Work).where(Work.creator_id == creator.id))
    monkeypatch.setattr(settings, 'hook_lab_enabled', False)
    status = client.get(f'/api/v1/works/{work.id}/hook-lab').json()
    assert status['enabled'] is False
    response = client.post(f'/api/v1/works/{work.id}/hook-lab')
    assert response.status_code == 409 and response.json()['error']['code'] == 'HOOK_LAB_DISABLED'


def test_hook_lab_rejects_unknown_refs_and_ungrounded_hook():
    source = {'work': {'content_type': 'image', 'source_mode': 'mock'}, 'basis': [
        {'ref': 'title:0', 'kind': 'title', 'start_ms': None, 'end_ms': None, 'text': '为什么你的笔记没人看？'},
        {'ref': 'body:0', 'kind': 'body', 'start_ms': None, 'end_ms': None, 'text': '先给结论，再解释方法。'}]}
    valid = hook_lab.mock_generate(source)
    assert hook_lab.check_output(valid, source).hook.hook_text == '为什么你的笔记没人看？'
    bad_ref = copy.deepcopy(valid)
    bad_ref['hook']['basis_refs'] = ['transcript:9']
    with pytest.raises(ProcessingError) as error:
        hook_lab.check_output(bad_ref, source)
    assert error.value.code == 'HOOK_LAB_REFERENCE_INVALID'
    bad_quote = copy.deepcopy(valid)
    bad_quote['hook']['hook_text'] = '这是模型自己编出来的一句话'
    with pytest.raises(ProcessingError) as error:
        hook_lab.check_output(bad_quote, source)
    assert error.value.code == 'HOOK_LAB_REFERENCE_INVALID'


def test_hook_lab_cloud_repairs_once_after_schema_error(monkeypatch):
    source = {'work': {'content_type': 'video', 'source_mode': 'real'}, 'basis': [
        {'ref': 'transcript:0', 'kind': 'transcript', 'start_ms': 0, 'end_ms': 3000, 'text': '你知道为什么大多数笔记没人看吗？'},
        {'ref': 'title:0', 'kind': 'title', 'start_ms': None, 'end_ms': None, 'text': '小红书起号方法'}]}
    prompts = []
    valid = hook_lab.mock_generate(source)
    valid['hook']['hook_text'] = '你知道为什么大多数笔记没人看吗？'
    calls = iter([{'schema_version': 'hook_lab_v1'}, valid])

    class FakeProvider:
        name = 'openai'
        model = 'test-text-model'

        def structured(self, prompt, schema, model=None):
            prompts.append(prompt)
            return next(calls)

    monkeypatch.setattr(settings, 'ai_provider', 'openai')
    monkeypatch.setattr(providers, 'provider_for', lambda mode=None: FakeProvider())
    output = hook_lab.generate(source, 'openai', 'test-text-model')
    assert len(prompts) == 2
    assert '上次输出未通过校验' in prompts[1]
    assert output['hook']['hook_text'] == '你知道为什么大多数笔记没人看吗？'
    assert output['rewrite_directions'][0]['adaptations']['shipinhao']['caption_tip']


def make_favorite_creator(db, platform='xiaohongshu', identity='favorites'):
    normalized = 'https://www.xiaohongshu.com/user/profile/demo?tab=fav' if platform == 'xiaohongshu' else 'official:douyin:demo'
    row = Creator(platform=platform, platform_creator_id=identity if platform == 'xiaohongshu' else None,
                  profile_url='', normalized_profile_url=normalized, display_name='我的小红书收藏',
                  tracking_state='tracking', source_mode='mock', next_check_at=now() + timedelta(days=1),
                  access_state='available' if platform == 'xiaohongshu' else 'official_favorites')
    db.add(row)
    db.flush()
    return row


def test_new_favorite_works_are_broken_down_automatically_with_full_video_script(db, monkeypatch):
    creator = make_favorite_creator(db)
    enqueue_scan(db, creator, 'history')
    db.commit()
    run_until_idle()
    db.expire_all()
    works = db.scalars(select(Work).where(Work.creator_id == creator.id)).all()
    assert len(works) == 6 and all(work.processing_state == 'completed' for work in works)
    rows = db.scalars(select(HookLabAnalysis).where(HookLabAnalysis.work_id.in_([work.id for work in works]))).all()
    assert len(rows) == 6 and all(row.status == 'completed' for row in rows)
    by_work = {row.work_id: row for row in rows}
    video = next(work for work in works if work.content_type == 'video')
    video_output = by_work[video.id].output
    assert video_output['full_text_kind'] == 'transcript'
    assert video_output['full_text'] == '模拟音频：仅验证声画处理管线，未执行真实 ASR。'
    assert video_output['full_text_label'] == '完整视频文案（语音转写）'
    assert len(video_output['rewrite_directions']) == 3
    image = next(work for work in works if work.content_type == 'image')
    image_output = by_work[image.id].output
    assert image_output['full_text_kind'] == 'body' and image_output['full_text'] == image.body_text


def test_favorites_auto_breakdown_can_be_disabled(db, monkeypatch):
    monkeypatch.setattr(settings, 'favorites_auto_hook_lab', False)
    creator = make_favorite_creator(db)
    enqueue_scan(db, creator, 'history')
    db.commit()
    run_until_idle()
    db.expire_all()
    works = db.scalars(select(Work).where(Work.creator_id == creator.id)).all()
    assert works and all(work.processing_state == 'completed' for work in works)
    assert not db.scalars(select(HookLabAnalysis).where(HookLabAnalysis.work_id.in_([work.id for work in works]))).all()


def test_favorites_creator_detection_and_full_text_composition():
    favorites = Creator(platform='xiaohongshu', platform_creator_id='favorites', profile_url='', normalized_profile_url='https://www.xiaohongshu.com/user/profile/demo?tab=fav', display_name='收藏', source_mode='real')
    board = Creator(platform='xiaohongshu', platform_creator_id='board:0123456789abcdef01234567', profile_url='', normalized_profile_url='https://www.xiaohongshu.com/board/0123456789abcdef01234567', display_name='专辑', source_mode='real')
    douyin = Creator(platform='douyin', platform_creator_id=None, profile_url='', normalized_profile_url='official:douyin:demo', display_name='抖音收藏', source_mode='real', access_state='official_favorites')
    normal = Creator(platform='xiaohongshu', platform_creator_id='abc', profile_url='', normalized_profile_url='https://www.xiaohongshu.com/user/profile/abc', display_name='普通', source_mode='real')
    assert hook_lab.is_favorites_creator(favorites) and hook_lab.is_favorites_creator(board)
    assert hook_lab.is_favorites_creator(douyin) and not hook_lab.is_favorites_creator(normal)
    video_source = {'work': {'content_type': 'video'}, 'basis': [
        {'ref': 'transcript:0', 'kind': 'transcript', 'start_ms': 0, 'end_ms': 1000, 'text': '第一段口播。'},
        {'ref': 'transcript:1', 'kind': 'transcript', 'start_ms': 1000, 'end_ms': 2000, 'text': '第二段口播。'}]}
    full = hook_lab.full_text_for(video_source)
    assert full['kind'] == 'transcript' and full['text'] == '第一段口播。\n第二段口播。'
    silent_video = {'work': {'content_type': 'video'}, 'basis': [
        {'ref': 'title:0', 'kind': 'title', 'start_ms': None, 'end_ms': None, 'text': '无声视频'}]}
    assert hook_lab.full_text_for(silent_video)['kind'] == 'missing'
    note = {'work': {'content_type': 'image'}, 'basis': [
        {'ref': 'title:0', 'kind': 'title', 'start_ms': None, 'end_ms': None, 'text': '标题'},
        {'ref': 'body:0', 'kind': 'body', 'start_ms': None, 'end_ms': None, 'text': '完整小红书图文正文。'}]}
    assert hook_lab.full_text_for(note) == {'text': '完整小红书图文正文。', 'kind': 'body', 'label': '完整笔记文案'}
