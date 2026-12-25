import importlib.util
import sys
from pathlib import Path
import pytest
from dotenv import dotenv_values
from app import local_embeddings


@pytest.fixture
def setup_script():
    path = Path(__file__).resolve().parents[2] / 'scripts' / 'configure-minimax.py'
    spec = importlib.util.spec_from_file_location('minimax_setup_script', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_key_writer_preserves_unrelated_config_and_escapes_value(setup_script, tmp_path):
    target = tmp_path / '.env.local'
    original = b'# unchanged\r\nDATABASE_URL=sqlite:///keep.db\r\nADMIN_PASSWORD=keep-this-test-value\r\nAI_PROVIDER=mock\r\n'
    target.write_bytes(original)
    setup_script.update_env(target, {'AI_API_KEY': 'test-"key\\value', 'AI_PROVIDER': 'minimax'})
    assert target.read_bytes().startswith(original.split(b'AI_PROVIDER')[0])
    values = dotenv_values(target)
    assert values['AI_API_KEY'] == 'test-"key\\value'
    assert values['AI_PROVIDER'] == 'minimax'
    assert not list(tmp_path.glob('.env-minimax-*.tmp'))


@pytest.mark.parametrize('enabled', [False, True])
def test_setup_never_prints_key_or_calls_api(setup_script, tmp_path, monkeypatch, capsys, enabled):
    import httpx
    monkeypatch.setattr(setup_script, 'ROOT', tmp_path)
    monkeypatch.setattr(local_embeddings, 'load_model', lambda *args: object())
    monkeypatch.setattr(setup_script.getpass, 'getpass', lambda prompt: 'test-private-api-key')
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: pytest.fail('Configuration must not call an API'))
    monkeypatch.setattr(sys, 'argv', ['configure-minimax.py'] + (['--enable-paid-calls'] if enabled else []))
    setup_script.main()
    values = dotenv_values(tmp_path / '.env.local')
    assert values['AI_EMBEDDING_PROVIDER'] == 'local' and values['AI_EMBEDDING_DIMENSION'] == '512'
    assert values['AI_PROVIDER'] == ('minimax' if enabled else 'mock')
    assert values['CLOUD_CALLS_ENABLED'] == ('true' if enabled else 'false')
    assert 'test-private-api-key' not in capsys.readouterr().out
