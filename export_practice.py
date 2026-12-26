"""将课程自编题和独立验证卷导出为离线练习页。"""
import json
import re
import question_bank
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / '自编题练习.html'
TOKEN = '__PRACTICE_DATA__'


def read_paper(name, total):
    items = json.loads((ROOT / 'tests' / (name + '.json')).read_text(encoding='utf-8'))
    if len(items) != total or len({item['id'] for item in items}) != total:
        raise ValueError(f'{name} 题量或编号异常')
    for i, item in enumerate(items, 1):
        q, a = item['query'], item['answer']
        options = re.findall(r'^([A-H])[.．、)]', q, re.M)
        if (options != list('ABCD') or not a or not set(a) <= set(options)
                or len(a) != len(set(a)) or ('多选' in q) != (len(a) > 1)
                or not item['explanation'].strip() or not item['pages']
                or not all(isinstance(p, int) and p > 0 for p in item['pages'])):
            raise ValueError(f'{name} 第 {i} 题的题型、选项、解析或页码异常')
    return items


def validation():
    items=json.loads((ROOT/'tests'/'validation.json').read_text(encoding='utf-8'))
    notes={r['id']:r for r in question_bank.load('reference')}
    if len(items)!=32:raise ValueError('独立练习卷应含 32 道题')
    for i,item in enumerate(items,1):
        note=notes[item['note']]
        a=item['answer']
        q=question_bank.parts(item['query'])
        if (item['id']!=f'V{i:02}' or note['vendor']!=item['vendor'] or item['sources']!=note['sources']
            or not q or q[0]!=('多选' if len(a)>1 else '单选') or not item['explanation']
            or not a or a!=''.join(sorted(set(a))) or not set(a)<=set('ABCD')):
            raise ValueError(f'验证卷第 {i} 题有误')
    return items

def export():
    papers = [read_paper('unseen', 32), read_paper('holdout', 20), read_paper('generalization',20),validation()]
    html = (ROOT / 'practice.html.in').read_text(encoding='utf-8')
    if html.count(TOKEN) != 1:
        raise ValueError('模板数据占位符异常')
    raw = json.dumps(papers, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    TARGET.write_text(html.replace(TOKEN, raw), encoding='utf-8')
    saved = TARGET.read_text(encoding='utf-8')
    if saved != html.replace(TOKEN, raw) or TOKEN in saved:
        raise ValueError('导出结果核验失败')
    print('练习卷已导出，共', sum(map(len, papers)), '题。')


if __name__ == '__main__':
    export()
