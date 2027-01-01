import csv
import io
import secrets
import threading
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import FastAPI, APIRouter, Depends, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from PIL import Image
from sqlalchemy import select, func, text, exists
from sqlalchemy.exc import IntegrityError
from .config import settings, ROOT, BUNDLE
from . import settings_store, platform_auth, account
from .db import get_db, Session, now, utc
from .models import Creator, Scan, Work, Asset, Analysis, Segment, Knowledge, Relation, Job, Attempt, Alert, Report, Backup, Key, Principal, Audit, ServiceHeartbeat, WorkTextSource
from .schemas import CreatorInput, Question, Comparison
from .security import authenticate, admin, initialize_admin, create_session, password_matches, digest, direct_local_access
from .adapters import parse_profile, safe_url, capabilities, ProcessingError
from .pipeline import enqueue, enqueue_scan, enqueue_link_capture
from .jobs import local_supervisor
from .knowledge import search, ask, compare, visual_record, visual_records
from .media import free_space, check_space, under, add_asset
from .xhs_favorites import FavoriteSyncInput as XhsFavoriteSyncInput, AutoBreakdownInput as XhsAutoBreakdownInput


def record(row, exclude=()):
    return {col.name: getattr(row, col.name) for col in row.__table__.columns if col.name not in exclude}


def audit(db, request, action, target_type, target_id=None):
    db.add(Audit(actor=getattr(request.state, 'actor', 'admin'), action=action, target_type=target_type, target_id=target_id))


def get_or_404(db, model, identity):
    row = db.get(model, identity)
    if not row:
        raise HTTPException(404, '记录不存在')
    return row


@asynccontextmanager
async def lifespan(app):
    settings_store.load_runtime_settings()
    with Session() as db:
        initialize_admin(db)
    # Prepare local model and candidate caches before accepting interactive requests.
    # Cloud configurations retain lazy loading to avoid startup API charges.
    if settings.ai_provider == 'local' and settings.task_mode == 'local':
        with Session() as db:
            search(db, '检索启动预热', limit=1)
    stop = threading.Event()
    thread = None
    if settings.task_mode == 'local':
        thread = threading.Thread(target=local_supervisor, args=(stop,), daemon=True)
        thread.start()
    yield
    stop.set()
    if thread:
        thread.join(timeout=10)


app = FastAPI(title='Metis · 创作者知识库', version='1.0.0', lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins.split(','), allow_credentials=True,
                   allow_methods=['GET', 'POST'], allow_headers=['Content-Type', 'Authorization', 'X-CSRF-Token'])


@app.middleware('http')
async def request_id(request, call_next):
    request.state.request_id = str(uuid4())
    try:
        response = await call_next(request)
    except Exception:
        response = JSONResponse({'error': {'code': 'INTERNAL_ERROR', 'message': '服务暂时不可用，请检查系统运行监控。',
                                           'retryable': True, 'request_id': request.state.request_id}}, status_code=500)
    response.headers['X-Request-ID'] = request.state.request_id
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
    response.headers['Cache-Control'] = 'no-store' if request.url.path.startswith('/api/') else 'no-cache'
    return response


@app.exception_handler(HTTPException)
async def http_error(request, error):
    return JSONResponse({'error': {'code': f'HTTP_{error.status_code}', 'message': error.detail,
                                  'retryable': False, 'request_id': request.state.request_id}}, status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    # 不回显上传内容、密码或未经白名单过滤的输入字段。
    fields = ', '.join('.'.join(str(x) for x in e['loc']) for e in error.errors())
    return JSONResponse({'error': {'code': 'INVALID_INPUT', 'message': '输入校验失败：' + fields,
                                  'retryable': False, 'request_id': request.state.request_id}}, status_code=422)


@app.exception_handler(ProcessingError)
async def processing_error(request, error):
    return JSONResponse({'error': {'code': error.code, 'message': error.message,
                                  'retryable': error.retryable, 'request_id': request.state.request_id}}, status_code=409)


@app.get('/health/live')
@app.get('/api/v1/health/live')
def live():
    return {'status': 'alive', **({'reflection_model': settings.reflection_text_model}
            if settings.reflection_enabled and settings.reflection_provider == 'local'
            and settings.reflection_base_url.rstrip('/') == 'http://127.0.0.1:1234/v1' else {})}


@app.get('/health/ready', dependencies=[Depends(admin)])
def ready(db=Depends(get_db)):
    db.execute(text('SELECT 1'))
    return {'status': 'ready'}


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=500)


login_attempts = defaultdict(deque)
login_lock = threading.Lock()


@app.post('/api/v1/auth/local')
def local_login(request: Request, response: Response, db=Depends(get_db)):
    if settings.account_required:
        raise HTTPException(403, '请先登录 Metis 账号')
    if not direct_local_access(request):
        raise HTTPException(403, '本机免密入口仅限直接在本机访问')
    token, csrf = create_session(db, local=True)
    response.set_cookie('atlas_session', token, httponly=True, secure=settings.cookie_secure, samesite='strict', max_age=43200)
    response.set_cookie('atlas_csrf', csrf, secure=settings.cookie_secure, samesite='strict', max_age=43200)
    request.state.actor = 'local'
    audit(db, request, 'local_session', 'session')
    db.commit()
    return {'name': 'local', 'csrf_token': csrf}


class AccountRegister(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default='', max_length=60)


class AccountLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


def _check_account_origin(request: Request):
    origin = request.headers.get('origin')
    if origin and origin not in settings.allowed_origins.split(','):
        raise HTTPException(403, '登录来源未获授权')


def _open_account_session(user: dict, request: Request, response: Response, db) -> dict:
    token, csrf = create_session(db, name='account:' + str(user.get('email') or user.get('id') or 'user'))
    response.set_cookie('atlas_session', token, httponly=True, secure=settings.cookie_secure, samesite='strict', max_age=43200)
    response.set_cookie('atlas_csrf', csrf, secure=settings.cookie_secure, samesite='strict', max_age=43200)
    request.state.actor = 'account:' + str(user.get('email') or 'user')
    audit(db, request, 'account_session', 'session', user.get('id'))
    db.commit()
    return {'user': user, 'csrf_token': csrf}


@app.get('/api/v1/account/config')
def account_config():
    return {'required': settings.account_required, 'server_configured': bool(account.server_url())}


@app.post('/api/v1/account/register')
def account_register(payload: AccountRegister, request: Request, response: Response, db=Depends(get_db)):
    _check_account_origin(request)
    user = account.register(payload.email, payload.password, payload.name)
    return _open_account_session(user, request, response, db)


@app.post('/api/v1/account/login')
def account_login(payload: AccountLogin, request: Request, response: Response, db=Depends(get_db)):
    _check_account_origin(request)
    user = account.login(payload.email, payload.password)
    return _open_account_session(user, request, response, db)


