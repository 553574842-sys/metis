"""Task-specific operating rules. These are product safeguards, not author quotes."""
import re

POLICY = {
    'generate': ('内容生成', '先核对输入事实与适用范围。围绕不同侧重点分别构造候选，去掉同义重复。逐项说明与输入的联系，核对数量、语言、版式和信息一致性。'),
    'edit': ('精确处理', '先锁定受保护内容，按原位置逐处定位可改范围。只做最小修改，列出原片段、原因与替换值。对照差异逐字复查，禁止擅改用词、顺序或数字。不确定处保留并标注。'),
    'dialogue': ('多轮交互', '每次只针对上一个回答追问一个具体细节，先索取事例，再找反例或替代解释。材料足够或明确要求结束时才交付。区分已知事实、待验证假设、反证和下一步验证。缺少可比基数不得宣称改善。'),
    'method': ('专业方法', '提取输入约束，按适用条件选择方法，逐项给出动作、原有参数与单位、取舍和检查方式。新增参数标为建议。对比多个方案时给出首选及不适用条件，不照搬与场景冲突的默认值。'),
    'tool': ('工具执行', '先确认所需输入、工具与权限。没有实际执行时只说明缺什么。产物必须能打开，并按指定格式和内容验收。'),
}

def classify(task, output, distinctive='', executor=None):
    text = task + ' ' + output
    if executor in ('external','zoom_sequence') or re.search(
            r'(生成|制作|导出|渲染|绘制|剪辑).{0,16}(图片|视频|海报|成片|音频|源文件)(?!文案|脚本|提示词|方案|参数|描述|分析)', text):
        if executor in ('external','zoom_sequence') or not re.search('提示词|脚本|文案|策划案',output):
            return 'tool'
    if re.search('多轮|访谈引导|追问|逐轮|逐步提问', text+distinctive):
        return 'dialogue'
    if re.search('校对|纠错|矫正|修正|校正|标点|逐字|原样|格式转换|脱敏',text):
        return 'edit'
    if re.search('参数|策略|方案|配置|规范|诊断|决策|优化路径|评估报告',text+distinctive):
        return 'method'
    return 'generate'


def profile(review):
    return classify(review['task'],review['deliverable'],review['distinctive'])


def compile_prompt(review):
    label,guide=POLICY[profile(review)]
    return (f'任务类型为{label}。{guide}'
            '把教程转成可以独立操作的流程。每一步说明处理对象、具体做法、如何决定下一步。'
            '从资料提取条件、参数、顺序、边界和错误处理，分别绑定真实的原文索引。'
            '禁止写“调用预设指令”“使用前述方法”“让AI处理”等缺少实际做法的步骤。'
            '把原提示词中有用的规则写成直接动作。若原文仅规定输出格式，不能虚构专业规范。'
            '验收条件逐条可观察、可判定。缺输入时具体问什么，哪种情况须停止。'
            '系统保护规则无需冒充来源，不补写资料没有提供的方法。仅一个完整任务，禁止重复、分拆。')


def decorate(spec, title, summary, review=None):
    kind = ('tool' if spec['executor']!='reasoning' else
            profile(review) if review else classify(title,spec['deliverable'],summary))
    if kind=='tool' and spec['executor']=='reasoning':
        spec['executor']='external'
    spec.update(kind=kind,kind_label=POLICY[kind][0])
    if kind=='edit' and '标点' in title+summary+spec['deliverable']:
        spec['preserve_words']=True


# Bounded repair vocabulary prevents test answers or user data being embedded in exports.
REPAIRS = {
    'preserve': '原文中的非标点字符只读。按原文顺序复制，逐处替换标点，不得删除连接词。最后独立输出修订全文，逐字核对后提交。',
    'format': '先搭建交付模板，列出所有必填项、目标条数及列数，逐项填入。表格使用标准分隔行，单元格内不另起行，提交前清点。',
    'facts': '逐项核对每个事实和数字的输入依据。删除无依据的日期、统计判断、效果承诺及占位符。不可比的数据仅分开陈述，不计算提升。',
    'incomplete': '将每项交付要求对应到一个可见结果，先补齐遗漏项再删掉过程说明。仅在资料不足时提出最少的必要问题。',
    'method': '对每一步检查适用条件、具体操作和可观察结果。逐项解决输入约束冲突，删除无法说明理由的额外建议。',
}
