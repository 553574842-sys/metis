import os
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# BUNDLE is the read-only application directory (source checkout or packaged
# resources); ROOT is the writable per-user directory for data, runtime files
# and .env. Desktop builds set METIS_HOME/METIS_BUNDLE; source runs use one dir.
PROJECT = Path(__file__).resolve().parents[2]
BUNDLE = Path(os.environ.get('METIS_BUNDLE') or PROJECT)
ROOT = Path(os.environ.get('METIS_HOME') or PROJECT)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / '.env', ROOT / '.env.local'), extra='ignore')
    app_env: str = 'development'
    app_timezone: str = 'Asia/Hong_Kong'
    app_base_url: str = 'http://localhost:8000'
    allowed_origins: str = 'http://localhost:8000,http://127.0.0.1:8000,http://localhost:5173,http://127.0.0.1:5173'
    database_url: str = f'sqlite:///{(ROOT / "data" / "atlas.db").as_posix()}'
    data_dir: Path = ROOT / 'data'
    backup_dir: Path = ROOT / 'backups'
    admin_password: str = ''
    local_passwordless: bool = False
    account_server_url: str = ''
    account_required: bool = False
    account_timeout: int = 10
    cookie_secure: bool = False
    redis_url: str = 'redis://localhost:6379/0'
    task_mode: str = 'local'
    skill_models: dict = Field(default_factory=dict)
    ai_provider: str = 'mock'
    ai_api_key: str = ''
    ai_base_url: str = 'https://api.openai.com/v1'
    ai_text_model: str = ''
    ai_vision_model: str = ''
    ai_asr_model: str = ''
    ai_embedding_model: str = ''
    ai_embedding_base_url: str = ''
    ai_embedding_api_key: str = ''
    ai_embedding_provider: str = 'api'
    ai_embedding_dimension: int = Field(default=96, ge=1, le=2000)
    cloud_calls_enabled: bool = False
    adapter_douyin_mode: str = 'mock'
    adapter_xhs_mode: str = 'mock'
    adapter_apple_podcasts_mode: str = 'mock'
    adapter_xiaoyuzhou_mode: str = 'mock'
    adapter_youtube_mode: str = 'mock'
    adapter_reddit_mode: str = 'mock'
    adapter_twitter_mode: str = 'mock'
    adapter_wechat_mode: str = 'mock'
    youtube_cookie_file: str = ''
    twitter_cookie_file: str = ''
    twitter_request_interval: float = Field(default=2, ge=0, le=30)
    wechat_browser_channel: str = 'msedge'
    wechat_node_path: str = 'node'
    wechat_browser_timeout: int = Field(default=60, ge=5, le=120)
    adapter_bilibili_mode: str = 'mock'
    adapter_tiktok_mode: str = 'mock'
    adapter_instagram_mode: str = 'mock'
    browser_request_interval: float = Field(default=2, ge=0, le=30)
    instagram_instaloader: bool = False
    bilibili_browser_channel: str = 'msedge'
    bilibili_node_path: str = 'node'
    bilibili_session_file: Path = ROOT / 'runtime' / 'bilibili-session.json'
    bilibili_browser_timeout: int = Field(default=60, ge=5, le=120)
    tiktok_browser_channel: str = 'msedge'
    tiktok_node_path: str = 'node'
    tiktok_session_file: Path = ROOT / 'runtime' / 'tiktok-session.json'
    tiktok_browser_timeout: int = Field(default=60, ge=5, le=120)
    instagram_browser_channel: str = 'msedge'
    instagram_node_path: str = 'node'
    instagram_session_file: Path = ROOT / 'runtime' / 'instagram-session.json'
    instagram_browser_timeout: int = Field(default=60, ge=5, le=120)
    reddit_client_id: str = ''
    reddit_client_secret: str = ''
    reddit_browser_channel: str = 'msedge'
    reddit_node_path: str = 'node'
    reddit_session_file: Path = ROOT / 'runtime' / 'reddit-session.json'
    reddit_browser_timeout: int = Field(default=60, ge=5, le=120)
    platform_requests_enabled: bool = False
    creator_profile_sync_enabled: bool = False
    brain_sync_enabled: bool = False
    brain_base_url: str = 'http://127.0.0.1:8001'
    reflection_enabled: bool = False
    reflection_provider: str = 'configured'
    reflection_base_url: str = 'http://127.0.0.1:1234/v1'
    reflection_text_model: str = 'creator-atlas-reflection'
    hook_lab_enabled: bool = True
    favorites_auto_hook_lab: bool = True
    douyin_cli_enabled: bool = True
    douyin_cli_path: str = ''
    douyin_cli_timeout: int = Field(default=45, ge=5, le=120)
    douyin_browser_channel: str = 'msedge'
    douyin_node_path: str = 'node'
    douyin_session_file: Path = ROOT / 'runtime' / 'douyin-session.json'
    douyin_browser_timeout: int = Field(default=60, ge=5, le=120)
    xhs_browser_channel: str = 'msedge'
    xhs_node_path: str = 'node'
    xhs_session_file: Path = ROOT / 'runtime' / 'xhs-session.json'
    xhs_token_file: Path = ROOT / 'runtime' / 'xhs-note-tokens.json'
    xhs_browser_timeout: int = Field(default=60, ge=5, le=120)
    report_hour: int = Field(default=23, ge=0, le=23)
    report_minute: int = Field(default=55, ge=0, le=59)
    min_free_space_mb: int = 256
    max_upload_mb: int = 250
    frame_interval: int = 15
    max_frames: int = 24
    lease_seconds: int = 1800


settings = Settings()
