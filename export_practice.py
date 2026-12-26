"""把三套自编题导出为独立练习页。只读取本地 JSON 和模板。"""
import json
import re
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


def export():
    papers = [read_paper('unseen', 32), read_paper('holdout', 20), read_paper('generalization',20)]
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