@app.post('/api/v1/account/restore')
def account_restore(request: Request, response: Response, db=Depends(get_db)):
    _check_account_origin(request)
    user = account.verify_saved()
    if not user:
        raise HTTPException(401, '请先登录 Metis 账号')
    return _open_account_session(user, request, response, db)


@app.get('/api/v1/account/status')
def account_status():
    stored = account.stored_user()
    if not account.server_url():
        return {'configured': False, 'required': settings.account_required, 'logged_in': False, 'user': stored}
    user = account.verify_saved() if stored else None
    return {'configured': True, 'required': settings.account_required, 'logged_in': bool(user), 'user': user}


@app.post('/api/v1/account/logout')
def account_logout(request: Request, response: Response, db=Depends(get_db), key=Depends(authenticate)):
    account.logout()
    key.revoked_at = now()
    db.merge(key)
    db.commit()
    response.delete_cookie('atlas_session')
    response.delete_cookie('atlas_csrf')
    return {'status': 'logged_out'}


@app.post('/api/v1/auth/login')
def login(payload: Login, request: Request, response: Response, db=Depends(get_db)):
    origin = request.headers.get('origin')
    if origin and origin not in settings.allowed_origins.split(','):
        raise HTTPException(403, '登录来源未获授权')
    address = request.client.host if request.client else 'unknown'
    with login_lock:
        if len(login_attempts) > 1024:
            login_attempts.clear()
        attempts = login_attempts[address]
        while attempts and attempts[0] < now()-timedelta(minutes=5):
            attempts.popleft()
        if len(attempts) >= 5:
            raise HTTPException(429, '登录尝试过多，请 5 分钟后重试')
        attempts.append(now())
    principal = db.scalar(select(Principal).where(Principal.name == 'admin'))
    if not principal or not password_matches(payload.password, principal.password_hash):
        raise HTTPException(401, '密码不正确')
    token, csrf = create_session(db)
    response.set_cookie('atlas_session', token, httponly=True, secure=settings.cookie_secure, samesite='strict', max_age=43200)
    response.set_cookie('atlas_csrf', csrf, secure=settings.cookie_secure, samesite='strict', max_age=43200)
    with login_lock:
        login_attempts[address].clear()
    audit(db, request, 'login', 'session')
    db.commit()
    return {'name': 'admin', 'csrf_token': csrf}


api = APIRouter(prefix='/api/v1', dependencies=[Depends(authenticate)])


@api.get('/auth/me')
def me(request: Request, key=Depends(authenticate)):
    return {'name': key.name, 'scope': key.scope, 'source_mode': settings.ai_provider, 'timezone': settings.app_timezone,
            'local_passwordless': direct_local_access(request),
            'account': account.stored_user() if settings.account_server_url else None}


@api.post('/auth/logout')
def logout(response: Response, db=Depends(get_db), key=Depends(authenticate)):
    key.revoked_at = now()
    db.merge(key)
    db.commit()
    response.delete_cookie('atlas_session')
    response.delete_cookie('atlas_csrf')
    return {'status': 'logged_out'}


def add_creator(db, payload):
    try:
        parsed = parse_profile(payload.profile_url, payload.platform)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    existing = db.scalar(select(Creator).where(Creator.normalized_profile_url == parsed['normalized_profile_url']))
    if existing:
        return existing, False
    from .saved_sync import reject_profile_add
    try:
        reject_profile_add(parsed)
    except ProcessingError as error:
        raise HTTPException(422, error.message) from None
    from .platform_registry import adapter_mode
    mode = adapter_mode(parsed['platform'])
    if mode == 'mock' and urlsplit(parsed['normalized_profile_url']).hostname != 'example.invalid':
        mode = 'real'
    if mode == 'browser':
        mode = 'real'
    default_name = parsed['platform_creator_id'][:18]
    if parsed['platform'] == 'xiaohongshu':
        if parsed['platform_creator_id'] == 'favorites':
            default_name = '我的小红书收藏'
        elif parsed['platform_creator_id'].startswith('board:'):
            default_name = '小红书收藏专辑'
    creator = Creator(**parsed, profile_url=payload.profile_url,
                      display_name=payload.display_name or ('模拟账号 · ' if mode == 'mock' else '')+default_name,
                      source_mode=mode, next_check_at=now()+timedelta(hours=24))
    db.add(creator)
    try:
        db.flush()
        enqueue_scan(db, creator, 'history')
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(Creator).where(Creator.normalized_profile_url == parsed['normalized_profile_url']))
        if existing:
            return existing, False
        raise HTTPException(409, '账号标识已存在，请使用已有账号') from None
    return creator, True


@api.post('/creators', dependencies=[Depends(admin)])
def creator_add(payload: CreatorInput, request: Request, db=Depends(get_db)):
    creator, added = add_creator(db, payload)
    audit(db, request, 'creator_add' if added else 'creator_duplicate', 'creator', creator.id)
    db.commit()
    return {'creator': record(creator), 'added': added}


class Batch(BaseModel):
    text: str = Field(max_length=200000)


@api.get('/xhs/boards')
def xhs_favorite_boards():
    # 列出已登录小红书账号的收藏专辑（收藏夹），便于粘贴 /board/<id> 链接采集。
    from .xhs import BrowserXhsAdapter
    return {'items': BrowserXhsAdapter().list_boards()}


@api.get('/xhs/session')
def xhs_session_status(verify: bool=True):
    # 检查项目独立的小红书登录会话；verify=true 时会短暂打开浏览器向平台确认登录状态。
    from .xhs import BrowserXhsAdapter
    return BrowserXhsAdapter().session_status(verify=verify)


@api.get('/xhs/note')
def xhs_note_detail(ref: str=''):
    # 实时读取单条小红书笔记详情（标题、正文、话题、作者与媒体地址）；ref 可为笔记链接或 24 位笔记 ID。
    from .xhs import BrowserXhsAdapter
    return BrowserXhsAdapter().note_detail(ref)


@api.post('/creators/import', dependencies=[Depends(admin)])
def creator_import(payload: Batch, request: Request, db=Depends(get_db)):
    value = payload.text.lstrip('\ufeff').strip()
    first = value.splitlines()[0] if value else ''
    rows = list(csv.DictReader(io.StringIO(value))) if 'profile_url' in first else [{'profile_url': line.strip()} for line in value.splitlines()]
    if len(rows) > 500:
        raise HTTPException(422, '一次最多导入 500 行')
    result = []
    for number, row in enumerate(rows, 1):
        try:
            creator, added = add_creator(db, CreatorInput(profile_url=row.get('profile_url', ''),
                display_name=row.get('display_name', '') or '', platform=row.get('platform') or None))
            result.append({'row': number, 'status': 'added' if added else 'duplicate', 'creator_id': creator.id})
        except (HTTPException, ValueError) as error:
            db.rollback()
            result.append({'row': number, 'status': 'invalid', 'message': error.detail if isinstance(error, HTTPException) else '输入字段无效'})
    audit(db, request, 'creator_batch_import', 'creator')
    db.commit()
    return {'rows': result, 'added': sum(x['status']=='added' for x in result)}


