import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
target=ROOT/'runtime'/'e2e'
target.mkdir(parents=True,exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///'+(target/'e2e.db').as_posix(),DATA_DIR=(target/'data').as_posix(),
                  BACKUP_DIR=(target/'backups').as_posix(),ADMIN_PASSWORD='e2e-test-only-password',TASK_MODE='local',
                  AI_PROVIDER='mock',CLOUD_CALLS_ENABLED='false',ADAPTER_DOUYIN_MODE='mock',ADAPTER_XHS_MODE='mock',
                  ALLOWED_ORIGINS='http://127.0.0.1:8010', LOCAL_PASSWORDLESS='true')
sys.path.insert(0,str(ROOT/'backend'))
from manage import migrate
migrate()
import uvicorn
uvicorn.run('app.main:app',host='127.0.0.1',port=8010,access_log=False)
