"""Xiaohongshu favorites/board sync, status and automatic breakdown progress."""
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from sqlalchemy import select

from .adapters import ProcessingError
from .config import settings
from .db import now, utc
from .hook_lab import auto_settings
from .models import Creator, HookLabAnalysis, Job, Scan, Work
from .schemas import StrictModel

BOARD_ID = re.compile(r'[0-9a-f]{24}')


class FavoriteSyncInput(StrictModel):
    kind: Literal['favorites', 'board'] = 'favorites'
    board_id: str = ''
    display_name: str = ''


class AutoBreakdownInput(StrictModel):
    enabled: bool


def _adapter():
    from .xhs import BrowserXhsAdapter
    return BrowserXhsAdapter()


def _is_favorite_creator(creator):
    if creator.platform != 'xiaohongshu':
        return False
    identity = creator.platform_creator_id or ''
    return identity == 'favorites' or identity.startswith('board:')


def session_info(verify=False):
    path = settings.xhs_session_file
    base = {'session_exists': path.is_file(),
            'session_saved_at': datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat() if path.is_file() else None,
            'verified': False, 'logged_in': False}
    if not base['session_exists']:
        return {**base, 'checked': 'session_file_missing'}
    try:
        result = _adapter().session_status(verify=verify)
    except ProcessingError as error:
        return {**base, 'checked': 'error', 'error': error.message}
    return {**base, **result}


def _latest_scan(db, creator):
    return db.scalar(select(Scan).where(Scan.creator_id == creator.id)
                     .order_by(Scan.created_at.desc(), Scan.id.desc()).limit(1))


def _collection_metrics(db, creator):
    works = db.scalars(select(Work).where(Work.creator_id == creator.id)).all()
    work_ids = [work.id for work in works]
    current_analysis = {work.id: work.current_analysis_id for work in works}
    completed_breakdowns = 0
    pending_breakdowns = 0
    if work_ids:
        rows = db.execute(select(HookLabAnalysis.work_id, HookLabAnalysis.analysis_id, HookLabAnalysis.status)
                          .where(HookLabAnalysis.work_id.in_(work_ids))).all()
        completed_work_ids = {work_id for work_id, analysis_id, status in rows
                              if status == 'completed' and analysis_id == current_analysis.get(work_id)}
        completed_breakdowns = len(completed_work_ids)
        active = set(db.scalars(select(Job.work_id).where(
            Job.work_id.in_(work_ids), Job.job_type == 'hook_lab',
            Job.state.in_(['queued', 'running', 'waiting']))))
        parsed = {work.id for work in works if work.processing_state == 'completed'}
        pending_breakdowns = len((parsed - completed_work_ids) | active)
    return {'work_count': len(works), 'parsed_count': sum(1 for work in works if work.processing_state == 'completed'),
            'breakdown_completed': completed_breakdowns, 'breakdown_pending': pending_breakdowns}


def collection_status(db, creator):
    scan = _latest_scan(db, creator)
    metrics = _collection_metrics(db, creator)
    identity = creator.platform_creator_id or ''
    kind = 'favorites' if identity == 'favorites' else 'board'
    latest_scan = None
    if scan:
        latest_scan = {'id': scan.id, 'scan_type': scan.scan_type, 'status': scan.status,
                       'discovered_count': scan.discovered_count, 'known_count': scan.known_count,
                       'started_at': utc(scan.started_at).isoformat() if scan.started_at else None,
                       'finished_at': utc(scan.finished_at).isoformat() if scan.finished_at else None,
                       'error': scan.error}
    return {'creator_id': creator.id, 'display_name': creator.display_name, 'kind': kind,
            'board_id': identity[6:] if kind == 'board' else None, 'tracking_state': creator.tracking_state,
            'source_mode': creator.source_mode, 'latest_scan': latest_scan, **metrics}


def status(db, verify=False):
    favorites = db.scalars(select(Creator).where(Creator.platform == 'xiaohongshu')
                           .order_by(Creator.created_at)).all()
    collections = [collection_status(db, creator) for creator in favorites if _is_favorite_creator(creator)]
    totals = {
        'collections': len(collections),
        'work_count': sum(item['work_count'] for item in collections),
        'parsed_count': sum(item['parsed_count'] for item in collections),
        'new_in_latest_scan': sum((item['latest_scan'] or {}).get('discovered_count', 0) for item in collections),
        'breakdown_completed': sum(item['breakdown_completed'] for item in collections),
        'breakdown_pending': sum(item['breakdown_pending'] for item in collections),
    }
    return {'session': session_info(verify=verify), 'collections': collections, 'totals': totals,
            'auto_breakdown': auto_settings(), 'platform_requests_enabled': settings.platform_requests_enabled,
            'adapter_mode': settings.adapter_xhs_mode}


def boards():
    items = _adapter().list_boards()
    return {'items': items}


def sync(db, payload):
    from .pipeline import enqueue_scan
    board_id = payload.board_id.strip() if payload.board_id else ''
    if payload.kind == 'board':
        if not BOARD_ID.fullmatch(board_id):
            raise ProcessingError('XHS_BOARD_INVALID', '收藏专辑 ID 必须是 24 位十六进制字符。', False)
        identity = 'board:' + board_id
        normalized = 'xhs-collect:' + identity
        profile_url = 'https://www.xiaohongshu.com/board/' + board_id
        default_name = '小红书收藏专辑 · ' + board_id[:6]
    else:
        identity = 'favorites'
        normalized = 'xhs-collect:favorites'
        profile_url = ''
        default_name = '我的小红书收藏'
    name = (payload.display_name or '').strip()[:100] or default_name
    creator = db.scalar(select(Creator).where(Creator.platform == 'xiaohongshu',
                                               Creator.platform_creator_id == identity))
    if creator is None:
        creator = db.scalar(select(Creator).where(Creator.normalized_profile_url == normalized))
    created = False
    if creator is None:
        if not settings.xhs_session_file.is_file():
            raise ProcessingError('XHS_LOGIN_REQUIRED', '请先运行 node scripts/xhs-login.cjs chrome（或 msedge）完成小红书登录。', False)
        creator = Creator(platform='xiaohongshu', platform_creator_id=identity, profile_url=profile_url,
                          normalized_profile_url=normalized, display_name=name, tracking_state='tracking',
                          history_scan_state='pending', access_state='xhs_favorites', source_mode='real',
                          next_check_at=now() + timedelta(hours=24))
        db.add(creator)
        db.flush()
        created = True
    else:
        if payload.display_name and payload.display_name.strip() and creator.display_name != name:
            creator.display_name = name
        if creator.tracking_state != 'tracking':
            creator.tracking_state = 'tracking'
        if not creator.next_check_at:
            creator.next_check_at = now() + timedelta(hours=24)
    scan = enqueue_scan(db, creator, 'incremental')
    db.commit()
    return {'creator_id': creator.id, 'scan_id': scan.id, 'status': scan.status, 'created': created,
            'collection': collection_status(db, creator)}
