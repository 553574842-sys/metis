from pathlib import Path

from sqlalchemy import create_engine, delete, select, func

from app.backup import create_backup, restore_backup
from app.jobs import run_until_idle
from app.models import Creator, Skill, Work
from app.pipeline import enqueue
from app.providers import MockProvider
from app.schemas import extraction_schema
from app.skills import backfill


def video(db):
    owner = Creator(display_name='摄影笔记', platform='douyin', profile_url='https://example.invalid/demo',
                    normalized_profile_url='https://example.invalid/demo')
    db.add(owner)
    db.flush()
    work = Work(creator_id=owner.id, title='窗边拍咖啡', body_text='把杯子挪到窗边，让光穿过冰块。',
                platform='douyin', source_mode='mock', content_type='video', processing_state='pending_analysis')
    db.add(work)
    db.flush()
    enqueue(db, 'first', 'analyze', owner.id, work.id)
    db.commit()
    return work.id


def draft(first=0, second=0):
    return dict(title='拍出通透的冰块', summary='用窗外的光勾勒冰块轮廓。', tags=['布光', '饮品摄影', '布光'],
                use_when='在室内拍摄一杯冰咖啡', inputs='咖啡照片', deliverable='布光方案', executor='reasoning',
                checks=['冰块轮廓明亮'], fallback='请提供拍摄光源',
                steps=[dict(knowledge_index=first, action='把杯子放到窗边。'),
                       dict(knowledge_index=second, action='让光穿过冰块。')])


def test_auto_library_and_source_follow_current_analysis(client, db, monkeypatch, tmp_path):
    extract = MockProvider.extract_knowledge
    calls = []
    def generate(self, source):
        calls.append(source['id'])
        return {**extract(self, source), 'skills': [draft(), draft(), draft(90)]}
    monkeypatch.setattr(MockProvider, 'extract_knowledge', generate)
    work_id = video(db)
    run_until_idle()
    assert calls == [work_id]
    result = client.get('/api/v1/skills', params={'tag': '布光', 'q': '咖啡'}).json()
    assert result['total'] == 1
    skill, = result['items']
    assert skill['tags'] == ['布光', '饮品摄影'] and skill['steps'] == [s['action'] for s in draft()['steps']]
    assert skill['origin'] == 'ai'
    assert skill['evidence'][0]['quote'] == '把杯子挪到窗边，让光穿过冰块'
    assert client.get('/api/v1/skills', params={'tag': '光'}).json()['total'] == 0
    assert client.get('/api/v1/skills', params={'q': '%'}).json()['total'] == 0
    assert client.get('/api/v1/skills', params={'offset': 1}).json()['items'] == []
    assert client.get('/api/v1/works/' + work_id).json()['skills'] == [skill]

    backup = create_backup()
    target = tmp_path / 'restored'
    url = 'sqlite:///' + (target / 'restored.db').as_posix()
    restore_backup(Path(backup['directory']), target, url)
    restored = create_engine(url)
    with restored.connect() as con:
        assert con.scalar(select(Skill.id)) == skill['id']
    restored.dispose()

    monkeypatch.setattr(MockProvider, 'extract_knowledge', lambda self, s: {**extract(self, s), 'skills': []})
    db.expire_all()
    work = db.get(Work, work_id)
    enqueue(db, 'second', 'analyze', work.creator_id, work_id, {'reanalysis': True})
    db.commit()
    run_until_idle()
    assert client.get('/api/v1/skills').json()['total'] == 0
    assert client.get('/api/v1/works/' + work_id).json()['skills'] == []


def test_backfill_without_model_calls(db, client):
    work_id = video(db)
    run_until_idle()
    db.execute(delete(Skill))
    db.commit()
    with db.get_bind().begin() as conn:
        backfill(conn)
        backfill(conn)
        assert conn.scalar(select(func.count(Skill.id))) == 1
    assert client.get('/api/v1/skills').json()['total'] == 0
    item, = client.get('/api/v1/skills?view=reference').json()['items']
    assert item['work_id'] == work_id and item['origin'] == 'extracted'
    assert item['steps'] == ['把杯子挪到窗边，让光穿过冰块']


def test_skip_inferences_and_invalid_drafts_without_losing_analysis(db, client, monkeypatch):
    extract = MockProvider.extract_knowledge
    def generate(self, source):
        result = extract(self, source)
        result['knowledge_items'][0]['claim_kind'] = 'inference'
        return {**result, 'skills': [None, {}, draft(), draft(-1)]}
    monkeypatch.setattr(MockProvider, 'extract_knowledge', generate)
    work_id = video(db)
    run_until_idle()
    detail = client.get('/api/v1/works/' + work_id).json()
    assert detail['analysis']['status'] == 'success' and detail['knowledge_items']
    assert detail['skills'] == []


def test_only_video_requests_skills():
    assert 'skills' not in extraction_schema({'content_type': 'image'})['properties']
    schema = extraction_schema({'content_type': 'video'})
    assert 'skills' in schema['required']
    assert 'knowledge_index' in schema['$defs']['SkillStep']['required']