@api.get('/creators')
def creator_list(db=Depends(get_db)):
    creators = db.scalars(select(Creator).order_by(Creator.created_at.desc())).all()
    return {'items': [{**record(x), 'work_count': db.scalar(select(func.count()).select_from(Work).where(Work.creator_id == x.id))} for x in creators]}


@api.get('/creators/{identity}')
def creator_detail(identity: str, db=Depends(get_db)):
    return record(get_or_404(db, Creator, identity))


@api.post('/creators/{identity}/stop', dependencies=[Depends(admin)])
def creator_stop(identity: str, request: Request, db=Depends(get_db)):
    creator = get_or_404(db, Creator, identity)
    creator.tracking_state, creator.next_check_at = 'stopped', None
    db.execute(Job.__table__.update().where(Job.creator_id == identity, Job.job_type.in_(['scan', 'capture']), Job.state.in_(['queued','waiting','exhausted'])).values(state='canceled'))
    db.execute(Scan.__table__.update().where(Scan.creator_id == identity, Scan.status.in_(['queued','waiting'])).values(status='canceled'))
    audit(db, request, 'stop_tracking_keep_history', 'creator', identity)
    db.commit()
    return {'status': 'stopped', 'history_retained': True}


@api.post('/creators/{identity}/resume', dependencies=[Depends(admin)])
def creator_resume(identity: str, request: Request, db=Depends(get_db)):
    creator = get_or_404(db, Creator, identity)
    release_unconfigured_jobs(db, creator)
    creator.tracking_state, creator.next_check_at = 'tracking', now()
    for job in db.scalars(select(Job).where(Job.creator_id == identity, Job.state == 'canceled', Job.job_type == 'capture')):
        job.state, job.next_retry_at = 'queued', now()
    enqueue_scan(db, creator, 'history' if creator.history_scan_state == 'pending' else 'incremental')
    audit(db, request, 'resume_tracking', 'creator', identity)
    db.commit()
    return record(creator)


def release_unconfigured_jobs(db, creator):
    from .platform_registry import adapter_mode, get_platform
    spec = get_platform(creator.platform)
    browser_ready = bool(spec and spec.implemented and spec.auth_kind == 'browser_session'
                         and settings.platform_requests_enabled and adapter_mode(creator.platform) == 'browser')
    if browser_ready:
        for job in db.scalars(select(Job).where(Job.creator_id == creator.id, Job.state == 'blocked',
                                               Job.last_error_code == 'ACCESS_NOT_CONFIGURED')):
            job.state = 'canceled'


@api.post('/creators/{identity}/scan', dependencies=[Depends(admin)])
def creator_scan(identity: str, request: Request, scan_type: str='incremental', db=Depends(get_db)):
    creator = get_or_404(db, Creator, identity)
    if creator.tracking_state != 'tracking':
        raise HTTPException(409, '请先恢复跟踪')
    if scan_type not in {'history','incremental'}:
        raise HTTPException(422, '扫描类型无效')
    release_unconfigured_jobs(db, creator)
    active = db.scalar(select(Job).where(Job.creator_id == identity, Job.job_type == 'scan', Job.state == 'blocked'))
    if active:
        raise HTTPException(409, '平台访问受限；请先完成真实接入配置。')
    scan = enqueue_scan(db, creator, scan_type)
    audit(db, request, 'request_scan', 'creator', identity)
    db.commit()
    return record(scan)


@api.get('/creators/{identity}/scans')
def scans(identity: str, db=Depends(get_db)):
    get_or_404(db, Creator, identity)
    return {'items': [record(x) for x in db.scalars(select(Scan).where(Scan.creator_id == identity).order_by(Scan.created_at.desc()).limit(100))]}


@api.get('/works')
def works(q: str='', creator_id: str='', platform: str='', state: str='', hook_lab: str='', date_from: str='', date_to: str='',
          limit: int=30, offset: int=0, db=Depends(get_db)):
    query = select(Work, Creator.display_name).join(Creator, Work.creator_id == Creator.id)
    for value, col in [(creator_id, Work.creator_id), (platform, Work.platform), (state, Work.processing_state)]:
        if value:
            query = query.where(col == value)
    if hook_lab:
        from .models import HookLabAnalysis
        completed = exists(select(HookLabAnalysis.id).where(
            HookLabAnalysis.work_id == Work.id,
            HookLabAnalysis.analysis_id == Work.current_analysis_id,
            HookLabAnalysis.status == 'completed'))
        pending = exists(select(Job.id).where(
            Job.work_id == Work.id, Job.job_type == 'hook_lab',
            Job.state.in_(['queued', 'running', 'waiting'])))
        if hook_lab == 'completed':
            query = query.where(completed)
        elif hook_lab == 'pending':
            query = query.where(pending)
        elif hook_lab == 'none':
            query = query.where(~completed, ~pending)
    if q:
        query = query.where(Work.title.contains(q) | Work.body_text.contains(q))
    if date_from:
        query = query.where(Work.published_at >= datetime.fromisoformat(date_from).replace(tzinfo=ZoneInfo(settings.app_timezone)))
    if date_to:
        query = query.where(Work.published_at < datetime.fromisoformat(date_to).replace(tzinfo=ZoneInfo(settings.app_timezone))+timedelta(days=1))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(Work.discovered_at.desc()).limit(max(1,min(limit,100))).offset(max(0,offset))).all()
    items = [{**record(x, ('temporary_video','media_context')), 'creator': name,
              'analysis_mode': x.media_context.get('provider', 'pending')} for x, name in rows]
    if items:
        from .models import HookLabAnalysis
        ids = [item['id'] for item in items]
        current = {item['id']: item.get('current_analysis_id') for item in items}
        runs = db.execute(select(HookLabAnalysis.work_id, HookLabAnalysis.analysis_id, HookLabAnalysis.status)
                          .where(HookLabAnalysis.work_id.in_(ids))).all()
        completed = {work_id for work_id, analysis_id, status in runs
                     if status == 'completed' and analysis_id == current.get(work_id)}
        active = set(db.scalars(select(Job.work_id).where(Job.work_id.in_(ids), Job.job_type == 'hook_lab',
                                                      Job.state.in_(['queued', 'running', 'waiting']))))
        covers = {}
        rank = {'cover': 0, 'image': 1, 'keyframe': 2}
        assets = db.execute(select(Asset.work_id, Asset.id, Asset.asset_type, Asset.source_order)
                            .where(Asset.work_id.in_(ids), Asset.asset_type.in_(list(rank)))
                            .order_by(Asset.source_order)).all()
        for work_id, asset_id, asset_type, order in assets:
            key = (rank[asset_type], order)
            if work_id not in covers or key < covers[work_id][0]:
                covers[work_id] = (key, asset_id)
        for item in items:
            item['hook_lab_status'] = ('completed' if item['id'] in completed
                                       else 'pending' if item['id'] in active else 'none')
            chosen = covers.get(item['id'])
            item['cover_url'] = f'/api/v1/assets/{chosen[1]}' if chosen else None
    return {'items': items, 'total': total}


