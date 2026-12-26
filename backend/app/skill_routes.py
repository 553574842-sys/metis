"""Authenticated Skill lookup, local recompilation and bounded renderer."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from subprocess import SubprocessError

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from starlette.background import BackgroundTask

from .db import get_db, now
from .models import SkillProcedure
from .security import admin
from .skill_learning import compile_work
from .skill_models import stage
from .adapters import ProcessingError
from .skill_packages import instructions, build_package, package_name
from .skills import card
from . import skill_zoom

router = APIRouter()
_render_slot = BoundedSemaphore(1)
_learn_slot = BoundedSemaphore(1)


def lookup(db, identity):
    result = card(db, identity)
    if not result:
        raise HTTPException(404, '技能不存在或已被新版本替代。')
    return result


@router.get('/skills/{identity}')
def detail(identity: str, db=Depends(get_db)):
    item = lookup(db, identity)
    return {'id': identity, 'status': item['status'], 'executor': item['procedure']['executor'],
            'instructions': instructions(item), 'proof': item['proof']}


@router.get('/skills/{identity}/package')
def package(identity: str, db=Depends(get_db)):
    item = lookup(db, identity)
    return Response(build_package(item), media_type='application/zip',
                    headers={'Content-Disposition': f'attachment; filename="{package_name(item)}.zip"'})


@router.post('/works/{identity}/skills', dependencies=[Depends(admin)])
def compile_saved(identity: str, db=Depends(get_db)):
    if not _learn_slot.acquire(False):
        raise HTTPException(409, '正在提炼另一条视频。')
    try:
        result = compile_work(db,identity,stage('generation'))
        db.commit()
        return result
    except ProcessingError as exc:
        raise HTTPException(503, 'Skill 生成 · '+exc.message) from None
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '资料刚刚更新，请刷新。') from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    finally:
        _learn_slot.release()


class TextRequest(BaseModel):
    text: str = Field(default='',max_length=3500)


@router.post('/skills/{identity}/evaluate', dependencies=[Depends(admin)])
def compare_text(identity:str, data:TextRequest, db=Depends(get_db)):
    from .skill_evaluation import evaluate
    if not _learn_slot.acquire(False):
        raise HTTPException(409,'另一条任务正在运行。')
    try:
        result=evaluate(db,identity,stage('execution'),judge=stage('review'),request=data.text.strip() or None)
        db.commit()
        return result
    except ProcessingError as exc:
        raise HTTPException(503,('试用素材 · ' if exc.code=='SKILL_MATERIAL' else '模型调用 · ')+exc.message) from None
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    finally:
        _learn_slot.release()


@router.post('/skills/{identity}/execute', dependencies=[Depends(admin)])
def run_text(identity:str,data:TextRequest,db=Depends(get_db)):
    from .skill_evaluation import generate,contract_issues
    item=lookup(db,identity)
    if item['procedure']['executor']!='reasoning' or not data.text.strip():
        raise HTTPException(409,'需要文本型技能和非空输入。')
    db.commit()
    try:
        output=generate(stage('execution'),data.text,instructions(item))
        spec=item['procedure']
        errors=contract_issues(data.text,output,spec)
        if errors:
            raise HTTPException(422,'成品验收失败：'+' '.join(errors))
        return {'output':output, 'status':item['status']}
    except ProcessingError as exc:
        raise HTTPException(503,('试用素材 · ' if exc.code=='SKILL_MATERIAL' else '模型调用 · ')+exc.message) from None


@router.post('/skills/{identity}/render', dependencies=[Depends(admin)])
def render(identity: str, pictures: list[UploadFile] = File(...), width: int = Form(1920),
           height: int = Form(1080), fps: int = Form(30), seconds: float | None = Form(None), db=Depends(get_db)):
    item = lookup(db, identity)
    if item['procedure']['executor'] != 'zoom_sequence':
        raise HTTPException(409, '此技能尚未绑定渲染工具。')
    if not 2 <= len(pictures) <= skill_zoom.MAX_IMAGES:
        raise HTTPException(422, '请选择 2–24 张连续扩图。')
    db.commit()
    if not _render_slot.acquire(False):
        raise HTTPException(409, '存在正在渲染的任务，请稍后重试。')
    temp = TemporaryDirectory(prefix='metis-render-')
    sent = False
    try:
        files, total = [], 0
        for i, upload in enumerate(pictures):
            path = Path(temp.name)/f'{i:03}.image'
            with path.open('wb') as out:
                while chunk := upload.file.read(1024*1024):
                    total += len(chunk)
                    if total > 180*1024*1024:
                        raise HTTPException(413, '总大小超过 180 MB。')
                    out.write(chunk)
            files.append(path)
        target = Path(temp.name)/'zoom.mp4'
        report = skill_zoom.render(files, target, width, height, fps, seconds)
        with target.open('rb') as f:
            report.update(sha256=hashlib.file_digest(f,'sha256').hexdigest(), at=now().isoformat())
        db.expire_all()
        lookup(db, identity)
        db.get(SkillProcedure, identity).proof = report
        db.commit()
        response = FileResponse(target, media_type='video/mp4', filename='infinite-zoom.mp4',
                                headers={'X-Metis-Proof': json.dumps(report), 'Cache-Control':'no-store'},
                                background=BackgroundTask(temp.cleanup))
        sent = True
        return response
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    except (OSError, SubprocessError, skill_zoom.Image.DecompressionBombError):
        raise HTTPException(422, '图片无效、尺寸过大或编码器未能完成任务。') from None
    finally:
        _render_slot.release()
        if not sent:
            temp.cleanup()
