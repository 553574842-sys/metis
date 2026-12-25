"""Read-only probe of a real Douyin video-share callback; never queues learning.

Official API: https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/iframe-player/get-iframe-by-item
This diagnostic does not authenticate webhook signatures. Do not expose it as a receiver.
"""
import argparse
import base64
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request


ENDPOINT = 'https://open.douyin.com/api/douyin/v1/video/get_iframe_by_item'
LIMIT = 1_048_576


class ProbeError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def callback_identity(payload):
    if not isinstance(payload, dict) or payload.get('event') != 'im_receive_msg':
        raise ProbeError('需要真实 im_receive_msg 回调 JSON。')
    content = payload.get('content')
    if not isinstance(content, dict) or content.get('message_type') != 'video':
        raise ProbeError('该消息不是抖音视频分享消息。')
    client_key, item_id = payload.get('client_key'), content.get('item_id')
    if not isinstance(client_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{4,128}', client_key):
        raise ProbeError('回调缺少有效 client_key。')
    if not isinstance(item_id, str) or not re.fullmatch(r'@[A-Za-z0-9+/=_-]{10,2048}', item_id):
        raise ProbeError('回调缺少有效的加密 item_id；请勿填写示例值。')
    return client_key, item_id


class PlayerParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        if tag != 'iframe':
            return
        try:
            url = urlsplit(dict(attrs).get('src', ''))
            if (url.scheme != 'https' or url.hostname != 'open.douyin.com'
                    or url.port not in (None, 443) or url.username or url.password
                    or url.path != '/player/video' or url.fragment):
                return
            values = parse_qs(url.query).get('vid', [])
            if len(values) == 1 and re.fullmatch(r'\d{10,25}', values[0]):
                self.ids.add(values[0])
        except ValueError:
            return


def resolve_response(response):
    if not isinstance(response, dict) or type(response.get('err_no')) is not int:
        raise ProbeError('官方接口响应结构无法识别。')
    if response['err_no'] != 0:
        # Do not echo server text, which may contain supplied message data.
        raise ProbeError('官方接口未成功，错误码：' + str(response['err_no']))
    data = response.get('data')
    if not isinstance(data, dict) or not isinstance(data.get('iframe_code'), str):
        raise ProbeError('接口成功，但未返回播放器代码。')
    parser = PlayerParser()
    parser.feed(data['iframe_code'])
    if len(parser.ids) != 1:
        raise ProbeError('未获得唯一数字视频 ID，不能据此提交采集。')
    identity = next(iter(parser.ids))
    return {'stage': 'identity_resolved', 'video_id': identity,
            'source_url': 'https://www.douyin.com/video/' + identity,
            'media_retrieval_tested': False, 'learning_queued': False}


def probe(payload):
    client_key, item_id = callback_identity(payload)
    encoded = base64.urlsafe_b64encode(item_id.encode('utf-8')).decode('ascii')
    request = Request(ENDPOINT + '?' + urlencode({'item_id': encoded, 'client_key': client_key}),
                      headers={'Accept': 'application/json'})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=20) as response:
            raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ProbeError('官方响应超过大小上限。')
        return resolve_response(json.loads(raw))
    except HTTPError as exc:
        raise ProbeError('官方接口 HTTP 状态：' + str(exc.code)) from None
    except (URLError, OSError, ValueError):
        raise ProbeError('官方接口连接失败或未返回有效 JSON。') from None


def self_check():
    # Synthetic parsing checks only; no network, credentials, queue or AI calls.
    identity = '7000000000000000004'
    valid = {'err_no': 0, 'data': {'iframe_code':
             '<iframe src="https://open.douyin.com/player/video?vid=' + identity + '&amp;autoplay=0"></iframe>'}}
    assert resolve_response(valid)['video_id'] == identity
    for invalid in [
        {'err_no': 28003004},
        {'err_no': 0, 'data': {'iframe_code': '<iframe src="https://example.com/player/video?vid=' + identity + '"></iframe>'}},
        {'err_no': 0, 'data': {'iframe_code': '<iframe src="https://open.douyin.com/player/video?vid=@encrypted"></iframe>'}},
    ]:
        try:
            resolve_response(invalid)
        except ProbeError:
            continue
        raise AssertionError('invalid response accepted')
    for invalid in [{}, {'event': 'im_receive_msg', 'content': {'message_type': 'text'}}]:
        try:
            callback_identity(invalid)
        except ProbeError:
            continue
        raise AssertionError('invalid callback accepted')
    return {'self_check': 'passed', 'live_test_performed': False}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group(required=True)
    mode.add_argument('--webhook', type=Path, help='本机保存的真实回调 JSON 文件路径；不要放入密钥。')
    mode.add_argument('--self-check', action='store_true', help='仅测试解析逻辑，不联网。')
    options = args.parse_args()
    try:
        if options.self_check:
            result = self_check()
        else:
            with options.webhook.open('rb') as handle:
                raw = handle.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise ProbeError('回调文件超过大小上限。')
            result = probe(json.loads(raw.decode('utf-8-sig')))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ProbeError, OSError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ProbeError) else '无法读取有效的回调 JSON 文件。'
        print(json.dumps({'stage': 'not_resolved', 'error': message,
                          'learning_queued': False}, ensure_ascii=False, indent=2))
        return 1


if __name__ == '__main__':
    sys.exit(main())