@api.get('/works/{identity}')
def work_detail(identity: str, db=Depends(get_db)):
    from .skills import work_skills
    from .models import SkillReview
    work = get_or_404(db, Work, identity)
    run = db.get(Analysis, work.current_analysis_id) if work.current_analysis_id else None
    review = db.get(SkillReview,run.id) if run and work.content_type=='video' else None
    return {**record(work, ('temporary_video','media_context')), 'skill_review':review.decision if review else None, 'creator': db.get(Creator, work.creator_id).display_name,
            'assets': [{**record(x, ('file_path',)), 'url': f'/api/v1/assets/{x.id}'} for x in db.scalars(select(Asset).where(Asset.work_id==identity).order_by(Asset.asset_type, Asset.source_order))],
            'text_sources': [record(x) for x in db.scalars(select(WorkTextSource).where(
                WorkTextSource.work_id == identity))],
            'processing_mode': (work.media_context or {}).get('processing_mode', 'deep'),
            'analysis': record(run) if run else None, 'temporary_video_present': bool(work.temporary_video),
            'skills': work_skills(db, identity) if run and work.content_type == 'video' else [],
            'segments': [record(x) for x in db.scalars(select(Segment).where(Segment.analysis_id==work.current_analysis_id).order_by(Segment.segment_type, Segment.sequence_no))],
            'knowledge_items': [record(x) for x in db.scalars(select(Knowledge).where(Knowledge.analysis_id==work.current_analysis_id))],
            'jobs': [record(x, ('lease_token','payload')) for x in db.scalars(select(Job).where(Job.work_id==identity))],
            'analysis_history': [record(x, ('output',)) for x in db.scalars(select(Analysis).where(Analysis.work_id==identity).order_by(Analysis.created_at.desc()))]}


@api.get('/assets/{identity}')
def asset_file(identity: str, db=Depends(get_db)):
    asset = get_or_404(db, Asset, identity)
    try:
        path = under(settings.data_dir, settings.data_dir / asset.file_path)
    except ValueError:
        raise HTTPException(403, '素材路径无效') from None
    if not path.is_file():
        raise HTTPException(404, '素材文件不存在')
    return FileResponse(path)


class CaptureLink(BaseModel):
    share_text: str = Field(min_length=1, max_length=8000)
    processing_mode: Literal['text', 'deep'] = 'deep'


@api.post('/works/capture-link', dependencies=[Depends(admin)])
def work_capture_link(payload: CaptureLink, request: Request, db=Depends(get_db)):
    result = enqueue_link_capture(db, payload.share_text, payload.processing_mode)
    audit(db, request, 'capture_link_existing' if result['existing'] else 'capture_link', 'work', result['work_id'])
    db.commit()
    return result


class FavoriteSyncInput(BaseModel):
    processing_mode: Literal['text', 'deep'] = 'text'


@api.get('/douyin-cli/status', dependencies=[Depends(admin)])
def douyin_cli_status(db=Depends(get_db)):
    from .douyin_cli import DouyinCLI
    from .models import FavoriteSync
    client = DouyinCLI()
    try:
        status = client.auth_status()
        key = client.account_key() if status.get('open_id') else None
        state = db.scalar(select(FavoriteSync).where(FavoriteSync.account_key == key)) if key else None
        job = db.get(Job, state.active_job_id) if state and state.active_job_id else None
        latest = db.scalar(select(Job).where(Job.job_type == 'sync_favorites', Job.payload['sync_id'].as_string() == state.id)
                           .order_by(Job.created_at.desc()).limit(1)) if state else None
        return {'available': True, 'logged_in': status.get('logged_in'), 'expires_at': status.get('expires_at'),
                'continuation': bool(state and state.cursor_us), 'active': bool(job and job.state in {'queued', 'running', 'waiting'}),
                'latest': {'state': latest.state, 'new_count': latest.payload.get('new_count', 0),
                           'known_count': latest.payload.get('known_count', 0), 'error': latest.last_error_message} if latest else None}
    except ProcessingError as error:
        return {'available': False, 'logged_in': False, 'error': error.message}


_douyin_auth_qr: Path | None = None


@api.post('/douyin-cli/auth/start', dependencies=[Depends(admin)])
def douyin_cli_auth_start():
    global _douyin_auth_qr
    from .douyin_cli import DouyinCLI
    result = DouyinCLI().auth_login_begin()
    path = result.get('qr_image_path')
    candidate = Path(path) if path else None
    _douyin_auth_qr = candidate if candidate and candidate.is_file() else None
    if not _douyin_auth_qr:
        raise HTTPException(409, '未能取得授权二维码，请稍后重试。')
    return {'started': True, 'expires_at': result.get('expires_at'),
            'qr_image_url': '/api/v1/douyin-cli/auth/qr?v=' + uuid4().hex}


@api.get('/douyin-cli/auth/qr', dependencies=[Depends(admin)])
def douyin_cli_auth_qr():
    if not _douyin_auth_qr or not _douyin_auth_qr.is_file():
        raise HTTPException(404, '二维码已失效，请重新获取')
    return FileResponse(_douyin_auth_qr, media_type='image/png', headers={'Cache-Control': 'no-store'})


@api.post('/douyin-cli/auth/complete', dependencies=[Depends(admin)])
def douyin_cli_auth_complete():
    from .douyin_cli import DouyinCLI
    client = DouyinCLI()
    result = client.auth_login_complete()
    raw = result.get('status')
    logged = False
    if raw and raw != 'pending':
        try:
            logged = bool(client.auth_status().get('logged_in'))
        except ProcessingError:
            logged = False
    return {'status': raw, 'logged_in': logged}


@api.get('/platforms/saved-sync', dependencies=[Depends(admin)])
def platforms_saved_status():
    from .saved_sync import saved_status
    return saved_status()


@api.post('/platforms/{platform}/saved-sync', dependencies=[Depends(admin)])
def platforms_saved_sync(platform: str, request: Request, payload: FavoriteSyncInput | None = None, db=Depends(get_db)):
    from .saved_sync import enqueue_saved_sync
    job = enqueue_saved_sync(db, platform, (payload.processing_mode if payload else 'text'))
    audit(db, request, 'sync_own_saved', 'platform', platform)
    db.commit()
    return {'job_id': job.id, 'state': job.state}