def test_title_only_claim_cannot_pass_via_an_extra_body_reference(db, client, monkeypatch):
    extract = MockProvider.extract_knowledge

    def generate(self, source):
        result = extract(self, source)
        result['knowledge_items'][0].update(content_original=source['title'],
                                            source_segment_refs=['title:0', 'body:0'])
        return {**result, 'skills': [draft()]}

    monkeypatch.setattr(MockProvider, 'extract_knowledge', generate)
    work_id = video(db)
    run_until_idle()
    detail = client.get('/api/v1/works/' + work_id).json()
    assert detail['analysis']['status'] == 'success'
    assert not detail['skills']


def test_multi_source_method_links_all_steps_in_order(db, client, monkeypatch):
    extract = MockProvider.extract_knowledge

    def generate(self, source):
        result = extract(self, source)
        result['knowledge_items'][1]['type'] = 'step'
        return {**result, 'skills': [draft(0,1)]}

    monkeypatch.setattr(MockProvider, 'extract_knowledge', generate)
    work = db.get(Work, video(db))
    work.body_text = '把杯子放到窗边。让光穿过冰块。'
    db.commit()
    run_until_idle()
    skill, = client.get('/api/v1/skills').json()['items']
    assert [item['quote'] for item in skill['evidence']] == ['把杯子放到窗边', '让光穿过冰块']


def test_tool_contract_and_render_verification(client, db, monkeypatch, tmp_path):
    import shutil
    from io import BytesIO
    from zipfile import ZipFile
    import pytest
    from PIL import Image, ImageDraw
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('FFmpeg required')
    extract = MockProvider.extract_knowledge
    def generate(self, source):
        data = extract(self, source)
        spec = draft()
        spec.update(title='无限变焦', executor='zoom_sequence', deliverable='MP4',
                    steps=[dict(knowledge_index=0,action='在第一张图开头关键帧设定缩放210%'),dict(knowledge_index=0,action='在最后一张图结尾关键帧缩放105%')])
        return {**data, 'skills':[spec]}
    monkeypatch.setattr(MockProvider, 'extract_knowledge', generate)
    work = db.get(Work, video(db))
    work.body_text = '两倍扩图每张一秒关键帧从210%缩放到105%。'
    db.commit()
    run_until_idle()
    item, = client.get('/api/v1/skills?view=pending').json()['items']
    assert item['procedure']['executor']=='zoom_sequence'
    assert all('每张图片' in step for step in item['steps'])
    base = '/api/v1/skills/'+item['id']
    assert 'scripts/render.py' in client.get(base).json()['instructions']
    def png(im):
        data=BytesIO()
        im.save(data,'PNG')
        return ('pictures',('test.png',data.getvalue(),'image/png'))
    near = Image.new('RGB',(640,360),'#dd4477')
    ImageDraw.Draw(near).ellipse((130,40,510,320),fill='white')
    far = Image.new('RGB',(640,360),'#005599')
    far.paste(near.resize((320,180)),(160,90))
    assert client.post(base+'/render',files=[png(far),png(near)]).status_code==422
    assert client.get('/api/v1/skills?view=verified').json()['total']==0
    response=client.post(base+'/render',files=[png(near),png(far)],data={'width':1280,'height':720,'fps':24,'seconds':1})
    assert response.status_code==200 and response.content[4:8]==b'ftyp'
    verified,=client.get('/api/v1/skills?view=verified').json()['items']
    assert verified['proof']['frames']==24
    with ZipFile(BytesIO(client.get(base+'/package').content)) as z:
        for suffix in ('/SKILL.md','/references/verification.json','/references/procedure.json','/scripts/render.py'):
            assert any(n.endswith(suffix) for n in z.namelist())
    assert client.get('/api/v1/skills?view=pending').json()['total']==0


def test_zoom_binding_needs_supported_evidence_and_correct_direction():
    from types import SimpleNamespace
    from app.skills import derive_skills
    task=draft()
    task.update(title='连续变焦', executor='zoom_sequence',deliverable='MP4')
    task['steps'][0]['action']='每张图片缩放210%'
    task['steps'][1]['action']='缩放到105%'
    def resolve(text):
        k=SimpleNamespace(id='k',analysis_id='a',item_type='step',claim_kind='source_claim',
                          source_segment_ids=['s'],content_original=text)
        return derive_skills('a',[k],[task],{'s':text})[0].procedure.spec['executor']
    assert resolve('两倍，关键帧一秒')=='external'
    assert resolve('两倍，关键帧一秒从105%到210%')=='external'
    assert resolve('两倍，关键帧一秒从210%到105%')=='zoom_sequence'
    task['steps'].reverse()
    assert resolve('两倍，关键帧一秒从210%到105%')=='external'


