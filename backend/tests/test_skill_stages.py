import json
from types import SimpleNamespace
import pytest
from app import settings_store as store, skill_evaluation as ev
from app.skill_models import stage, StageClient, merge_roles
from app.adapters import ProcessingError
from app.config import settings


def test_role_config_round_trip(monkeypatch,tmp_path):
    monkeypatch.setattr(store,'SETTINGS_FILE',tmp_path/'ai.json')
    for key in store.FIELDS:
        monkeypatch.setattr(settings,key,getattr(settings,key))
    cfg={'execution':dict(mode='compatible',model='exec',base_url='https://example.test/v1',api_key='only-exec'),
         'review':dict(mode='local',model='audit',base_url='http://localhost:11434')}
    view=store.update_ai(dict(skill_models=cfg,base_url='https://example.test/api',provider='mock'))
    assert 'only-exec' not in json.dumps(view)
    settings.skill_models={}
    store.load_runtime_settings()
    assert stage('review').model=='audit' and stage('execution').model=='exec'
    with pytest.raises(ProcessingError):
        stage('execution').call('x','y')
    with pytest.raises(ProcessingError):
        merge_roles({'execution':dict(mode='compatible',model='a',base_url='https://other.test')},settings.skill_models)
    assert merge_roles({'execution':{'mode':'inherit'}},settings.skill_models).keys()=={'review'}


@pytest.mark.parametrize('url',['http://remote.invalid:11434','http://127.0.0.1:11434?a=1','http://u:p@localhost:1234'])
def test_local_only(url):
    with pytest.raises(ProcessingError):
        StageClient('local',url,'test')


def test_isolated_calls(monkeypatch):
    calls=[]
    def fake(url,**kw):
        calls.append(kw['json']['messages'])
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'choices':[{'message':{'content':'done'},'finish_reason':'stop'}]})
    monkeypatch.setattr('app.skill_models.httpx.post',fake)
    provider=StageClient('compatible','http://localhost:9000/v1','writer')
    assert ev.generate(provider,'first','method')=='done'
    assert ev.generate(provider,'second')=='done'
    assert len(calls[1])==2 and 'method' not in str(calls[1]) and 'first' not in str(calls[1])


def test_table_replay_and_fact_scope():
    spec=dict(preserve_words=True,deliverable='两列 Markdown 表格',checks=[])
    good='|原|改|\n|---|---|\n|甲,乙|甲，乙｜全角|\n\n甲，乙。'
    assert not ev.contract_issues('校对\n甲,乙。',good,spec)
    assert ev.contract_issues('校对\n甲,乙。',good.replace('甲,乙','甲，乙'),spec)
    assert ev.contract_issues('两场人数不同','不能比较人数。问路率下降明显。',dict(deliverable='笔记',checks=[]))
    assert ev.contract_issues('设计','首选提示词：一段',dict(deliverable='六套方案及提示词',checks=[]))
    assert ev.contract_issues('研究摘要','该指标差异显著。',dict(deliverable='论文题名',checks=[]))


def test_self_review_and_failures(monkeypatch):
    p=StageClient('local','http://localhost:11434','writer')
    item=dict(id='abc',title='标题',summary='说明',use_when='写作',steps=['列出','改写'],
              procedure=dict(inputs='素材',checks=['完整'],deliverable='中文结果',fallback='等待',executor='reasoning'))
    monkeypatch.setattr(ev,'assess_one',lambda _,req,answer,spec:dict(status='ok' if answer=='yes' else 'failed',issues=[],reason='check'))
    monkeypatch.setattr(ev,'generate',lambda *a:'yes')
    assert ev.trial(item,p,'test',baseline='no')['report']['failure_stage']=='review'
    other=StageClient('local','http://localhost:11434','different')
    assert ev.trial(item,p,'test',baseline='no',judge=other)['report']['passed']
    def fail(*a):
        raise ProcessingError('SKILL_TIMEOUT','执行超时')
    monkeypatch.setattr(ev,'generate',fail)
    r=ev.trial(item,p,'test',baseline='no',judge=other)
    assert r['report']['failure_stage']=='execution' and not r['report']['passed']