@api.post('/douyin-cli/sync-favorites', dependencies=[Depends(admin)])
def douyin_cli_sync(payload: FavoriteSyncInput, request: Request, db=Depends(get_db)):
    from .favorites import enqueue_sync
    job = enqueue_sync(db, payload.processing_mode)
    audit(db, request, 'sync_douyin_favorites', 'job', job.id)
    db.commit()
    return {'job_id': job.id, 'state': job.state}


class NightBatchInput(BaseModel):
    creator_id: str
    maximum: int = Field(default=10, ge=1, le=10)


@api.post('/night-batches', dependencies=[Depends(admin)])
def night_batch_start(payload: NightBatchInput, request: Request, db=Depends(get_db)):
    from .night_batch import create, summary
    batch = create(db, get_or_404(db, Creator, payload.creator_id), payload.maximum)
    audit(db, request, 'start_bounded_night_batch', 'job', batch.id)
    db.commit()
    return summary(db, batch)


@api.get('/night-batches')
def night_batches(db=Depends(get_db)):
    from .night_batch import summary, guardian_awake
    batches = db.scalars(select(Job).where(Job.job_type == 'night_batch').order_by(Job.created_at.desc()).limit(5))
    return {'items': [{**summary(db, batch), 'sleep_prevention_active': guardian_awake(batch)} for batch in batches]}


@api.post('/night-batches/{identity}/stop', dependencies=[Depends(admin)])
def night_batch_stop(identity: str, request: Request, db=Depends(get_db)):
    from .night_batch import stop, summary
    batch = get_or_404(db, Job, identity)
    if batch.job_type != 'night_batch':
        raise HTTPException(404, '批次不存在')
    stop(db, batch)
    audit(db, request, 'stop_bounded_night_batch', 'job', batch.id)
    db.commit()
    return summary(db, batch)


@api.post('/works/import', dependencies=[Depends(admin)])
async def work_import(request: Request, platform: str=Form(...), title: str=Form(...), body_text: str=Form(''),
                      original_url: str=Form(''), rights_statement: str=Form(...), creator_id: str=Form(''),
                      platform_work_id: str=Form(''), files: list[UploadFile]=File(default=[]), db=Depends(get_db)):
    from .platform_registry import get_platform
    spec = get_platform(platform)
    if spec is None or not spec.manual_import or not title.strip() or len(title)>1000 or len(body_text)>200000 or len(files)>32 or len(rights_statement.strip())<5:
        raise HTTPException(422, '请提供已登记平台、标题及至少 5 字的素材权利声明；一次最多 32 张图片、1 个视频或 1 个音频。')
    try:
        safe_url(original_url, True)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if platform_work_id and db.scalar(select(Work).where(Work.platform==platform, Work.platform_work_id==platform_work_id)):
        raise HTTPException(409, '该平台作品 ID 已存在')
    creator = db.get(Creator, creator_id) if creator_id else db.scalar(select(Creator).where(Creator.normalized_profile_url=='manual:'+platform))
    if creator_id and not creator:
        raise HTTPException(404, '创作者不存在')
    if creator and creator.platform != platform:
        raise HTTPException(422, '素材平台与账号不匹配')
    if not creator:
        creator = Creator(platform=platform, profile_url='', normalized_profile_url='manual:'+platform,
                          display_name='人工导入 · '+spec.label, source_mode='manual',
                          tracking_state='stopped', access_state='manual', history_scan_state='manual', next_check_at=None)
        db.add(creator)
        db.flush()
        creator.next_check_at = None
    work = Work(creator_id=creator.id, platform=platform, platform_work_id=platform_work_id or None,
                identity_unverified=not bool(platform_work_id), original_url=original_url, title=title, body_text=body_text,
                rights_statement=rights_statement, source_mode='manual', processing_state='pending_analysis',
                content_type='text', link_validation='not_checked' if original_url else 'missing', published_at=None)
    db.add(work)
    db.flush()
    written = []
    total_bytes = 0
    try:
        check_space()
        for order, upload in enumerate(files):
            suffix = Path(upload.filename or '').suffix.lower()
            video = suffix in {'.mp4','.mov','.webm','.mkv'}
            audio = suffix in {'.mp3','.m4a','.wav','.ogg','.flac'}
            if suffix not in {'.png','.jpg','.jpeg','.webp','.mp4','.mov','.webm','.mkv','.mp3','.m4a','.wav','.ogg','.flac'} or ((video or audio) and len(files)>1):
                raise HTTPException(422, '接受 PNG/JPG/WebP 图片，或单个 MP4/MOV/WebM/MKV 视频，或单个 MP3/M4A/WAV/OGG/FLAC 音频；不同类型请分别导入。')
            folder = settings.data_dir / ('temporary_video' if video else 'temporary_audio' if audio else 'images') / work.id
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / ('original'+suffix if video or audio else str(order)+suffix)
            written.append(path)
            with path.open('wb') as output:
                while chunk := await upload.read(1024*1024):
                    total_bytes += len(chunk)
                    if total_bytes > settings.max_upload_mb*1024*1024:
                        raise HTTPException(413, '上传文件总量超过配置上限')
                    output.write(chunk)
            if video or audio:
                work.temporary_video = path.relative_to(settings.data_dir).as_posix()
                work.content_type = 'video' if video else 'audio'
            else:
                with Image.open(path) as picture:
                    if picture.format not in {'PNG','JPEG','WEBP'}:
                        raise HTTPException(422, '图片实际格式无效')
                    picture.verify()
                add_asset(db, work, path, 'image', order)
                work.content_type = 'image'
        enqueue(db, f'analyze:{work.id}:initial', 'analyze', creator.id, work.id)
        audit(db, request, 'manual_import', 'work', work.id)
        db.commit()
    except Exception:
        db.rollback()
        for path in written:
            under(settings.data_dir, path).unlink(missing_ok=True)
        raise
    return {'work_id': work.id, 'source_mode': 'manual', 'processing_state': 'pending_analysis', 'source_missing': not bool(original_url)}


@api.post('/works/{identity}/reanalyze', dependencies=[Depends(admin)])
def reanalyze(identity: str, request: Request, db=Depends(get_db)):
    work = get_or_404(db, Work, identity)
    jobs = db.scalars(select(Job).where(Job.work_id==identity, Job.job_type=='analyze')
                      .order_by(Job.created_at.desc(), Job.id.desc())).all()
    active = next((job for job in jobs if job.state in {'queued', 'running', 'waiting'}), None)
    if active:
        return {'job_id': active.id}
    key = f'analyze:{identity}:{work.version+1}:after:{jobs[0].id if jobs else "manual"}'
    try:
        with db.begin_nested():
            job = enqueue(db, key, 'analyze', work.creator_id, work.id, {'reanalysis': True})
    except IntegrityError:
        job = db.scalar(select(Job).where(Job.idempotency_key == key))
        if not job:
            raise
    for previous in jobs:
        if previous.state in {'exhausted', 'blocked'}:
            previous.state, previous.next_retry_at = 'canceled', None
    if work.processing_state == 'failed_retryable':
        work.processing_state = 'pending_analysis'
    audit(db, request, 'reanalyze_saved_materials', 'work', work.id)
    db.commit()
    return {'job_id': job.id, 'limitation': '原视频已删除后，仅使用保存的转写、原图、关键帧。'}


