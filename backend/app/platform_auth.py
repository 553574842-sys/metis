"""Start platform login helpers and report their local session status."""
from datetime import datetime, timezone
import shutil
import subprocess
from pathlib import Path

from .adapters import ProcessingError
from .config import ROOT, settings

_running: dict[str, subprocess.Popen] = {}


def _spec(platform: str):
    from .platform_registry import require_platform
    spec = require_platform(platform, implemented=True)
    if spec.auth_kind != 'browser_session' or not spec.login_script:
        raise ProcessingError('PLATFORM_CONFIG_INVALID', '该平台不使用浏览器登录。', False)
    return spec


def _node(platform: str) -> str:
    spec = _spec(platform)
    return getattr(settings, spec.node_attr)


def _script(platform: str) -> Path:
    return ROOT / 'scripts' / _spec(platform).login_script


def _session_file(platform: str) -> Path:
    return getattr(settings, _spec(platform).session_attr)


def _alive(platform: str) -> bool:
    proc = _running.get(platform)
    if proc is None:
        return False
    if proc.poll() is not None:
        _running.pop(platform, None)
        return False
    return True


def _resolve_node(node_path: str) -> str | None:
    candidate = Path(node_path)
    if candidate.is_absolute() and candidate.is_file():
        return str(candidate)
    return shutil.which(node_path)


def status(platform: str) -> dict:
    path = _session_file(platform)
    exists = path.is_file()
    saved_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat() if exists else None
    node = _resolve_node(_node(platform))
    return {
        'platform': platform,
        'session_exists': exists,
        'session_saved_at': saved_at,
        'login_running': _alive(platform),
        'node_available': bool(node),
        'script_available': _script(platform).is_file(),
    }


def start_login(platform: str, channel: str | None = None) -> dict:
    spec = _spec(platform)
    if _alive(platform):
        return {'started': False, 'message': '登录窗口已经打开，请在弹出的浏览器中完成登录。', **status(platform)}
    node = _resolve_node(_node(platform))
    if not node:
        raise ProcessingError('PLATFORM_NODE_MISSING', '未找到 Node.js。请安装 Node.js 或把路径填写到高级设置。', False)
    script = _script(platform)
    if not script.is_file():
        raise ProcessingError('PLATFORM_SCRIPT_MISSING', '缺少平台登录脚本。', False)
    value = channel or getattr(settings, spec.channel_attr)
    if value not in {'msedge', 'chrome', 'chromium'}:
        value = 'msedge'
    # Clicking "login" is an explicit intent to use the real browser adapter.
    setattr(settings, spec.mode_attr, 'browser')
    settings.platform_requests_enabled = True
    from .settings_store import _save
    _save()
    creation = 0
    if hasattr(subprocess, 'DETACHED_PROCESS'):
        creation = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    proc = subprocess.Popen([node, str(script), value], cwd=str(ROOT), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=creation if hasattr(subprocess, 'DETACHED_PROCESS') else 0)
    _running[platform] = proc
    return {'started': True, 'message': '已打开登录窗口，请在弹出的浏览器中扫码或输入账号登录。', **status(platform)}
