"""Optional open-source CLI/library wrappers. Tools are never required at import time."""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class ExternalTool:
    """A pinned, optionally installed open-source dependency an adapter may wrap."""
    name: str
    version: str
    license: str
    kind: str = 'cli'  # cli | library
    optional: bool = True
    homepage: str = ''
    command: str = ''

    def as_dict(self):
        return {
            'name': self.name, 'version': self.version, 'license': self.license,
            'kind': self.kind, 'optional': self.optional, 'homepage': self.homepage,
            'command': self.command or self.name,
        }


def find_tool(tool: ExternalTool) -> str | None:
    command = tool.command or tool.name
    return shutil.which(command)


def installed_version(tool: ExternalTool) -> str | None:
    path = find_tool(tool)
    if not path or tool.kind != 'cli':
        return None
    try:
        result = subprocess.run([path, '--version'], capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (result.stdout or result.stderr or '').strip().splitlines()
    return text[0][:80] if text else None


def version_matches(tool: ExternalTool, observed: str | None) -> bool:
    if not observed:
        return False
    pin = tool.version.strip()
    if not pin:
        return True
    return pin in observed or bool(re.search(r'(?<!\d)' + re.escape(pin) + r'(?!\d)', observed))


def require_tool(tool: ExternalTool) -> str:
    from .adapters import ProcessingError
    path = find_tool(tool)
    if not path:
        raise ProcessingError(
            'OSS_TOOL_MISSING',
            f'未找到可选开源工具 {tool.name}（需要 {tool.version}，许可证 {tool.license}）。',
            False,
        )
    observed = installed_version(tool)
    if observed and not version_matches(tool, observed):
        raise ProcessingError(
            'OSS_TOOL_VERSION',
            f'{tool.name} 版本与固定版本 {tool.version} 不一致。',
            False,
        )
    return path


def run_cli(tool: ExternalTool, args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    path = require_tool(tool)
    if any(not isinstance(item, str) for item in args):
        from .adapters import ProcessingError
        raise ProcessingError('OSS_TOOL_INPUT_INVALID', '开源工具参数无效。', False)
    return subprocess.run([path, *args], capture_output=True, text=True, timeout=timeout, check=False)
