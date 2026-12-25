"""Outbound-only bridge; start alongside the desktop app, with no public port."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

from filelock import FileLock, Timeout
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
CONFIG = ROOT / 'runtime' / 'feishu-bridge.json'
STATUS = ROOT / 'runtime' / 'feishu-bridge-status.json'


def write_status(status, path=STATUS):
    temporary = path.with_name(path.stem + '.' + str(os.getpid()) + '.tmp')
    for attempt in range(4):
        try:
            temporary.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(path)
            return True
        except OSError:
            # Windows readers can briefly prevent replacement. A status write must not kill the queue consumer.
            if attempt < 3:
                time.sleep(.05 * (attempt + 1))
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    if not CONFIG.exists():
        return
    config = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    if config.get('enabled') is not True:
        return
    try:
        with FileLock(str(ROOT / 'runtime' / 'feishu-bridge.lock'), timeout=0):
            from app.db import Session, now
            from app.feishu_bridge import exchange, process_items, BridgeError
            updates = []
            while True:
                ready = False
                try:
                    with httpx.Client(trust_env=False, timeout=5) as client:
                        ready = client.get('http://127.0.0.1:8000/health/live').json().get('status') == 'alive'
                except (httpx.HTTPError, ValueError):
                    pass
                status = {'pid': os.getpid(), 'seen_at': now().isoformat(), 'service_ready': ready}
                try:
                    items = exchange(config, updates, ready)
                    with Session() as db:
                        updates = process_items(db, config['worker_id'], items, ready)
                    status.update({'connection': 'connected', 'tracked_items': len(items), 'error': None})
                    if args.once and updates:
                        exchange(config, updates, ready)
                except BridgeError as exc:
                    status.update({'connection': 'unavailable', 'error': str(exc)})
                except Exception as exc:
                    # Never log SSH output, credential-bearing settings, or external responses.
                    status.update({'connection': 'unavailable', 'error': type(exc).__name__})
                if not write_status(status):
                    print('BRIDGE_STATUS_WRITE_FAILED', file=sys.stderr, flush=True)
                if args.once:
                    print(json.dumps(status, ensure_ascii=False))
                    return
                time.sleep(15)
    except Timeout:
        return  # A desktop launch cannot create a second consumer.


if __name__ == '__main__':
    main()
