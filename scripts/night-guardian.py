"""Keep the bounded local batch awake; restore normal idle behavior on exit."""
import argparse
import ctypes
import json
import msvcrt
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import UUID

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from app.db import Session, now
from app.models import Job
from app.night_batch import summary, deadline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch-id', required=True, type=UUID)
    args = parser.parse_args()
    identity = str(args.batch_id)
    status_path = ROOT/'runtime'/f'night-batch-{identity}.json'
    with (ROOT/'runtime'/f'night-batch-{identity}.lock').open('a+b') as lock:
        lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        state = ctypes.windll.kernel32.SetThreadExecutionState
        state.argtypes, state.restype = [ctypes.c_uint], ctypes.c_uint
        awake = bool(state(0x80000001))  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED; let the display idle.
        restarts = 0
        try:
            while True:
                with Session() as db:
                    batch = db.get(Job, identity)
                    if not batch or batch.job_type != 'night_batch':
                        return
                    report = summary(db, batch)
                    expired = deadline(batch) <= now()
                report.update({'guardian_pid': os.getpid(), 'seen_at': now().isoformat(),
                               'sleep_prevention_active': awake, 'api_restarts': restarts})
                finished = report['phase'] in {'stopped', 'paused', 'time_limit'} or expired or (
                    report['phase'] == 'finished' and not report['brain_pending'])
                if finished:
                    report['sleep_prevention_active'] = False
                temporary = status_path.with_suffix('.tmp')
                temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
                temporary.replace(status_path)
                if finished:
                    return
                try:
                    with httpx.Client(trust_env=False, timeout=5) as client:
                        response = client.get('http://127.0.0.1:8000/health/live')
                        response.raise_for_status()
                except httpx.HTTPError:
                    # Never stop an existing process. Restart only our own app,
                    # at most three times, when its fixed loopback port is free.
                    with socket.socket() as probe:
                        probe.settimeout(2)
                        free = probe.connect_ex(('127.0.0.1', 8000)) != 0
                    if free and restarts < 3:
                        with (ROOT/'runtime'/'night-api-restart.log').open('ab') as log:
                            process = subprocess.Popen([str(ROOT/'.venv/Scripts/python.exe'), '-m', 'uvicorn', 'app.main:app',
                                '--app-dir', str(ROOT/'backend'), '--host', '127.0.0.1', '--port', '8000', '--no-access-log'],
                                cwd=ROOT, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
                        (ROOT/'runtime/server.pid').write_text(str(process.pid), encoding='utf-8')
                        restarts += 1
                time.sleep(30)
        finally:
            state(0x80000000)


if __name__ == '__main__':
    main()
