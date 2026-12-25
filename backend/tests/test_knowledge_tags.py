from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import knowledge_tags
from app.knowledge import search
from app.models import Analysis, Asset, Creator, Embedding, Knowledge, Segment, Work
from app.providers import mock_embedding, tokens


def records(db):
    creator = Creator(platform='douyin', profile_url='', normalized_profile_url='tags-test', display_name='标签测试',
                      source_mode='mock', tracking_state='stopped')
    db.add(creator)
    db.flush()
    results = []
    for index, title in enumerate(['公共术语：游戏关卡设计', '公共术语：React 前端 UI 组件',
                                    '公共术语：LOGO 品牌识别', '公共术语：边界标记 Holiday', '公共术语：游戏玩法']):
        instant = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=index)
        work = Work(creator_id=creator.id, platform='douyin', title=title, body_text=title,
                    original_url='https://example.invalid/mock/douyin/video/' + str(index),
                    source_mode='mock', processing_state='completed', media_context={'provider': 'mock'},
                    published_at=datetime(2026, 12, 1, tzinfo=timezone.utc) - timedelta(days=index))
        db.add(work)
        db.flush()
        analysis = Analysis(work_id=work.id, provider='mock', model='test', status='success')
        db.add(analysis)
        db.flush()
        work.current_analysis_id = analysis.id
        item = Knowledge(work_id=work.id, analysis_id=analysis.id, item_type='knowledge', title=title,
                         content_zh=title, content_original=title, claim_kind='source_claim', confidence=1,
                         source_segment_ids=['body:0'], tokens=' '.join(tokens(title)), created_at=instant)
        db.add(item)
        db.flush()
        vector = mock_embedding(title)
        db.add(Embedding(knowledge_item_id=item.id, embedding_model='mock-hash-v1',
                         embedding_dimension=len(vector), embedding=vector))
        results.append(item)
    db.commit()
    return results


def test_tags_and_sql_filter_agree_for_each_knowledge_item(db):
    items = records(db)
    for key in knowledge_tags.LABELS:
        expected = {item.id for item in items if key in {tag['id'] for tag in knowledge_tags.labels(item.title, item.content_zh)}}
        actual = {item.id for item in db.scalars(select(Knowledge).where(knowledge_tags.condition(key)))}
        assert actual == expected
    assert knowledge_tags.labels('Holiday Vanguard', '') == [{'id': 'uncategorized', 'label': '待分类'}]
    assert {'ui_design', 'software'} <= {t['id'] for t in knowledge_tags.labels('React 前端 UI 组件', '')}


def test_tag_filter_is_exact_and_only_current_completed_knowledge_is_in_catalog(db):
    items = records(db)
    first = items[0]
    stale = Knowledge(work_id=first.work_id, analysis_id=first.analysis_id, item_type='knowledge',
                      title='已过期的游戏原文', content_zh='游戏', content_original='游戏',
                      claim_kind='source_claim', confidence=1, source_segment_ids=[])
    # It belongs to a previous analysis, so neither results nor tag counts may include it.
    old = Analysis(work_id=first.work_id, provider='mock', model='test', status='success')
    db.add(old)
    db.flush()
    stale.analysis_id = old.id
    db.add(stale)
    db.commit()
    result = search(db, '', {'tags': ['game_design']})
    assert {row['knowledge_item_id'] for row in result['items']} == {items[0].id, items[4].id}
    assert all('game_design' in {tag['id'] for tag in row['tags']} for row in result['items'])
    catalog = knowledge_tags.catalog(db)
    assert next(row['count'] for row in catalog['items'] if row['id'] == 'game_design') == 2
    assert search(db, '', {'tags': ['game_design'], 'platforms': ['xiaohongshu']})['total'] == 0


def test_both_time_orders_apply_before_pagination_and_after_keyword_matching(db):
    items = records(db)
    for query in ['', '公共术语']:
        oldest = search(db, query, {}, limit=2, offset=1, sort='oldest')
        newest = search(db, query, {}, limit=2, offset=1, sort='newest')
        assert [row['knowledge_item_id'] for row in oldest['items']] == [items[1].id, items[2].id]
        assert [row['knowledge_item_id'] for row in newest['items']] == [items[3].id, items[2].id]
        assert oldest['total'] == newest['total'] == 5
    filtered = search(db, '公共术语', {'tags': ['game_design']}, sort='oldest')
    assert [row['knowledge_item_id'] for row in filtered['items']] == [items[0].id, items[4].id]
    assert filtered['items'][0]['learned_at'].startswith('2026-01-01')


