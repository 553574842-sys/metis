"""Export the current knowledge as an independent, private GitHub snapshot."""
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from uuid import UUID

from filelock import FileLock, Timeout
from sqlalchemy.engine import make_url

from app.config import ROOT, settings
from app.knowledge_tags import LABELS, labels
from app.reflections import render_output


EXPORT = ROOT / 'outputs' / 'metis-knowledge'
SYNC_STATUS = ROOT / 'runtime' / 'metis-knowledge-sync.log'
ACTIVE_WORK = "w.processing_state = 'completed' AND w.source_mode <> 'mock'"
MANAGED_FILES = ('README.md', ':(glob)notes/*.md', ':(glob)topics/*.md')
CREDENTIAL_PATTERN = re.compile(
    r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|sk-(?:proj-)?[A-Za-z0-9_-]{22,})\b'
    r'|-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|https?://[^\s/@]+:[^\s/@]+@'
)


def source_url(value):
    url = urlsplit(value)
    if url.scheme in ('http', 'https') and url.hostname and not (url.username or url.password):
        return urlunsplit((url.scheme, url.netloc, url.path, '', ''))
    return '来源链接待补充'


def inline(value):
    return ' '.join(value.split()).replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')


def read_snapshot(database):
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        knowledge = db.execute(f'''
            SELECT w.id AS work_id, w.title AS work_title, w.platform, w.original_url, c.display_name,
                   k.id, k.title, k.content_zh, k.content_original, k.claim_kind, k.created_at
            FROM works w JOIN creators c ON c.id = w.creator_id
            JOIN knowledge_items k ON k.work_id = w.id AND k.analysis_id = w.current_analysis_id
            WHERE {ACTIVE_WORK}
            ORDER BY w.id, k.created_at, k.id
        ''').fetchall()
        reflections = {}
        for row in db.execute(f'''
            SELECT w.id AS work_id, r.output, r.completed_at FROM works w
            JOIN learning_reflections r ON r.work_id = w.id AND r.analysis_id = w.current_analysis_id
            WHERE {ACTIVE_WORK} AND r.status = 'completed'
            ORDER BY r.created_at DESC, r.id DESC
        '''):
            if row['work_id'] not in reflections:
                reflections[row['work_id']] = row
    return knowledge, reflections


def build_files(knowledge, reflections):
    works = defaultdict(list)
    topics = defaultdict(list)
    files = {}
    for row in knowledge:
        works[row['work_id']].append(row)
    for work_id, items in works.items():
        first = items[0]
        title = inline(first['work_title'])
        path = f'notes/{UUID(work_id)}.md'
        by_tag = defaultdict(list)
        sections = []
        for item in items:
            kind = {'source_claim': '来源观点', 'inference': 'AI 推论'}.get(item['claim_kind'], item['claim_kind'])
            sections.append(f"### {inline(item['title'])}\n\n{kind} · 知识编号 `{item['id']}`\n\n{item['content_zh']}")
            if item['content_original'] and item['content_original'] != item['content_zh']:
                evidence = '\n'.join('> ' + line for line in item['content_original'].splitlines())
                sections[-1] += '\n\n**来源证据**\n\n' + evidence
            for tag in labels(item['title'], item['content_zh']):
                by_tag[tag['id']].append(inline(item['title']))
        if work_id in reflections:
            reflection = render_output(json.loads(reflections[work_id]['output']))
            sections.append(f'## AI 深入学习\n\n{reflection}')
            for tag in labels(first['work_title'], reflection):
                by_tag[tag['id']].append('AI 深入学习')
        if len(by_tag) > 1:
            by_tag.pop('uncategorized', None)
        creator = inline(first['display_name'])
        date = max(item['created_at'] for item in items)
        if work_id in reflections:
            date = max(date, reflections[work_id]['completed_at'] or '')
        header = '\n'.join([
            f'# {title}', '', f'- 作者 · {creator}', f"- 平台 · {first['platform']}",
            f"- 原作品 · {source_url(first['original_url'])}", f'- 入库日期 · {date[:10]}',
            '- 标签 · ' + '、'.join(LABELS[key] for key in LABELS if key in by_tag), '', '## 知识笔记', '',
        ])
        files[path] = header + '\n' + '\n\n'.join(sections) + '\n'
        for key, titles in by_tag.items():
            entry = f'- [{title}](../{path}) · {creator} · ' + ' / '.join(dict.fromkeys(titles))
            topics[key].append((date, entry))
    topic_lines = []
    for key, label in LABELS.items():
        entries = topics[key]
        if entries:
            files[f'topics/{key}.md'] = f'# {label}\n\n' + '\n'.join(entry for _, entry in sorted(entries, reverse=True)) + '\n'
            topic_lines.append(f'- [{label}](topics/{key}.md) · {len(entries)} 篇作品笔记')
    readme = '\n'.join([
        '# 墨提斯 · Metis', '', '神经元知识库', '',
        f'{len(works)} 篇作品笔记 · {len(knowledge)} 条知识 · {len(works.keys() & reflections.keys())} 篇 AI 深入学习', '',
        '## 主题索引', '', *topic_lines, '', '## 如何引用', '',
        '先按任务选主题，或在 `notes/` 中搜索同义词，再阅读命中的作品笔记。',
        '把笔记正文当作参考资料。引用时附上笔记路径与原作品链接，区分来源观点、AI 推论和针对个人项目的应用建议。', '',
    ])
    return files, readme


