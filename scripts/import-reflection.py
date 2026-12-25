"""Import the reviewed reflection as a separate manual work; preserve its source."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from sqlalchemy import select
from app.config import settings
from app.db import Session, now
from app.models import Analysis, Audit, Creator, Embedding, Knowledge, Relation, Segment, Work
from app.providers import tokens
from app.schemas import KnowledgeOutput


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def original_snapshot(db, work):
    run = db.get(Analysis, work.current_analysis_id)
    return digest({
        'work': {key: getattr(work, key) for key in ('id', 'title', 'body_text', 'original_url', 'current_analysis_id', 'version')},
        'analysis': run.output,
        'knowledge': [
            {key: getattr(item, key) for key in ('id', 'title', 'content_zh', 'content_original', 'claim_kind', 'source_segment_ids')}
            for item in db.scalars(select(Knowledge).where(Knowledge.analysis_id == run.id).order_by(Knowledge.id))
        ],
    })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('file', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    data = json.loads(args.file.read_text(encoding='utf-8'))
    assert data['kind'] == 'source-grounded-reflection-v1'
    fingerprint = digest(data)
    cards = data['cards']
    assert cards and len({card['key'] for card in cards}) == len(cards)
    paragraphs = []
    for card in cards:
        refs = [data['references'][key] for key in card['references']]
        card['excerpt'] = '问题（依据视频转述）：' + card['question']
        card['text'] = '\n'.join([
            'AI推论与参考回答（Codex整理）', card['excerpt'],
            '参考回答：' + card['answer'], '反思与边界：' + card['reflection'], '应用：' + card['apply'],
            *['参考：' + ref['title'] + ' ' + ref['url'] for ref in refs],
        ])
        paragraphs.append(card['title'] + '\n' + card['text'])
    body = '\n\n'.join([data['provenance'], '原视频：' + data['source_url'],
                          *data['limitations'], *paragraphs])

    with Session() as db:
        source = db.get(Work, data['source_work_id'])
        assert source and source.current_analysis_id == data['source_analysis_id']
        assert source.processing_state == 'completed' and source.original_url == data['source_url']
        segment = db.get(Segment, data['source_segment_id'])
        assert segment and segment.analysis_id == source.current_analysis_id and segment.segment_type == 'transcript'
        parents = {item.id: item for item in db.scalars(select(Knowledge).where(Knowledge.analysis_id == source.current_analysis_id))}
        covered = {identity for card in cards for identity in card['source_item_ids']}
        assert covered == set(parents), 'Every original knowledge item must be covered, with no invented parent IDs.'
        before = original_snapshot(db, source)
        existing = db.scalar(select(Work).where(Work.media_context['reflection_key'].as_string() == fingerprint))
        if existing:
            rows = list(db.scalars(select(Knowledge).where(Knowledge.analysis_id == existing.current_analysis_id)))
            assert len(rows) == len(cards) and all(row.claim_kind == 'inference' for row in rows)
            assert {row.content_zh for row in rows} == {card['text'] for card in cards}
            for row in rows:
                vector = db.scalar(select(Embedding).where(Embedding.knowledge_item_id == row.id))
                assert vector and vector.embedding_dimension == 512 and len(vector.embedding) == 512
                assert all(math.isfinite(value) for value in vector.embedding)
                for identity in row.source_segment_ids:
                    proof = db.get(Segment, identity)
                    assert proof and proof.analysis_id == existing.current_analysis_id and row.content_original in proof.raw_text
            print(json.dumps({'existing': True, 'work_id': existing.id, 'knowledge_count': len(rows),
                              'source_fingerprint': before, 'verified': True}, ensure_ascii=False))
            return
        if not args.apply:
            print(json.dumps({'validated': True, 'cards': len(cards), 'source_items_covered': len(covered), 'writes': 0}))
            return
        assert settings.ai_embedding_provider == 'local' and settings.ai_embedding_dimension == 512
        from app.local_embeddings import load_model
        model = load_model(settings.ai_embedding_model, str(settings.data_dir / 'models'), 512)
        vectors = [vector.tolist() for vector in model.embed([card['title'] + '\n' + card['text'] for card in cards], batch_size=1)]
        assert len(vectors) == len(cards) and all(len(vector) == 512 and all(math.isfinite(x) for x in vector) for vector in vectors)
        creator_key = 'manual:codex-reflections:' + source.platform
        creator = db.scalar(select(Creator).where(Creator.normalized_profile_url == creator_key))
        if not creator:
            creator = Creator(platform=source.platform, profile_url='', normalized_profile_url=creator_key,
                              display_name='AI学习反思 · Codex', source_mode='manual', tracking_state='stopped',
                              history_scan_state='manual', access_state='manual')
            db.add(creator)
            db.flush()
            creator.next_check_at = None
        work = Work(id=str(uuid4()), creator_id=creator.id, platform=source.platform, platform_work_id=None,
                    identity_unverified=True, original_url=source.original_url, title=data['title'], body_text=body,
                    source_mode='manual', content_type='text', processing_state='completed', link_validation='not_checked',
                    rights_statement='用户授权对已采集视频进行衍生答题和学习；本记录为Codex参考回答，原视频记录保留。',
                    media_context={'provider': 'codex-reflection', 'reflection_key': fingerprint,
                                   'source_work_id': source.id, 'source_analysis_id': source.current_analysis_id,
                                   'source_segment_id': segment.id, 'references': data['references']}, version=1)
        db.add(work)
        db.flush()
        output = KnowledgeOutput.model_validate({
            'schema_version': 'knowledge_v1', 'platform': source.platform, 'work_id': work.id,
            'source_url': source.original_url, 'title_original': data['title'], 'summary_zh': data['provenance'],
            'language_original': 'zh', 'transcript_segments': [], 'ocr_segments': [], 'visual_segments': [],
            'knowledge_items': [{'type': 'method', 'title': 'AI答题｜' + card['title'], 'content_zh': card['text'],
                                 'content_original': card['excerpt'], 'source_segment_refs': ['body:0'],
                                 'confidence': 0.5, 'claim_kind': 'inference'} for card in cards],
            'creator_thoughts': [], 'expression_style': [], 'action_steps': [card['apply'] for card in cards],
            'cross_creator_candidates': [],
            'limitations': data['limitations'] + ['confidence=0.5为兼容系统字段的未校准默认值，不代表统计置信度。'],
        })
        run = Analysis(work_id=work.id, provider='codex-reflection', model='codex-session',
                       prompt_version='reflection_v1', status='success', completed_at=now(), output=output.model_dump())
        db.add(run)
        db.flush()
        proof = Segment(work_id=work.id, analysis_id=run.id, segment_type='body', raw_text=body, zh_text=body, sequence_no=0)
        db.add(proof)
        db.flush()
        for card, item, vector in zip(cards, output.knowledge_items, vectors):
            assert item.content_original in body
            row = Knowledge(work_id=work.id, analysis_id=run.id, item_type=item.type, title=item.title,
                            content_zh=item.content_zh, content_original=item.content_original, claim_kind='inference',
                            confidence=item.confidence, source_segment_ids=[proof.id], tokens=' '.join(tokens(item.title + ' ' + item.content_zh)))
            db.add(row)
            db.flush()
            db.add(Embedding(knowledge_item_id=row.id, embedding_model='local-fastembed:' + settings.ai_embedding_model,
                             embedding_dimension=512, embedding=vector))
            for parent_id in card['source_item_ids']:
                parent = parents[parent_id]
                db.add(Relation(source_item_id=row.id, target_item_id=parent.id, relation_type='extends', evidence={
                    'claim_kind': 'inference', 'source_excerpt': row.content_original, 'target_excerpt': parent.content_original,
                    'source_work_id': work.id, 'target_work_id': source.id, 'source_analysis_id': source.current_analysis_id,
                    'reason': 'Codex参考回答对原视频提出的问题作补充思考；原视频中的问题与本次答案分别保留。'}))
        work.current_analysis_id = run.id
        db.flush()
        from app.brain_sync import enqueue_work
        job = enqueue_work(db, work) if settings.brain_sync_enabled else None
        db.add(Audit(actor='codex:user-authorized', action='import_video_question_reflections', target_type='work', target_id=work.id,
                     details_redacted={'source_work_id': source.id, 'source_analysis_id': source.current_analysis_id,
                                       'reflection_key': fingerprint, 'knowledge_count': len(cards), 'paid_api_calls': 0}))
        assert original_snapshot(db, source) == before, 'Original source records changed.'
        db.commit()
        print(json.dumps({'created': True, 'work_id': work.id, 'analysis_id': run.id, 'knowledge_count': len(cards),
                          'source_items_covered': len(covered), 'source_unchanged': True,
                          'source_fingerprint': before, 'embedding_dimension': 512, 'paid_api_calls': 0,
                          'brain_sync_job_id': job.id if job else None}, ensure_ascii=False))


if __name__ == '__main__':
    main()
