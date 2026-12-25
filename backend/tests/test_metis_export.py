import importlib.util
from pathlib import Path
import subprocess
from uuid import uuid4

import pytest


def test_metis_snapshot_and_private_publish(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / 'scripts' / 'sync-metis-knowledge.py'
    spec = importlib.util.spec_from_file_location('metis_export', script)
    export = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(export)

    directory = tmp_path / 'snapshot'
    directory.mkdir()
    monkeypatch.setattr(export, 'EXPORT', directory)
    work_id = str(uuid4())
    item = {'work_id': work_id, 'work_title': '科技公司 LOGO', 'platform': 'douyin',
            'original_url': 'https://www.douyin.com/video/1?tracking=private', 'display_name': '测试作者',
            'id': str(uuid4()), 'title': '品牌图形', 'content_zh': '从业务特征提炼识别符号。',
            'content_original': '来源证据原句', 'claim_kind': 'inference', 'created_at': '2026-11-14'}
    files, readme = export.build_files([item], {})
    assert export.write_snapshot(files, readme)
    assert not export.write_snapshot(files, readme)
    note = (directory / 'notes' / f'{work_id}.md').read_text(encoding='utf-8')
    assert 'AI 推论' in note and '> 来源证据原句' in note and '?tracking=' not in note
    assert 'topics/brand.md' in readme and work_id in files['topics/brand.md']

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            return b'{"visibility":"public","full_name":"example/metis","permissions":{"push":true}}'

    monkeypatch.setattr(export, 'urlopen', lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match='私有'):
        export.github_repository('example/metis', lambda *args, **kwargs: subprocess.CompletedProcess([], 0, 'password=test-only'))
