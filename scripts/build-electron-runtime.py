"""Stage the files Electron ships next to the PyInstaller backend binary.

Works on Windows and macOS. Run after ``npm run build`` in frontend and before
``pyinstaller desktop/electron/metis-backend.spec`` / ``electron-builder``.
"""
import argparse
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'desktop' / 'electron' / 'runtime' / 'app-bundle'


def copy(source: Path, destination: Path, ignore=None):
    if not source.exists():
        raise SystemExit(f'缺少打包文件：{source}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True, ignore=ignore)
    else:
        shutil.copy2(source, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', type=Path, default=None, help='包含 bin/ffmpeg 的目录（可选）')
    parser.add_argument('--account-server-url', default=os.environ.get('METIS_ACCOUNT_SERVER_URL', ''))
    args = parser.parse_args()

    if not (ROOT / 'frontend' / 'dist' / 'index.html').is_file():
        raise SystemExit('请先在 frontend 目录执行 npm run build。')
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    ignore = shutil.ignore_patterns('__pycache__', '*.pyc')

    copy(ROOT / 'frontend' / 'dist', TARGET / 'frontend' / 'dist')
    copy(ROOT / 'frontend' / 'package.json', TARGET / 'frontend' / 'package.json')
    for module in ('playwright', 'playwright-core'):
        source = ROOT / 'frontend' / 'node_modules' / module
        if source.is_dir():
            copy(source, TARGET / 'frontend' / 'node_modules' / module)
    for script in ('xhs-login.cjs', 'douyin-login.cjs', 'xhs-browser.cjs', 'douyin-browser.cjs', 'douyin-collections.cjs', 'reddit-login.cjs', 'reddit-browser.cjs', 'wechat-browser.cjs', 'session-login.cjs', 'session-browser.cjs', 'bilibili-login.cjs', 'tiktok-login.cjs', 'instagram-login.cjs'):
        copy(ROOT / 'scripts' / script, TARGET / 'scripts' / script)
    copy(ROOT / 'fixtures' / 'mock_creators.json', TARGET / 'fixtures' / 'mock_creators.json')
    copy(ROOT / '.env.example', TARGET / '.env.example')
    if (ROOT / '.env.minimax.example').is_file():
        copy(ROOT / '.env.minimax.example', TARGET / '.env.minimax.example')
    copy(ROOT / 'backend' / 'alembic', TARGET / 'backend' / 'alembic', ignore=ignore)
    copy(ROOT / 'backend' / 'alembic.ini', TARGET / 'backend' / 'alembic.ini')

    ffmpeg_root = args.ffmpeg or (Path(os.environ['FFMPEG_DIR']) if os.environ.get('FFMPEG_DIR') else ROOT / 'ffmpeg')
    bin_dir = ffmpeg_root / 'bin' if (ffmpeg_root / 'bin').is_dir() else ffmpeg_root
    for name in ('ffmpeg.exe', 'ffprobe.exe', 'ffmpeg', 'ffprobe'):
        candidate = bin_dir / name
        if candidate.is_file():
            copy(candidate, TARGET / 'ffmpeg' / 'bin' / name)
            if name.startswith('ffmpeg'):
                try:
                    os.chmod(TARGET / 'ffmpeg' / 'bin' / name, 0o755)
                except OSError:
                    pass
    if not (TARGET / 'ffmpeg' / 'bin').exists():
        print('提示：未找到 FFmpeg，打包后的程序将使用系统 PATH 中的 ffmpeg（可选 --ffmpeg 指定目录）。')

    if args.account_server_url.strip():
        (TARGET / 'account.json').write_text(json.dumps({'url': args.account_server_url.strip(), 'required': True}, ensure_ascii=False), encoding='utf-8')
        print(f'已写入账号服务地址：{args.account_server_url.strip()}')
    print(f'已准备 Electron 运行目录：{TARGET}')


if __name__ == '__main__':
    main()