@api.get('/skills')
def skill_library(q: str='', tag: str='', limit: int=18, offset: int=0,
                  view: Literal['verified','pending','reference','all']='all', db=Depends(get_db)):
    from .skills import library
    return library(db, q[:200], tag[:32], max(0, offset), min(50, max(1, limit)), view)


@api.get('/knowledge/search')
def knowledge_search(q: str='', platform: str='', creator_id: str='', date_from: str='', date_to: str='', topic: str='',
                     limit: int=20, offset: int=0, tag: str='', sort: Literal['relevance', 'newest', 'oldest']='relevance',
                     prefer_exact: bool=False, db=Depends(get_db)):
    from .knowledge_tags import LABELS
    if tag and tag not in LABELS:
        raise HTTPException(422, '知识标签无效')
    try:
        return search(db, q[:4000], {'platforms': [platform] if platform else [], 'creator_ids': [creator_id] if creator_id else [],
                                    'date_from': date_from, 'date_to': date_to, 'topic': topic,
                                    'tags': [tag] if tag else []}, max(1,min(limit,100)), max(0,offset), sort, prefer_exact=prefer_exact)
    except ValueError:
        raise HTTPException(422, '日期格式无效') from None


@api.get('/knowledge/tags')
def knowledge_tags(db=Depends(get_db)):
    from .knowledge_tags import catalog
    return catalog(db)


@api.get('/knowledge/items/{identity}')
def knowledge_item(identity: str, db=Depends(get_db)):
    from .knowledge_tags import labels
    if identity.startswith('image:'):
        hit = next(visual_records(db, {}, asset_id=identity.split(':', 1)[1]), None)
        if hit is None:
            raise HTTPException(404, '记录不存在')
        item = visual_record(*hit, 1.0)
        return {**item, 'id': identity, 'content_zh': item['summary'], 'content_original': item['evidence_excerpt'],
                'segments': [record(get_or_404(db, Segment, segment_id)) for segment_id in item['source_segment_ids']]}
    if identity.startswith('reflection:'):
        from .models import LearningReflection
        from .reflections import evidence_record as reflection_evidence
        row = get_or_404(db, LearningReflection, identity.split(':', 1)[1])
        if row.status != 'completed':
            raise HTTPException(409, '深入学习尚未完成')
        work = db.get(Work, row.work_id)
        item = reflection_evidence(row, work, db.get(Creator, work.creator_id))
        return {**item, 'id': identity, 'content_zh': item['summary'], 'content_original': item['evidence_excerpt'],
                'segments': [record(get_or_404(db, Segment, identity)) for identity in item['source_segment_ids']]}
    item = get_or_404(db, Knowledge, identity)
    work = db.get(Work, item.work_id)
    return {**record(item), 'source_url': work.original_url, 'source_mode': work.source_mode,
            'tags': labels(item.title, item.content_zh, work.title), 'learned_at': utc(item.created_at).isoformat(),
            'segments': [record(get_or_404(db, Segment, identity)) for identity in item.source_segment_ids]}


@api.get('/learning/context', dependencies=[Depends(admin)])
def learning_context():
    from .reflections import context_snapshot
    return context_snapshot()


from .reflections import LearningContext


@api.post('/learning/context', dependencies=[Depends(admin)])
def learning_context_save(payload: LearningContext, request: Request, db=Depends(get_db)):
    from .reflections import save_context
    result = save_context(payload)
    audit(db, request, 'update_learning_context', 'learning_context')
    db.commit()
    return result


@api.get('/works/{identity}/reflection')
def work_reflection(identity: str, db=Depends(get_db)):
    from .models import LearningReflection
    from .reflections import detail
    work = get_or_404(db, Work, identity)
    row = db.scalar(select(LearningReflection).where(LearningReflection.work_id == work.id,
        LearningReflection.analysis_id == work.current_analysis_id).order_by(LearningReflection.created_at.desc()).limit(1))
    return {'enabled': settings.reflection_enabled, 'mode': settings.reflection_provider,
            'reflection': detail(db, row) if row else None}


@api.post('/works/{identity}/reflection', dependencies=[Depends(admin)])
def work_reflection_create(identity: str, request: Request, db=Depends(get_db)):
    from .reflections import enqueue_reflection, detail
    row, job = enqueue_reflection(db, get_or_404(db, Work, identity))
    audit(db, request, 'deepen_learning', 'reflection', row.id)
    db.commit()
    return {'job_id': job.id, 'reflection': detail(db, row)}


@api.get('/works/{identity}/hook-lab')
def work_hook_lab(identity: str, db=Depends(get_db)):
    from .models import HookLabAnalysis
    from .hook_lab import detail
    work = get_or_404(db, Work, identity)
    running = db.scalar(select(Job.id).where(Job.work_id == work.id, Job.job_type == 'hook_lab',
                                            Job.state.in_(['queued', 'running', 'waiting'])).limit(1))
    row = db.scalar(select(HookLabAnalysis).where(HookLabAnalysis.work_id == work.id,
        HookLabAnalysis.analysis_id == work.current_analysis_id).order_by(HookLabAnalysis.created_at.desc()).limit(1))
    if row is None:
        latest = db.scalar(select(HookLabAnalysis).where(HookLabAnalysis.work_id == work.id)
                           .order_by(HookLabAnalysis.created_at.desc()).limit(1))
        if not running and latest and latest.status != 'completed':
            row = latest
    supported = bool(work.processing_state == 'completed' and work.current_analysis_id)
    return {'enabled': settings.hook_lab_enabled, 'supported': supported,
            'hook_lab': detail(db, row) if row else None}


@api.post('/works/{identity}/hook-lab', dependencies=[Depends(admin)])
def work_hook_lab_create(identity: str, request: Request, db=Depends(get_db)):
    from .hook_lab import enqueue_hook_lab, detail
    row, job = enqueue_hook_lab(db, get_or_404(db, Work, identity))
    audit(db, request, 'create_hook_lab', 'hook_lab', row.id)
    db.commit()
    return {'job_id': job.id, 'hook_lab': detail(db, row)}


@api.get('/xhs/favorites/status')
def xhs_favorites_status(verify: bool=False, db=Depends(get_db)):
    from .xhs_favorites import status
    return status(db, verify=verify)


@api.get('/xhs/favorites/boards')
def xhs_favorites_boards():
    from .xhs_favorites import boards
    return boards()


