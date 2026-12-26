"""Portable output contract and deterministic checks shared by export and execution."""
import re
from difflib import SequenceMatcher

NUM = r'(\d{1,2}|[一二两三四五六七八九十])'
def count(text):
    if text.isdigit():
        return int(text)
    return '零一二三四五六七八九十'.index(text.replace('两','二'))


def contract(spec):
    text = ' '.join([spec['deliverable'], *spec['checks']])
    result = dict(version=1, executor=spec.get('executor','reasoning'),
                  preserve_words=bool(spec.get('preserve_words')))
    if '表格' in text or '两列' in text:
        result['table'] = True
        if re.search('两列|二列|2\\s*列',text):
            result['columns'] = 2
        m = re.search(r'(?:数据行数量严格为|共)\s*'+NUM+r'(?:\s*行数据|(?=\s|$))',text)
        if m:
            result['rows'] = count(m[1])
    for key, pattern in [('titles',r'\s*[个条篇种组]?\s*(?:不同的?)?(?:英文|英语|论文|学术){0,3}标题'),
                         ('prompts',r'\s*(?:套|种|组|段|条|个)\s*(?:不同的?)?(?:[^。，；]{0,10}方案|[^。，；]{0,6}提示词)')]:
        m = re.search(NUM+pattern,text)
        if m and (key!='prompts' or ('提示词' in text and '方案' in text)):
            result[key] = count(m[1])
    return result


def consistency_issues(request,answer,spec):
    errors=[]
    rules=contract(spec)
    flat=answer.replace('**','')
    if not flat.strip():
        return ['没有交付内容。']
    # Negation must scope to the assertion, not any unrelated disclaimer elsewhere.
    for clause in re.split('[。！？；，\\n]',flat):
        if re.search('无法|不足以|不能|不代表|不能说明|并非|尚未|不宜|未能|不等于|不得|不应|不一定',clause):
            continue
        if re.search(r'人数不一样|人数不同|基数不同|基数不明|样本量不同',request) and re.search(
                r'显著(?:提升|改善|下降|降低)|(?:率|效率|效果).{0,8}(?:显著|明显)|(?:率|效率).{0,6}(?:下降|提升|减少).{0,4}\d+%',clause):
            errors.append('缺少可比基数，不能据此判断比例或效果改善。')
        if re.search('摘要|论文|研究',request) and re.search(r'差异显著|显著性差异|统计学意义|statistically significant',clause,re.I) and not re.search(
                r'显著|统计学意义|[pP]\s*[<=＜]',request):
            errors.append('材料没有提供统计显著性的依据。')
        if re.search('没有付费客户|尚无付费客户',request) and re.search('没有收入来源|无收入来源|已有付费客户',clause):
            errors.append('客户与收入状态缺乏输入依据。')
    if rules.get('titles'):
        titles=[]
        for row in flat.splitlines():
            if row.strip().startswith('|') and not re.match(r'^\s*\|[ :|-]+\|',row):
                titles.append(row.strip().strip('|').split('|')[0].strip().casefold())
        if rules.get('table') and (len(titles)-1!=rules['titles'] or len(set(titles[1:]))!=rules['titles']):
            errors.append('表格中的标题数量或去重检查未通过。')
    if rules.get('prompts',0)>1:
        labels = re.findall(r'提示词|prompt\b',flat,re.I)
        blocks = re.findall(r'(?m)^\s*(?:>|[-*] |\d+[.、] )?(?:请)?(?:为|绘制|设计|生成|创建|制作).{32,}',flat)
        cells = [l for l in flat.splitlines() if l.count('|')>=3 and len(l)>80]
        if max(len(labels),len(blocks),len(cells))<rules['prompts']:
            errors.append('未找到与方案数量对应的独立提示词。')
    if rules['preserve_words']:
        material=request.partition('\n')[2] or request.partition('：')[2] or request
        body=flat.strip().split('\n\n')[-1].strip()
        if re.sub(r'\W','',material)!=re.sub(r'\W','',body):
            errors.append('修订全文与原文的非标点内容不一致。')
        elif rules.get('table') and material!=body:
            rows=[l.strip().strip('|').split('|') for l in flat.splitlines() if l.strip().startswith('|')]
            rows=rows[2:]
            changes=[(material[i:j],body[a:b]) for op,i,j,a,b in SequenceMatcher(None,material,body,autojunk=False).get_opcodes() if op!='equal']
            if any(len(row)!=2 or not row[0].strip() or row[0].strip() not in material or
                   not row[1].split('｜')[0].strip() or row[1].split('｜')[0].strip() not in body or
                   row[0].strip()==row[1].split('｜')[0].strip() for row in rows):
                errors.append('修改表与原文或修订文不匹配。')
            else:
                replay=material
                for row in rows:
                    left,right=row[0].strip(),row[1].split('｜')[0].strip()
                    if replay.count(left)!=1:
                        break
                    replay=replay.replace(left,right,1)
                if not changes or replay!=body:
                    errors.append('无法按修改表逐项还原修订全文。')
    return list(dict.fromkeys(errors))
