"""Single public WeChat article ingestion through the local browser. No account history listing."""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from .adapters import ProcessingError, content_whitelist
from .config import BUNDLE, ROOT, settings

ARTICLE = re.compile(r'https://mp\.weixin\.qq\.com/s(?:/[\w-]+|\?[^\s<>"\]]+)')
SHORT_ID = re.compile(r'[\w-]{6,64}')
CACHE = ROOT / 'runtime' / 'wechat-articles'


class _ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.images = []
        self.fields = {'activity-name': [], 'js_name': [], 'js_author_name': [], 'publish_time': []}
        self._field = None
        self._field_depth = 0
        self._content = False
        self._stack = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        ident = attrs.get('id') or ''
        if tag in {'script', 'style'}:
            self._skip += 1
        if ident in self.fields and self._field is None:
            self._field = ident
            self._field_depth = 1
        elif self._field:
            self._field_depth += 1
        if ident == 'js_content' and not self._content:
            self._content = True
            self._stack = [tag]
            return
        if not self._content:
            return
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
            self._stack.append(tag)
        if tag == 'img':
            src = attrs.get('data-src') or attrs.get('src') or ''
            if src.startswith('//'):
                src = 'https:' + src
            elif src.startswith('http://'):
                src = 'https://' + src[len('http://'):]
            if src.startswith('https://'):
                self.images.append(src)
        if tag in {'p', 'br', 'section', 'h1', 'h2', 'h3', 'li'}:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in {'script', 'style'} and self._skip:
            self._skip -= 1
        if self._field:
            self._field_depth -= 1
            if self._field_depth <= 0:
                self._field = None
        if self._content and self._stack:
            if tag == self._stack[-1]:
                self._stack.pop()
            if not self._stack:
                self._content = False

    def handle_data(self, data):
        text = data.strip()
        if not text or self._skip:
            return
        if self._field:
            self.fields[self._field].append(text)
        if self._content:
            self.parts.append(text)


def _var(html: str, name: str) -> str:
    match = re.search(
        r'(?:var\s+)?' + re.escape(name) + r'\s*=\s*(?:htmlDecode\()?\s*["\']([^"\']*)["\']',
        html)
    return html_lib.unescape(match.group(1)).strip() if match else ''


def _joined(parts) -> str:
    lines = []
    for part in parts:
        if part == '\n':
            if lines and lines[-1] != '':
                lines.append('')
            continue
        lines.append(part)
    return re.sub(r'\n{2,}', '\n', '\n'.join(lines)).strip()


def parse_article_html(html: str, original_url: str) -> dict:
    if re.search(r'wappoc_appmsgcaptcha|secitptpage|环境异常|去验证', html):
        raise ProcessingError('PLATFORM_VERIFICATION_REQUIRED', '微信文章页要求验证。已停止，不会处理验证码。', False, severe=True)
    if re.search(r'已被发布者删除|因违规无法查看|该内容已被发布者删除', html):
        raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '文章已删除或不可查看。', False)
    parser = _ArticleParser()
    parser.feed(html)
    title = _var(html, 'msg_title') or _joined(parser.fields['activity-name'])
    body = _joined(parser.parts)
    if not title or not body:
        raise ProcessingError('PLATFORM_SCHEMA_CHANGED', '文章页没有解析到标题或正文。', False)
    stamp = _var(html, 'ct')
    published = datetime.fromtimestamp(int(stamp), timezone.utc) if stamp.isdigit() else None
    account = _var(html, 'nickname') or _joined(parser.fields['js_name'])
    author = _var(html, 'author') or _joined(parser.fields['js_author_name']) or account
    images = list(dict.fromkeys(parser.images))[:32]
    return {
        'platform_work_id': _article_id(original_url),
        'title': title[:500],
        'body_text': body,
        'original_url': original_url,
        'published_at': published,
        'author_name': account,
        'author': author,
        'images': images,
        'content_type': 'image' if images else 'text',
    }


def _article_id(url: str) -> str:
    parts = urlsplit(url)
    short = re.fullmatch(r'/s/([\w-]{6,64})/?', parts.path)
    if short:
        return short.group(1)
    query = parse_qs(parts.query)
    biz = (query.get('__biz') or [''])[0]
    mid = (query.get('mid') or [''])[0]
    idx = (query.get('idx') or ['1'])[0]
    if biz and mid:
        raw = f'{biz}_{mid}_{idx}'
        return raw if re.fullmatch(r'[\w=-]{6,180}', raw) else hashlib.sha256(raw.encode()).hexdigest()
    return hashlib.sha256(url.encode()).hexdigest()[:32]