@api.post('/xhs/favorites/sync', dependencies=[Depends(admin)])
def xhs_favorites_sync(payload: XhsFavoriteSyncInput, request: Request, db=Depends(get_db)):
    from .xhs_favorites import sync
    result = sync(db, payload)
    audit(db, request, 'sync_xhs_favorites', 'creator', result['creator_id'])
    db.commit()
    return result


@api.post('/xhs/favorites/auto-breakdown', dependencies=[Depends(admin)])
def xhs_favorites_auto_breakdown(payload: XhsAutoBreakdownInput, request: Request, db=Depends(get_db)):
    from .hook_lab import auto_settings, save_favorites_preference
    save_favorites_preference(payload.enabled)
    audit(db, request, 'update_favorites_auto_breakdown', 'hook_lab_setting', 'favorites_auto_hook_lab')
    db.commit()
    return auto_settings()


@api.post('/knowledge/ask')
def knowledge_ask(payload: Question, db=Depends(get_db)):
    return ask(db, payload.question, payload.filters)


@api.post('/knowledge/compare')
def knowledge_compare(payload: Comparison, db=Depends(get_db)):
    return compare(db, payload.question, payload.creator_ids, payload.filters)


@api.get('/knowledge/relations')
def relations(item_id: str='', db=Depends(get_db)):
    query = select(Relation)
    if item_id:
        query = query.where((Relation.source_item_id==item_id)|(Relation.target_item_id==item_id))
    rows = db.scalars(query.order_by(Relation.created_at.desc()).limit(100)).all()
    result = []
    for row in rows:
        left, right = db.get(Knowledge,row.source_item_id), db.get(Knowledge,row.target_item_id)
        if left.analysis_id != db.get(Work,left.work_id).current_analysis_id or right.analysis_id != db.get(Work,right.work_id).current_analysis_id:
            continue
        result.append({**record(row), 'source_title': left.title, 'target_title': right.title,
                       'source_url': db.get(Work,left.work_id).original_url, 'target_url': db.get(Work,right.work_id).original_url})
    return {'items': result}


@api.get('/brain/status')
def brain_status(db=Depends(get_db)):
    from .brain_sync import status
    return status(db)


@api.post('/brain/sync', dependencies=[Depends(admin)])
def brain_sync(request: Request, db=Depends(get_db)):
    from .brain_sync import enqueue_all
    result = enqueue_all(db)
    audit(db, request, 'sync_knowledge_to_local_brain', 'brain')
    db.commit()
    return result


@api.get('/reports/daily')
def reports(db=Depends(get_db)):
    return {'items': [record(x) for x in db.scalars(select(Report).order_by(Report.report_date.desc()).limit(90))]}


@api.get('/reports/daily/{date}')
def report_get(date: str, db=Depends(get_db)):
    row = db.scalar(select(Report).where(Report.report_date==date, Report.timezone==settings.app_timezone))
    if not row:
        raise HTTPException(404, '当天报告尚未生成')
    return record(row)


@api.post('/reports/daily/{date}/generate', dependencies=[Depends(admin)])
def report_generate(date: str, request: Request, db=Depends(get_db)):
    try:
        datetime.strptime(date, '%Y-%m-%d')
    except ValueError:
        raise HTTPException(422, '报告日期无效') from None
    if date > now().astimezone(ZoneInfo(settings.app_timezone)).date().isoformat():
        raise HTTPException(422, '不能生成未来日期的报告')
    job = db.scalar(select(Job).where(Job.idempotency_key==f'report:{settings.app_timezone}:{date}'))
    if job and job.state in {'queued','waiting','running'}:
        return {'job_id': job.id}
    if job:
        job.state, job.next_retry_at, job.attempt_count = 'queued', now(), 0
    else:
        job = enqueue(db, f'report:{settings.app_timezone}:{date}', 'report', payload={'date':date})
    audit(db, request, 'generate_daily_report', 'report', date)
    db.commit()
    return {'job_id': job.id}


@api.get('/overview')
def overview(db=Depends(get_db)):
    states = dict(db.execute(select(Work.processing_state,func.count()).group_by(Work.processing_state)).all())
    today = now().astimezone(ZoneInfo(settings.app_timezone)).date()
    midnight = datetime.combine(today, datetime.min.time(), tzinfo=ZoneInfo(settings.app_timezone))
    return {'creator_count': db.scalar(select(func.count()).select_from(Creator)),
            'tracking_count': db.scalar(select(func.count()).select_from(Creator).where(Creator.tracking_state=='tracking')),
            'work_count': sum(states.values()), 'states': states,
            'knowledge_count': db.scalar(select(func.count()).select_from(Knowledge).join(Work,Knowledge.work_id==Work.id).where(Knowledge.analysis_id==Work.current_analysis_id)),
            'today_knowledge_count': db.scalar(select(func.count()).select_from(Knowledge).where(Knowledge.created_at>=midnight)),
            'unread_alerts': db.scalar(select(func.count()).select_from(Alert).where(Alert.read_at.is_(None),Alert.resolved_at.is_(None))),
            'today': today.isoformat(), 'timezone': settings.app_timezone, 'mode': settings.ai_provider,
            'recent_knowledge': search(db,limit=5)['items'], 'recent_works': works(limit=5,db=db)['items']}


@api.get('/system/health', dependencies=[Depends(admin)])
def system_health(db=Depends(get_db)):
    db.execute(text('SELECT 1'))
    services = [{'name':'api','status':'healthy'}, {'name':'database','status':'healthy','detail':db.bind.dialect.name}]
    for name in ['scheduler','worker-capture','worker-analysis']:
        row = db.get(ServiceHeartbeat,name)
        status = 'healthy' if row and (now()-utc(row.seen_at)).total_seconds()<300 else 'unavailable'
        services.append({'name':name,'status':status,'last_seen_at':row.seen_at if row else None})
    import shutil
    services.append({'name':'ffmpeg','status':'healthy' if shutil.which('ffmpeg') else 'unavailable'})
    if settings.task_mode=='celery':
        import redis
        try:
            redis.Redis.from_url(settings.redis_url,socket_connect_timeout=2,socket_timeout=2).ping()
            services.append({'name':'redis','status':'healthy'})
        except Exception:
            services.append({'name':'redis','status':'unavailable'})
    configured = settings_store.ai_configured()
    return {'services':services,'task_mode':settings.task_mode,'ai':{'provider':settings.ai_provider,'status':'mock' if settings.ai_provider=='mock' else 'configured_not_tested' if configured else 'waiting_configuration'},
            'report_schedule':{'hour':settings.report_hour,'minute':settings.report_minute,'timezone':settings.app_timezone},
            'platform_real_status':'not_tested'}


