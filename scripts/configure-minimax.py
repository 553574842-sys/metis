"""Store a domestic MiniMax key locally; no API requests and no secret CLI arguments."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def update_env(path, values):
    with path.open(encoding='utf-8', newline='') if path.exists() else open(os.devnull) as source:
        original = source.read()
    pending = set(values)
    lines = []
    newline = '\r\n' if '\r\n' in original else '\n'
    for line in original.splitlines(keepends=True):
        match = re.match(r'^([A-Z][A-Z0-9_]*)\s*=', line)
        if match and match[1] in values:
            name = match[1]
            ending = '\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else ''
            lines.append(name + '=' + json.dumps(values[name], ensure_ascii=False) + ending)
            pending.discard(name)
        else:
            lines.append(line)
    content = ''.join(lines)
    if content and not content.endswith(('\n', '\r')):
        content += newline
    content += ''.join(name + '=' + json.dumps(values[name], ensure_ascii=False) + newline
                       for name in values if name in pending)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='', dir=path.parent,
                                         prefix='.env-minimax-', suffix='.tmp', delete=False) as target:
            temporary = Path(target.name)
            target.write(content)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='国内 MiniMax + 本机中文向量模型配置；不发送云端请求。')
    parser.add_argument('--enable-paid-calls', action='store_true', help='允许项目重启后使用付费云端 API')
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / 'backend'))
    from app.local_embeddings import DEFAULT_MODEL, load_model
    from app.config import settings
    from app.adapters import ProcessingError
    try:
        load_model(DEFAULT_MODEL, str(settings.data_dir / 'models'), 512)
    except ProcessingError as error:
        raise SystemExit(error.message) from None
    key = getpass.getpass('MiniMax 国内开放平台 API Key（输入不回显）: ').strip()
    if not key or any(ord(char) < 32 for char in key):
        raise SystemExit('密钥为空或含控制字符，未写入配置。')
    values = {'AI_PROVIDER': 'minimax' if args.enable_paid_calls else 'mock',
              'AI_API_KEY': key, 'AI_BASE_URL': 'https://api.minimax.cn/v1',
              'AI_TEXT_MODEL': 'MiniMax-M3', 'AI_VISION_MODEL': 'MiniMax-M3', 'AI_ASR_MODEL': 'asr-1.0',
              'AI_EMBEDDING_PROVIDER': 'local', 'AI_EMBEDDING_MODEL': DEFAULT_MODEL,
              'AI_EMBEDDING_DIMENSION': 512, 'CLOUD_CALLS_ENABLED': args.enable_paid_calls}
    update_env(ROOT / '.env.local', values)
    print('配置已保存到 .env.local；密钥未回显，本次没有发送任何云端请求。')
    print('重启后启用 MiniMax 并允许云端费用。' if args.enable_paid_calls else
          '付费调用保持关闭；需要启用时再次运行本命令并添加 --enable-paid-calls。')


if __name__ == '__main__':
    main()
