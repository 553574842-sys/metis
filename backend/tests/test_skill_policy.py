"""Tests for task families, independent checking and bounded repair without live inference."""
import io,zipfile
import pytest
from app import skill_evaluation as e
from app.skill_policy import classify,decorate
from app.skill_packages import instructions,build_package


@pytest.mark.parametrize('text,kind',[
    ('生成摘要','generate'),('错字校对','edit'),('多轮追问意向','dialogue'),
    ('产品策略','method'),('渲染视频','tool'),('生成视频脚本','generate')])
def test_profile(text,kind):
    assert classify(text,'')==kind


def test_contract_and_quotes():
    assert e.clean_quote('非激活 '+chr(96)+'#F5F7FA'+chr(96))==e.clean_quote('非激活 #F5F7FA')
    assert e.clean_quote('1.1')!=e.clean_quote('11')
    assert e.classify_pair({'status':'ok'},{'status':'review'},False)[0]=='review'
    assert e.classify_pair({'status':'ok'},{'status':'ok'},False)[0]=='no_gain'
    spec=dict(deliverable='完整修订文',checks=[],preserve_words=True)
    assert e.contract_issues('只改标点\n甲和乙。','|甲和乙。|无|\n甲、乙。',spec)
    assert not e.contract_issues('只改标点\n甲和乙。','甲和乙！',spec)


def item():
    p=dict(executor='reasoning',inputs='原文',deliverable='全文',checks=['只改标点'],
           fallback='补充材料',step_sources=['a','b'])
    decorate(p,'校对标点','')
    return dict(id='01234567',title='校对标点',summary='原文标点检查',steps=['检查','修订'],
                use_when='校对',procedure=p,work_id='v',proof=None,evidence=[dict(id=k,title=k) for k in 'ab'])


class Provider:
    model='fixture'
    def structured(self,prompt,schema):
        if schema['title']=='Challenge':
            return {'request':'只改标点\n新的文章！'}
        import json
        sample=json.loads(prompt.split('\n',1)[1])
        return dict(quoted_input='只改标点',output_quote=sample['output'],checked_requirements=['符合'],
                    reason='通过检查',meets_checks=True,grounded=True,complete=True)


def test_retry_keeps_input_out_of_guide_and_requires_fresh_trial(monkeypatch):
    card=item()
    text='只改标点\n内部素材。'
    def generate(provider,request,skill=''):
        return request.splitlines()[1] if '连接词' in skill else '错误'
    monkeypatch.setattr(e,'generate',generate)
    result=e.trial(card,Provider(),text)
    r=result['report']
    assert r['passed'] and r['holdout']['passed']
    assert len(r['attempts'])==2 and r['repairs']==['preserve']
    assert r['input_sha256']!=r['holdout']['input_sha256']
    assert 'repairs' not in card['procedure']
    card['procedure']['repairs']=r['repairs']
    with zipfile.ZipFile(io.BytesIO(build_package(card))) as z:
        text=z.read(next(n for n in z.namelist() if n.endswith('SKILL.md'))).decode()
        assert '连接词' in text and '内部素材' not in text
        assert e.digest(instructions(card))==r['guide_sha256']


def test_no_promotion_when_repair_does_not_generalize(monkeypatch):
    monkeypatch.setattr(e,'generate',lambda provider,request,skill='':
                        '内部素材。' if '连接词' in skill else '错误')
    r=e.trial(item(),Provider(),'只改标点\n内部素材。')['report']
    assert not r['passed'] and r['status']=='review' and not r['holdout']['passed']


def test_no_retry_if_judge_fabricated_evidence(monkeypatch):
    monkeypatch.setattr(e,'generate',lambda provider,request,skill='':'原稿。' if skill else '原稿！')
    r=e.trial(item(),Provider(),'请校对\n原稿。')['report']
    assert r['status']=='review' and len(r['attempts'])==1


def test_max_three_distinct_repairs(monkeypatch):
    def fail(*args):
        return dict(status='failed',reason='失败',issues=[],grounded=False,complete=False,meets_checks=False)
    monkeypatch.setattr(e,'assess_one',fail)
    monkeypatch.setattr(e,'generate',lambda *args:'错误')
    r=e.trial(item(),Provider(),'新稿',limit=10)['report']
    assert not r['passed'] and len(r['attempts'])==4 and len(set(r['repairs']))==3


def test_preflight_keeps_text_local_and_does_not_force_tools_into_text():
    from app.skill_learning import learn
    class Model:
        def structured(self,prompt,schema):
            self.options=schema['$defs']['SkillDraft']['properties']['executor']['enum']
            return {'skills':[]}
    m=Model()
    learn(m,[],dict(task='整理访谈',deliverable='文字清单',distinctive='多轮'))
    assert m.options==['reasoning']
    learn(m,[],dict(task='联网下载并整理',deliverable='文字清单',distinctive='多轮'))
    assert 'external' in m.options


def test_guard_does_not_silently_reclassify_tool():
    p=dict(executor='external',deliverable='需要企业接口的报告')
    decorate(p,'获取报告','')
    assert p['kind']=='tool' and p['executor']=='external'


def test_holdout_cannot_reuse_same_request(monkeypatch):
    monkeypatch.setattr(e,'generate',lambda provider,request,skill='':'原始数据' if '连接词' in skill else '错误')
    monkeypatch.setattr(e,'challenge',lambda *args:'只改标点\n原始数据')
    r=e.trial(item(),Provider(),'只改标点\n原始数据')['report']
    assert not r['passed'] and r['status']=='review'


@pytest.mark.parametrize('code',['AI_OUTPUT_INCOMPLETE','AI_SCHEMA_INVALID','excess'])
def test_draft_recovery(code):
    from app.skill_learning import learn
    class Provider:
        calls=0
        def structured(self,prompt,schema):
            self.calls+=1
            if self.calls==1:
                if code=='excess':
                    return dict(skills=[dict(steps=[{}]*10)])
                raise e.ProcessingError(code,'interrupted')
            assert schema['properties']['skills']['maxItems']==1
            fields=schema['$defs']['SkillDraft']['properties']
            assert fields['steps']['maxItems']==8 and fields['checks']['minItems']==1
            assert fields['executor']['enum']==['reasoning']
            return {'skills':[]}
    provider=Provider()
    assert learn(provider,[{}],dict(task='整理',deliverable='提纲',distinctive='分组'))==[]
    assert provider.calls==2


def test_no_regeneration_on_missing_model():
    from app.skill_learning import learn
    class Missing:
        def structured(self,*args):
            raise e.ProcessingError('LOCAL_MODEL_UNAVAILABLE','unavailable')
    with pytest.raises(e.ProcessingError):
        learn(Missing(),[{}],dict(task='编辑',deliverable='清单',distinctive='复核'))


def test_truncated_control_cannot_block_delivery_or_prove_gain(monkeypatch):
    def generate(provider,request,skill=''):
        if not skill:
            raise e.ProcessingError('SKILL_OUTPUT_ERROR','incomplete')
        return '稿件！'
    monkeypatch.setattr(e,'generate',generate)
    result=e.trial(item(),Provider(),'只改标点\n稿件。')
    assert result['output']=='稿件！' and result['baseline']==''
    assert not result['report']['passed'] and result['report']['status']=='review'
    assert result['report']['verdict']['status']=='ok'
