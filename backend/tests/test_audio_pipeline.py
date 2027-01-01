import subprocess
from pathlib import Path

from datetime import timedelta

from sqlalchemy import select

from app.db import now

from app.config import settings
from app.media import clean_video, prepare_audio
from app.models import Analysis, Asset, Creator, Embedding, Job, Knowledge, Work
from app.pipeline import analyze, enqueue


def _tone(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', str(path)], check=True)


def test_prepare_audio_chunks_without_keyframes(db):
    creator = Creator(platform='douyin', platform_creator_id='audio-owner', profile_url='',
                      normalized_profile_url='manual:audio-owner', display_name='音频', source_mode='manual',
                      tracking_state='stopped', next_check_at=None)
    db.add(creator)
    db.flush()
    work = Work(creator_id=creator.id, platform='douyin', title='播客样例', body_text='shownotes',
                source_mode='manual', content_type='audio', processing_state='pending_analysis')
    db.add(work)
    db.flush()
    source = settings.data_dir / 'temporary_audio' / work.id / 'original.wav'
    _tone(source)
    work.temporary_video = source.relative_to(settings.data_dir).as_posix()
    db.commit()
    context = prepare_audio(db, work)
    assert context['images'] == []
    assert context['audio_files'] and all(Path(item).is_file() for item in context['audio_files'])
    assert work.duration_ms and work.duration_ms >= 1000
    assert db.scalar(select(Asset).where(Asset.work_id == work.id, Asset.asset_type == 'keyframe')) is None


def test_audio_analysis_transcribes_and_cleans_temp_file(db):
    creator = Creator(platform='xiaohongshu', platform_creator_id='audio-xhs', profile_url='',
                      normalized_profile_url='manual:audio-xhs', display_name='音频', source_mode='manual',
                      tracking_state='stopped', next_check_at=None)
    db.add(creator)
    db.flush()
    work = Work(creator_id=creator.id, platform='xiaohongshu', title='音频学习', body_text='先听再整理。',
                original_url='https://example.invalid/episode', source_mode='manual', content_type='audio',
                processing_state='pending_analysis', rights_statement='本人有权使用此素材')
    db.add(work)
    db.flush()
    source = settings.data_dir / 'temporary_audio' / work.id / 'original.wav'
    _tone(source)
    work.temporary_video = source.relative_to(settings.data_dir).as_posix()
    job = enqueue(db, 'analyze:' + work.id, 'analyze', creator.id, work.id)
    job.state = 'running'
    job.lease_token = 'audio-test'
    job.lease_expires_at = now() + timedelta(minutes=10)
    job._fence = 'audio-test'
    db.commit()
    analyze(db, job)
    db.refresh(work)
    assert work.processing_state == 'completed'
    assert work.current_analysis_id
    assert db.scalar(select(Knowledge).where(Knowledge.work_id == work.id))
    cleanup = db.scalar(select(Job).where(Job.work_id == work.id, Job.job_type == 'cleanup'))
    assert cleanup
    clean_video(db, work)
    db.refresh(work)
    assert work.temporary_video is None
    assert not source.exists()