@api.get('/system/jobs', dependencies=[Depends(admin)])
def system_jobs(state: str='', db=Depends(get_db)):
    query = select(Job)
    if state:
        query = query.where(Job.state==state)
    return {'items': [record(x,('payload','lease_token')) for x in db.scalars(query.order_by(Job.updated_at.desc()).limit(150))]}


@api.get('/learning/status')
def learning_status(response: Response, run_id: str='', creator_id: str='', q: str='',
                    offset: int=0, limit: int=12, db=Depends(get_db)):
    from .learning import status
    response.headers['Cache-Control'] = 'no-store'
    return status(db, run_id, creator_id, q[:200], max(0, offset), min(30, max(1, limit)))


@api.get('/system/jobs/{identity}/attempts', dependencies=[Depends(admin)])
def attempts(identity: str, db=Depends(get_db)):
    return {'items':[record(x) for x in db.scalars(select(Attempt).where(Attempt.job_id==identity).order_by(Attempt.started_at))]}


@api.get('/system/alerts', dependencies=[Depends(admin)])
def system_alerts(db=Depends(get_db)):
    return {'items':[record(x) for x in db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(150))]}


@api.post('/system/alerts/{identity}/read', dependencies=[Depends(admin)])
def alert_read(identity: str, request: Request, resolve: bool=False, db=Depends(get_db)):
    alert = get_or_404(db,Alert,identity)
    alert.read_at = now()
    if resolve:
        alert.resolved_at = now()
    audit(db,request,'resolve_alert' if resolve else 'read_alert','alert',identity)
    db.commit()
    return record(alert)


@api.get('/system/storage', dependencies=[Depends(admin)])
def storage(db=Depends(get_db)):
    return {**free_space(),'asset_count':db.scalar(select(func.count()).select_from(Asset)),
            'permanent_bytes':db.scalar(select(func.coalesce(func.sum(Asset.byte_size),0))),
            'pending_video_cleanup':db.scalar(select(func.count()).select_from(Work).where(Work.temporary_video.is_not(None))),
            'backup_configured':settings.backup_dir.exists()}


@api.get('/system/backups', dependencies=[Depends(admin)])
def backups(db=Depends(get_db)):
    return {'items':[record(x,('target','manifest_path')) for x in db.scalars(select(Backup).order_by(Backup.started_at.desc()).limit(30))]}


@api.post('/system/backups', dependencies=[Depends(admin)])
def backup_start(request: Request, db=Depends(get_db)):
    active = db.scalar(select(Job).where(Job.job_type=='backup', Job.state.in_(['queued','running','waiting'])))
    if active:
        return {'job_id':active.id}
    job = enqueue(db,'backup:'+str(uuid4()),'backup')
    audit(db,request,'request_backup','backup',job.id)
    db.commit()
    return {'job_id':job.id}


@api.get('/system/adapters', dependencies=[Depends(admin)])
def adapters():
    return {'items':capabilities()}


@api.get('/platforms/registry', dependencies=[Depends(admin)])
def platforms_registry():
    from .platform_registry import catalog
    return catalog()


@api.get('/settings/ai', dependencies=[Depends(admin)])
def settings_ai():
    return settings_store.ai_view()


@api.post('/settings/ai', dependencies=[Depends(admin)])
def settings_ai_update(payload: dict, request: Request, db=Depends(get_db)):
    view = settings_store.update_ai(payload)
    audit(db, request, 'update_ai_settings', 'settings', settings.ai_provider)
    db.commit()
    return view


@api.post('/settings/ai/test', dependencies=[Depends(admin)])
def settings_ai_test(payload: dict):
    return settings_store.test_ai(payload)


@api.get('/settings/platforms', dependencies=[Depends(admin)])
def settings_platforms():
    return settings_store.platform_view()


@api.post('/settings/platforms', dependencies=[Depends(admin)])
def settings_platforms_update(payload: dict, request: Request, db=Depends(get_db)):
    view = settings_store.update_platform(payload)
    audit(db, request, 'update_platform_settings', 'settings', payload.get('platform', 'platform'))
    db.commit()
    return view


@api.get('/platforms/status', dependencies=[Depends(admin)])
def platforms_status():
    from .platform_registry import implemented_platforms
    return {'items': [platform_auth.status(spec.id) for spec in implemented_platforms()
                      if spec.auth_kind == 'browser_session' and spec.login_script]}


@api.post('/platforms/{platform}/login', dependencies=[Depends(admin)])
def platform_login(platform: str, request: Request, payload: dict | None = None, db=Depends(get_db)):
    result = platform_auth.start_login(platform, (payload or {}).get('channel'))
    audit(db, request, 'start_platform_login', 'platform', platform)
    db.commit()
    return result


class KeyInput(BaseModel):
    name: str = Field(min_length=1,max_length=100)


@api.get('/system/api-keys', dependencies=[Depends(admin)])
def api_keys(db=Depends(get_db)):
    return {'items':[record(x,('key_hash','csrf_hash')) for x in db.scalars(select(Key).where(Key.kind=='agent').order_by(Key.created_at.desc()))]}


@api.post('/system/api-keys', dependencies=[Depends(admin)])
def key_create(payload: KeyInput, request: Request, db=Depends(get_db)):
    value = 'atlas_'+secrets.token_urlsafe(40)
    key = Key(name=payload.name,key_hash=digest(value),kind='agent',scope='read')
    db.add(key)
    db.flush()
    audit(db,request,'create_readonly_api_key','api_key',key.id)
    db.commit()
    return {'id':key.id,'key':value,'scope':'read','message':'仅显示一次，请保存到你的密钥管理器。'}


@api.post('/system/api-keys/{identity}/revoke', dependencies=[Depends(admin)])
def key_revoke(identity: str, request: Request, db=Depends(get_db)):
    key = get_or_404(db,Key,identity)
    if key.kind!='agent':
        raise HTTPException(422,'只能撤销 Agent Key')
    key.revoked_at = now()
    audit(db,request,'revoke_api_key','api_key',identity)
    db.commit()
    return {'status':'revoked'}


@api.get('/openapi.json', dependencies=[Depends(admin)])
def openapi():
    return app.openapi()


from .skill_routes import router as skill_router
api.include_router(skill_router)
app.include_router(api)
from .inbox import router as inbox_router, admin_router as inbox_admin_router
app.include_router(inbox_router)
app.include_router(inbox_admin_router)
dist = BUNDLE / 'frontend' / 'dist'
if (dist / 'assets').exists():
    app.mount('/assets',StaticFiles(directory=dist/'assets'),name='frontend_assets')


@app.get('/{path:path}')
def frontend(path: str):
    if path.startswith(('api/','health/')):
        raise HTTPException(404,'接口不存在')
    if (dist/'index.html').is_file():
        return FileResponse(dist/'index.html')
    raise HTTPException(503,'前端尚未构建，请在 frontend 中执行 npm run build。')
