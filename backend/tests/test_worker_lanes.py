from app import jobs, pipeline
from app.adapters import ProcessingError
from app.db import now, utc
from app.models import Work, Creator


def test_brain_lane_is_available_with_a_full_cloud_retry_backlog(db):
    cloud = [pipeline.enqueue(db, f'cloud-backlog:{i}', 'analyze') for i in range(60)]
    brain = pipeline.enqueue(db, 'brain-backlog', 'brain_sync')
    db.commit()
    assert brain.id in jobs.due_jobs(db, types=['brain_sync'], limit=1)
    primary = jobs.due_jobs(db, limit=10, exclude_types=['brain_sync'])
    assert brain.id not in primary
    assert len(primary) == 10
    assert set(primary).issubset({job.id for job in cloud})


def test_quota_backoff_preserves_unattempted_work_and_capture_progress(db):
    creator = Creator(platform='douyin', normalized_profile_url='quota-lane', profile_url='https://example.invalid/quota', display_name='test')
    db.add(creator)
    db.flush()
    work = Work(creator_id=creator.id, platform='douyin', platform_work_id='quota-work', source_mode='real',
                original_url='https://example.invalid/quota/video', canonical_url='https://example.invalid/quota/video', title='test')
    db.add(work)
    db.flush()
    current = pipeline.enqueue(db, 'quota-current', 'analyze', creator.id, work.id)
    other = pipeline.enqueue(db, 'quota-waiting', 'analyze', creator.id, work.id)
    capture = pipeline.enqueue(db, 'quota-capture', 'capture', creator.id, work.id)
    current.state = 'running'
    db.commit()
    before = now()
    jobs.failure(db, current, ProcessingError('AI_QUOTA_EXCEEDED', 'Plan exhausted', True, 1800))
    db.refresh(other)
    assert other.state == 'waiting' and other.attempt_count == 0
    assert (utc(other.next_retry_at) - before).total_seconds() >= 1800
    assert other.last_error_code == 'AI_QUOTA_EXCEEDED'
    assert not jobs.process_job(other.id)
    assert capture.id in jobs.due_jobs(db)