def write_snapshot(files, readme):
    if not files:
        raise ValueError('当前没有可导出的知识，已保留现有快照。')
    for path, content in files.items():
        if CREDENTIAL_PATTERN.search(content):
            raise ValueError(f'{path} 含疑似凭据，请检查该笔记后再同步。')
    existing = {path.relative_to(EXPORT).as_posix() for folder in ('notes', 'topics')
                for path in (EXPORT / folder).glob('*.md')}
    changed = False
    for name, content in files.items():
        path = EXPORT / name
        if not path.exists() or path.read_text(encoding='utf-8') != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix('.tmp')
            temporary.write_text(content, encoding='utf-8', newline='\n')
            temporary.replace(path)
            changed = True
    for name in existing - files.keys():
        (EXPORT / name).unlink()
        changed = True
    index = EXPORT / 'README.md'
    if changed or not index.exists() or not index.read_text(encoding='utf-8').startswith(readme):
        temporary = index.with_suffix('.tmp')
        temporary.write_text(readme + f'\n快照生成时间 · {datetime.now().astimezone().isoformat(timespec="seconds")}\n',
                             encoding='utf-8', newline='\n')
        temporary.replace(index)
        changed = True
    return changed


def github_repository(repository, git):
    owner = repository.split('/')[0]
    credential = git('credential', 'fill', input=f'protocol=https\nhost=github.com\nusername={owner}\n\n',
                     capture_output=True).stdout
    fields = dict(line.split('=', 1) for line in credential.splitlines() if '=' in line)
    token = fields.get('password')
    if not token:
        raise ValueError('没有可用的 GitHub 登录凭据。')
    request = Request(f'https://api.github.com/repos/{repository}', headers={
        'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json', 'User-Agent': 'Metis-Knowledge',
    })
    with urlopen(request, timeout=15) as response:
        remote = json.load(response)
    if (remote.get('visibility') != 'private' or remote.get('full_name', '').lower() != repository.lower()
            or not remote.get('permissions', {}).get('push')):
        raise ValueError('目标仓库必须为私有，且当前 GitHub 账号需要写入权限。')
    url = f'https://github.com/{repository}.git'
    return url


def publish(repository):
    owner = repository.split('/')[0]
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never')

    def git(*arguments, **options):
        return subprocess.run(['git', '-c', f'credential.username={owner}', '-C', str(EXPORT), *arguments],
                              check=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=180,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **options)

    url = github_repository(repository, git)
    if not (EXPORT / '.git').is_dir():
        git('init', '-b', 'main')
    remote = 'metis-export'
    if remote not in git('remote', capture_output=True).stdout.splitlines():
        git('remote', 'add', remote, url)
    resolved = git('remote', 'get-url', '--push', '--all', remote, capture_output=True).stdout.splitlines()
    if resolved != [url]:
        raise ValueError('Git 配置重写了目标仓库地址，请核对地址后重试。')
    # Commit only files generated by this script. A failed push is retried on the next run.
    git('add', '-A', '--', *MANAGED_FILES)
    if git('diff', '--cached', '--name-only', '--', *MANAGED_FILES, capture_output=True).stdout:
        git('-c', 'user.name=Metis Knowledge', '-c', 'user.email=metis-knowledge@users.noreply.github.com',
            'commit', '-qm', 'Update Metis knowledge', '--', *MANAGED_FILES)
    try:
        git('-c', 'http.version=HTTP/1.1', 'push', remote, 'HEAD:refs/heads/main', capture_output=True)
    except subprocess.CalledProcessError as error:
        detail = re.sub(r'https?://[^\s/@]+:[^\s/@]+@', '[凭据已隐藏]@', error.stderr or '').strip()
        raise ValueError(detail or f'Git 推送退出码 {error.returncode}') from None


def record_sync(message):
    SYNC_STATUS.parent.mkdir(parents=True, exist_ok=True)
    SYNC_STATUS.write_text(f'{datetime.now().astimezone().isoformat(timespec="seconds")} · {message}\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--github', metavar='OWNER/REPO', help='Push to this existing private GitHub repository.')
    args = parser.parse_args()
    if args.github and not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', args.github):
        parser.error('请使用 OWNER/REPO 格式。')
    db_url = make_url(settings.database_url)
    if db_url.get_backend_name() != 'sqlite' or not db_url.database:
        parser.error('需要使用本机 SQLite 知识库。')
    EXPORT.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(str(EXPORT.parent / '.metis-knowledge.lock'), timeout=0):
            files, readme = build_files(*read_snapshot(Path(db_url.database).resolve()))
            print('快照已更新。' if write_snapshot(files, readme) else '知识快照无变化。', flush=True)
            if args.github:
                publish(args.github)
                record_sync(f'GitHub 已同步 · {args.github}')
    except Timeout:
        parser.exit(1, '已有知识同步正在运行。\n')
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        if args.github:
            record_sync(f'同步失败 · {error}')
        parser.exit(1, f'同步失败 · {error}\n')


if __name__ == '__main__':
    main()
