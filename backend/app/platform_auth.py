"""Start platform login helpers and report their local session status."""
from datetime import datetime, timezone
import shutil
import subprocess
from pathlib import Path

from .adapters import ProcessingError
from .config import ROOT, settings

SCRIPTS = {'douyin': 'douyin-login.cjs', 'xiaohongshu': 'xhs-login.cjs'}
_running: dict[str, subprocess.Popen] = {}


def _node(platform: str) -> str:
    return settings.douyin_node_path if platform == 'douyin' else settings.xhs_node_path


def _script(platform: str) -> Path:
    return ROOT / 'scripts' / SCRIPTS[platform]


def _session_file(platform: str) -> Path:
    return settings.douyin_session_file if platform == 'douyin' else settings.xhs_session_file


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
    if platform not in SCRIPTS:
        raise ProcessingError('PLATFORM_CONFIG_INVALID', '不支持的平台。', False)
    if _alive(platform):
        return {'started': False, 'message': '登录窗口已经打开，请在弹出的浏览器中完成登录。', **status(platform)}
    node = _resolve_node(_node(platform))
    if not node:
        raise ProcessingError('PLATFORM_NODE_MISSING', '未找到 Node.js。请安装 Node.js 或把路径填写到高级设置。', False)
    script = _script(platform)
    if not script.is_file():
        raise ProcessingError('PLATFORM_SCRIPT_MISSING', '缺少平台登录脚本。', False)
    prefix = 'douyin' if platform == 'douyin' else 'xhs'
    value = channel or getattr(settings, f'{prefix}_browser_channel')
    if value not in {'msedge', 'chrome', 'chromium'}:
        value = 'msedge'
    # Clicking "login" is an explicit intent to use the real browser adapter.
    setattr(settings, f'adapter_{prefix}_mode', 'browser')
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