def test_skill_review_precedes_generation_and_persists(db,client):
    from app.skill_learning import compile_work
    from app.models import SkillReview
    wid=video(db)
    run_until_idle()
    class Model:
        model='fixture'
        def structured(self,prompt,schema):
            assert schema['title']=='SkillAssessment'
            return dict(category='事实知识',task='',distinctive='',deliverable='',reusable=False,
                        actionable=False,testable=False,decision='knowledge',reason='只有事实')
    model=Model()
    result=compile_work(db,wid,model)
    db.commit()
    assert result['review']['action']=='knowledge'
    assert client.get('/api/v1/works/'+wid).json()['skill_review']['reason']=='只有事实'
    assert not result['items']
    assert not compile_work(db,wid,model)['added']


def test_review_rejects_tool_demo_or_incomplete_method():
    from app.skill_learning import eligible
    from types import SimpleNamespace
    items=[SimpleNamespace(item_type='step')]
    review=dict(task='用工具生成',category='操作流程',distinctive='全自动拖拽上传',decision='create',
                reusable=True,actionable=True,testable=True,deliverable='文件')
    assert eligible(review,items)=='knowledge'
    review.update(distinctive='按亮度分区取舍',testable=False)
    assert eligible(review,items)=='wait'
    review.update(testable=True)
    assert eligible(review,items)=='create'
    assert eligible(review,[SimpleNamespace(item_type='knowledge')])=='knowledge'


def test_text_evaluation_requires_output_and_blind_control(db,client,monkeypatch):
    from app import skill_evaluation as evaluation
    from app.skill_learning import compile_work
    wid=video(db)
    run_until_idle()
    calls=[]
    class Model:
        model='fixture'
        def structured(self,prompt,schema):
            calls.append(schema['title'])
            if schema['title']=='SkillAssessment':
                return dict(category='方法论',task='拍照',distinctive='窗边轮廓提亮',deliverable='布光方案',
                            reusable=True,actionable=True,testable=True,decision='create',reason='具备参数')
            if schema['title']=='Tasks':
                return {'skills':[draft(),draft()]}
            import json
            sample=json.loads(prompt.split('\n',1)[1])['output']
            return dict(quoted_input='冰咖啡',output_quote=sample,checked_requirements=['已检查'],
                        reason='对照',meets_checks=sample=='按方法',grounded=True,complete=True)
    provider=Model()
    res=compile_work(db,wid,provider)
    db.commit()
    assert calls==['SkillAssessment','Tasks']
    sid,=res['added']
    assert client.get('/api/v1/skills?view=verified').json()['total']==0
    monkeypatch.setattr(evaluation,'generate',lambda model,text,skill='':'按方法' if skill else '基线')
    result=evaluation.evaluate(db,sid,provider,request='针对这杯冰咖啡如何打光')
    db.commit()
    assert result['report']['passed']
    assert client.get('/api/v1/skills?view=verified&q=冰咖啡 其他').json()['total']==1
    monkeypatch.setattr(evaluation,'generate',lambda *args:'同一结果')
    assert not evaluation.evaluate(db,sid,provider,request='针对这杯冰咖啡如何打光')['report']['passed']
    db.commit()
    assert client.get('/api/v1/skills?view=verified').json()['total']==0


def test_contract_issues_require_preservation_and_table_shape():
    from app.skill_evaluation import contract_issues
    spec=dict(deliverable='两列 Markdown 表格',checks=['数据行数量严格为 1'])
    request='请保留原文用词与数字。\n苹果和香蕉,共5件。'
    table='|问题|修订|\n|---|---|\n|逗号|全角|\n'
    assert not contract_issues(request,table+'苹果和香蕉，共5件。',spec)
    assert contract_issues(request,table+'苹果、香蕉，共5件。',spec)
    assert contract_issues(request,'苹果和香蕉，共5件。',spec)

    assert contract_issues(request,table+'苹果和香蕉，共5件。生成时间 2023-10-XX',spec)


def test_review_worker_resumes_interrupted_trial(monkeypatch):
    from app import skill_learning, skill_evaluation, pipeline
    from types import SimpleNamespace
    calls=[]
    job=SimpleNamespace(work_id='w',payload={'run':'a'},state='running')
    db=SimpleNamespace(get=lambda *a: SimpleNamespace(current_analysis_id='a',id='w'),commit=lambda: None)
    item=dict(id='s',status='pending',procedure=dict(executor='reasoning'))
    monkeypatch.setattr(skill_learning,'compile_work',lambda *a,**kw:dict(added=[],review={'skill_id':'s'},items=[item]))
    monkeypatch.setattr(pipeline,'assert_owner',lambda *a: None)
    monkeypatch.setattr(skill_evaluation,'evaluate',lambda db,sid,*a,**kw:calls.append(sid))
    skill_learning.process_review(db,job)
    assert calls==['s'] and job.state=='completed'
    item['procedure']['last_evaluation']={'passed':False}
    skill_learning.process_review(db,job)
    assert calls==['s']


def test_skill_does_not_collect_login_secrets(db,client):
    from app.skills import derive_skills
    from app.skill_learning import materials
    wid=video(db)
    run_until_idle()
    run,items,raw=materials(db,wid)
    assert derive_skills(run,items,[draft()],raw)
    assert not derive_skills(run,items,[dict(draft(),inputs='用户的账号登录凭证')],raw)
