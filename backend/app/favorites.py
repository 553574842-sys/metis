"""Persist one favorites page at a time; retrieval and learning remain separate jobs."""
from datetime import datetime, timezone
from sqlalchemy import select
from .adapters import ProcessingError
from .db import now
from .models import Creator, FavoriteSync, FavoriteReceipt, Job, Work
from .douyin_cli import DouyinCLI


def enqueue_sync(db, mode='text'):
    from .pipeline import enqueue
    key = DouyinCLI().account_key()
    state = db.scalar(select(FavoriteSync).where(FavoriteSync.account_key == key))
    if not state:
        state = FavoriteSync(account_key=key)
        db.add(state)
        db.flush()
    if state.active_job_id:
        active = db.get(Job, state.active_job_id)
        if active and active.state in {'queued', 'running', 'waiting'}:
            return active
    if state.upper_us is None:
        state.upper_us = int(now().timestamp() * 1_000_000)
        state.cursor_us = state.upper_us
    job = enqueue(db, 'favorites:'+state.id+':'+str(state.upper_us)+':'+str(state.cursor_us), 'sync_favorites',
                  payload={'sync_id': state.id, 'processing_mode': mode})
    if job.state in {'blocked', 'exhausted'}:
        job.payload = {**job.payload, 'processing_mode': mode}
        job.state = 'queued'
        job.attempt_count = 0
        job.next_retry_at = now()
    state.active_job_id = job.id
    db.commit()
    return job


def sync_favorites(db, job):
    from .pipeline import assert_owner, enqueue
    state = db.get(FavoriteSync, job.payload['sync_id'])
    client = DouyinCLI()
    if client.account_key() != state.account_key:
        raise ProcessingError('CLI_ACCOUNT_CHANGED', '当前抖音账号与同步记录不一致，请重新开始同步。', False)
    page = client.list_favorites(state.cursor_us, max(0, state.since_us - 1))
    if client.account_key() != state.account_key:
        raise ProcessingError('CLI_ACCOUNT_CHANGED', '读取期间抖音账号发生变化，当前页未保存。', False)
    assert_owner(db, job)
    if page['has_more'] and page['cursor'] + 1 >= state.cursor_us:
        raise ProcessingError('CLI_CURSOR_STALLED', '收藏边界游标未前进，已保留当前进度。', False)
    # Prevent simultaneous starts from committing the same checkpoint.
    db.refresh(state)
    if state.active_job_id != job.id:
        raise ProcessingError('CLI_SYNC_SUPERSEDED', '同步任务已被替代。', False)
    created = known = 0
    for item in page['items']:
        work = db.scalar(select(Work).where(Work.platform == 'douyin', Work.platform_work_id == item['id']))
        if not work:
            author = item['author']
            creator_url = 'official:douyin:' + (author.get('OpenId') or state.account_key)
            creator = db.scalar(select(Creator).where(Creator.normalized_profile_url == creator_url))
            if not creator:
                creator = Creator(platform='douyin', platform_creator_id=None, profile_url='',
                                  normalized_profile_url=creator_url, display_name=author.get('Nickname') or '抖音收藏作者',
                                  tracking_state='stopped', history_scan_state='not_applicable',
                                  access_state='official_favorites', source_mode='real')
                db.add(creator)
                db.flush()
                creator.next_check_at = None
            published = item.get('published_at')
            try:
                timestamp = datetime.fromtimestamp(published, timezone.utc) if type(published) is int and published > 0 else None
            except (ValueError, OSError, OverflowError):
                raise ProcessingError('CLI_SCHEMA_CHANGED', '作品发布时间无效，游标未推进。', False) from None
            work = Work(creator_id=creator.id, platform='douyin', platform_work_id=item['id'],
                        original_url='https://www.douyin.com/video/'+item['id'], title=item['title'],
                        body_text=item['body_text'], published_at=timestamp, content_type='text', source_mode='real',
                        link_validation='official_favorites_verified')
            db.add(work)
            db.flush()
            enqueue(db, 'capture:'+work.id, 'capture', creator.id, work.id,
                    {'single_capture': True, 'processing_mode': job.payload['processing_mode']})
            created += 1
        else:
            known += 1
        if not db.scalar(select(FavoriteReceipt.id).where(FavoriteReceipt.sync_id == state.id, FavoriteReceipt.work_id == work.id)):
            db.add(FavoriteReceipt(sync_id=state.id, work_id=work.id, page_cursor_us=state.cursor_us, author=item['author']))
    if page['has_more']:
        state.cursor_us = page['cursor'] + 1  # overlap the microsecond boundary; receipts deduplicate it
    else:
        state.since_us = state.upper_us
        state.upper_us = state.cursor_us = None
    job.payload = {**job.payload, 'new_count': created, 'known_count': known, 'has_more': page['has_more'], 'log_id': page['log_id']}
    job.state = 'completed'
    state.active_job_id = None
    db.commit()