def test_tag_and_sort_api_and_ai_questions_share_the_filter(client, db):
    items = records(db)
    response = client.get('/api/v1/knowledge/search', params={'tag': 'game_design', 'sort': 'oldest'})
    assert response.status_code == 200
    assert [row['knowledge_item_id'] for row in response.json()['items']] == [items[0].id, items[4].id]
    assert client.get('/api/v1/knowledge/tags').json()['method'] == 'content_rules'
    assert client.get('/api/v1/knowledge/search?tag=unknown').status_code == 422
    assert client.get('/api/v1/knowledge/search?sort=unsafe').status_code == 422
    answer = client.post('/api/v1/knowledge/ask', json={'question': '公共术语', 'filters': {'tags': ['game_design']}})
    assert answer.status_code == 200
    assert {row['knowledge_item_id'] for row in answer.json()['citations']} == {items[0].id, items[4].id}
    assert client.post('/api/v1/knowledge/ask', json={'question': '公共术语', 'filters': {'tags': 'game_design'}}).status_code == 409


def test_clothing_and_website_synonyms_match_without_rewriting_source_tokens(db):
    items = records(db)
    item = items[3]
    item.content_zh = '服装参考数据库，网页提供分类检索。'
    item.tokens = ' '.join(tokens(item.title + ' ' + item.content_zh))
    stored_tokens = item.tokens
    embedding = db.scalar(select(Embedding).where(Embedding.knowledge_item_id == item.id))
    embedding.embedding = mock_embedding(item.title + ' ' + item.content_zh)
    db.commit()
    result = search(db, '建模衣物网站', prefer_exact=True)
    assert result['mode'] == 'hybrid'
    hit = next(row for row in result['items'] if row['knowledge_item_id'] == item.id)
    # Both 衣物/服装 and 网站/网页 match, counted once each among the three query terms.
    assert hit['relevance'] >= .4333
    db.expire_all()
    assert db.get(Knowledge, item.id).tokens == stored_tokens


def test_explicit_direct_search_finds_logo_across_case_and_spacing(client, db, monkeypatch):
    items = records(db)
    items[2].title = 'LOGO 设计方法'
    items[2].content_zh = '从品牌的实际用途入手。'
    db.commit()

    def unexpected_embedding(*args):
        raise AssertionError('Direct matches should return without an embedding call')

    monkeypatch.setattr('app.knowledge.mock_embedding', unexpected_embedding)
    response = client.get('/api/v1/knowledge/search', params={'q': 'logo设计', 'prefer_exact': 'true'})
    assert response.status_code == 200
    result = response.json()
    assert result['mode'] == 'exact' and result['total'] == 1
    assert result['items'][0]['knowledge_item_id'] == items[2].id


def test_image_description_and_ocr_are_searchable_beside_exact_knowledge(client, db):
    items = records(db)
    direct, visual = items[0], items[2]
    direct.title = '立方体的造型'
    direct.content_zh = '立方体标志设计概要。'
    visual.title = '方块和留白'
    visual.content_zh = '两个方块错位。'
    asset = Asset(work_id=visual.work_id, asset_type='image', file_path='images/example.webp',
                  source_order=2, sha256='0' * 64, byte_size=24)
    db.add(asset)
    db.flush()
    for kind, evidence in [('visual', '深底上的立方体图形。'), ('ocr', 'Taxwiser')]:
        db.add(Segment(work_id=visual.work_id, analysis_id=visual.analysis_id, image_asset_id=asset.id,
                       segment_type=kind, raw_text=evidence, zh_text=evidence, sequence_no=0))
    db.commit()

    def retrieve(query, **filters):
        response = client.get('/api/v1/knowledge/search', params={
            'q': query, 'tag': 'brand', 'prefer_exact': 'true', **filters})
        assert response.status_code == 200
        return response.json()['items']

    assert [item['knowledge_item_id'] for item in retrieve('立方体')] == [direct.id, 'image:' + asset.id]
    for query in ('Taxwiser', '空间感'):
        hit, = retrieve(query)
        assert hit['image_asset_id'] == asset.id
        assert hit['evidence_excerpt'] == 'Taxwiser'
        assert 'brand' in {tag['id'] for tag in hit['tags']}
    assert not retrieve('Taxwiser', creator_id='different-author')
    assert visual.id in {item['knowledge_item_id'] for item in retrieve('方块')}
    detail = client.get('/api/v1/knowledge/items/image:' + asset.id)
    assert detail.status_code == 200
    assert {segment['segment_type'] for segment in detail.json()['segments']} == {'visual', 'ocr'}


def test_search_cache_refreshes_after_external_commit_and_rollback(db):
    from app.db import Session
    item = records(db)[0]
    search(db, '公共术语')
    with Session() as other:
        changed = other.get(Knowledge, item.id)
        changed.title = '缓存刷新独特词'
        changed.content_zh = changed.title
        other.commit()
    assert any(row['knowledge_item_id'] == item.id
               for row in search(db, '缓存刷新独特词', prefer_exact=True)['items'])
    original = db.get(Knowledge, item.id)
    original.title = '事务内部独特词'
    original.content_zh = original.title
    db.flush()
    assert any(row['knowledge_item_id'] == item.id
               for row in search(db, '事务内部独特词', prefer_exact=True)['items'])
    db.rollback()
    assert all(row['title'] != '事务内部独特词'
               for row in search(db, '公共术语')['items'])