def _cache_path(work_id: str):
    if not re.fullmatch(r'[\w=-]{6,180}', work_id):
        raise ProcessingError('COLLECTOR_INPUT_INVALID', '微信文章标识无效。', False)
    return CACHE / (work_id + '.json')


def _save_cache(parsed: dict):
    CACHE.mkdir(parents=True, exist_ok=True)
    payload = dict(parsed)
    published = payload.get('published_at')
    payload['published_at'] = published.isoformat() if isinstance(published, datetime) else None
    path = _cache_path(parsed['platform_work_id'])
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')


def _load_cache(work_id: str) -> dict | None:
    path = _cache_path(work_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    stamp = data.get('published_at')
    if isinstance(stamp, str) and stamp:
        data['published_at'] = datetime.fromisoformat(stamp)
    return data


class WechatAdapter:
    platform = 'wechat_mp'

    def __init__(self, runner=None):
        self._runner = runner

    def _enabled(self):
        if not settings.platform_requests_enabled or settings.adapter_wechat_mode == 'mock':
            raise ProcessingError('ACCESS_NOT_CONFIGURED', '微信公众号采集尚未启用。', False, severe=True)

    def _fetch(self, url):
        node = shutil.which(settings.wechat_node_path)
        if not node and not self._runner:
            raise ProcessingError('BROWSER_RUNTIME_MISSING', '未找到 Node.js，无法打开微信文章页。', False, severe=True)
        request = {'action': 'detail', 'url': url, 'channel': settings.wechat_browser_channel,
                   'timeout': settings.wechat_browser_timeout}
        if self._runner:
            payload = self._runner(request)
        else:
            result = subprocess.run([node, str(BUNDLE / 'scripts' / 'wechat-browser.cjs')], input=json.dumps(request),
                                    text=True, capture_output=True, timeout=settings.wechat_browser_timeout + 20)
            try:
                payload = json.loads(result.stdout)
            except ValueError:
                raise ProcessingError('BROWSER_RUNTIME_MISSING', '微信文章采集器未返回有效结果。', False, severe=True) from None
        if not payload.get('ok'):
            code = str((payload.get('error') or {}).get('code') or 'PLATFORM_BROWSER_FAILED')
            message = '微信文章页要求验证，已停止。' if code == 'PLATFORM_VERIFICATION_REQUIRED' else '微信文章采集失败。'
            raise ProcessingError(code, message, False, severe=True)
        return payload['result']

    def _article(self, url: str) -> dict:
        parsed = parse_article_html(self._fetch(url)['html'], url)
        _save_cache(parsed)
        return parsed

    def validate_creator(self, url):
        raise ProcessingError('PLATFORM_NOT_IMPLEMENTED', '微信公众号不支持按账号列出历史文章。请粘贴单篇公开文章链接。', False)

    def list_creator_works(self, creator_ref, cursor=None):
        raise ProcessingError('PLATFORM_NOT_IMPLEMENTED', '微信公众号不支持按账号列出历史文章。请粘贴单篇公开文章链接。', False)

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = ARTICLE.search(supplied_url or '')
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供 mp.weixin.qq.com 的公开文章链接。', False)
        original = match.group(0).rstrip('。，,;；')
        parsed = self._article(original)
        return {'original_url': original, 'canonical_url': original, 'platform_work_id': parsed['platform_work_id'],
                'link_validation': 'identity_resolved'}

    def fetch_work_detail(self, work_ref):
        self._enabled()
        raw = _load_cache(work_ref)
        if raw is None and SHORT_ID.fullmatch(work_ref):
            raw = self._article('https://mp.weixin.qq.com/s/' + work_ref)
        if not raw:
            raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '请重新粘贴文章链接后再采集。', False)
        return content_whitelist({
            'platform': 'wechat_mp', 'platform_work_id': work_ref, 'original_url': raw['original_url'],
            'title': raw['title'], 'body_text': raw['body_text'], 'hashtags': [],
            'content_type': raw['content_type'], 'published_at': raw.get('published_at'),
            'author': {'id': '', 'name': str(raw.get('author_name') or raw.get('author') or '')[:100]},
        })

    def obtain_authorized_media(self, work_ref):
        raw = _load_cache(work_ref) or {}
        return [{'asset_type': 'image', 'order': order, 'urls': [url]} for order, url in enumerate(raw.get('images') or [])]

    def classify_error(self, exc):
        return exc.code if isinstance(exc, ProcessingError) else 'PLATFORM_BROWSER_FAILED'
