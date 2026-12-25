import importlib.util
from pathlib import Path


def test_status_file_lock_does_not_kill_bridge_or_destroy_previous_status(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('bridge_status', Path(__file__).resolve().parents[2] / 'scripts/feishu-bridge.py')
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    monkeypatch.setattr(bridge.time, 'sleep', lambda _: None)
    target = tmp_path / 'status.json'
    target.write_text('{"previous":true}')
    original = Path.replace
    attempts = []

    def transient_lock(path, destination):
        attempts.append(1)
        if len(attempts) <= 2:
            raise PermissionError('sharing violation')
        return original(path, destination)

    monkeypatch.setattr(Path, 'replace', transient_lock)
    assert bridge.write_status({'connected': True}, target) is True
    assert '"connected": true' in target.read_text()
    monkeypatch.setattr(Path, 'replace', lambda *_: (_ for _ in ()).throw(PermissionError('locked')))
    assert bridge.write_status({'connected': False}, target) is False
    assert '"connected": true' in target.read_text()
