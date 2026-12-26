"""离线评测。题目和参考答案只在本脚本加载，独立答题只传 query。"""
from pathlib import Path
import argparse, hashlib, json, random, re, statistics, time, unicodedata
from contextlib import closing
import engine

HOME = Path(__file__).resolve().parent
REPORTS = HOME / 'reports'

def past():
    rnd=random.Random(2026)
    with closing(engine.database()) as db:
        for year in ('f23','f24','f25'):
            for kind, n in [('单选',6),('多选',4)]:
                rows=db.execute("""SELECT * FROM exam_items WHERE id LIKE ? AND NOT needs_review
                    AND NOT supplement AND canonical_id=id AND kind=? ORDER BY line""",(year+'-%',kind))
                pool=[r for r in rows if re.fullmatch('[A-E]+',r['answer'])]
                for r in rnd.sample(pool,n):
                    yield dict(id=r['id'],query=f"【{kind}】"+(r['context']+'\n'+r['question']).strip(),answer=r['answer'])

def lookup():
    with closing(engine.database()) as db:
        exam=list(db.execute("SELECT * FROM exam_items ORDER BY line"))
        for r in exam:
            hits,explicit=engine.by_exam(db,r['id'])
            byid=explicit and len(hits)==1 and hits[0]['id']==r['id']
            refs,_=engine.by_exam(db,(r['context']+'\n'+r['question']).strip())
            yield dict(id=r['id'],byid=byid,source=not r['supplement'],found=r['id'] in [s['id'] for s in refs],
                       hits=[s['id'] for s in refs],variants=len({s['answer'] for s in refs}))

ANSWER_PARSER_VERSION = 2
# 与 web/index.html 的 parseReply 保持一致；两端共用 tests/answer_parser.json。
_CHOICES = r'[A-E](?:[、,/ \t和及]*[A-E])*'
_ANSWER_LINE = re.compile(r'(?:最终|正确|参考)?答案(?:为|是)?\s*:\s*(无法确定|' + _CHOICES + r')[。.]?', re.I)
_LEGACY_LINE = re.compile(r'(?:\((' + _CHOICES + r')\)|(' + _CHOICES + r'))[。.]?', re.I)


def parse_reply(text):
    lines = [line.translate(str.maketrans('', '', '*[]\x60#')).strip()
             for line in unicodedata.normalize('NFKC', text).splitlines()]
    seen = []

    def add(value):
        current = (''.join(sorted(set(re.findall('[A-E]', value.upper()))))
                   if value != '无法确定' else value)
        if not seen or seen[-1] != current:
            seen.append(current)

    for line in lines:
        match = _ANSWER_LINE.fullmatch(line)
        if match:
            add(match[1])
    # 兼容旧版本裸选项输出：只有首个非空行整个为选项时才作为后备。
    if not seen:
        first = next((line for line in lines if line), '')
        match = _LEGACY_LINE.fullmatch(first)
        if match:
            add(match[1] or match[2])

    final = seen[-1] if seen else ''
    return dict(prediction=final if final != '无法确定' else '',
                answer_status='abstained' if final == '无法确定' else ('parsed' if final else 'unparseable'),
                answer_history=seen, truncated='已达到输出上限' in text)


def choice(text):
    return parse_reply(text)['prediction']


def solve(row):
    start=time.monotonic()
    reply,refs,route='','',''
    failed=False
    try:
        for ev in engine.ask(row['query'],'study'):
            if ev['type']=='sources':
                assert all(s['kind']=='course' for s in ev['items'])
                refs=[s['id'] for s in ev['items']]
                route=ev['route']
            elif ev['type']=='delta': reply+=ev['text']
            elif ev['type']=='error': raise RuntimeError(ev['text'])
    except Exception as exc:
        reply+='\nERROR '+str(exc)
        failed=True
    parsed=parse_reply(reply)
    pred=parsed.pop('prediction')
    if failed:
        pred=''
        parsed['answer_status']='execution_error'
    return dict(id=row['id'],expected=row['answer'],prediction=pred,correct=pred==''.join(sorted(row['answer'])),
                reply=reply,answer_parser_version=ANSWER_PARSER_VERSION,**parsed,sources=refs,route=route,sec=round(time.monotonic()-start,2),model=engine.MODEL,
                query_hash=hashlib.sha256(row['query'].encode()).hexdigest(),kind='多选' if '【多选】' in row['query'] else '单选')

def run(suite,tag):
    REPORTS.mkdir(exist_ok=True)
    file=REPORTS/f'{tag}-{suite}.jsonl'
    if suite=='lookup':
        data=list(lookup())
        file.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in data))
        raw=[x for x in data if x['source']]
        print('ID',sum(x['byid'] for x in data),len(data),'全文',sum(x['found'] for x in raw),len(raw),
              '多条',sum(len(x['hits'])>1 for x in raw),'答案不同',sum(x['variants']>1 for x in raw))
        return
    if not engine.status()['ready']: raise RuntimeError("本机模型不可用")
    test=list(past()) if suite=='past' else json.loads((HOME/'tests'/f'{suite}.json').read_text())
    data=[json.loads(s) for s in file.read_text().splitlines()] if file.exists() else []
    if any(r.get('answer_parser_version')!=ANSWER_PARSER_VERSION for r in data):
        raise RuntimeError('答案解析版本已变更，请另选 --tag，保留历史报告')
    for r,t in zip(data,test):
        assert (r['model'],r['id'],r['query_hash'],r['expected'])==(engine.MODEL,t['id'],hashlib.sha256(t['query'].encode()).hexdigest(),t['answer'])
    with file.open('a') as f:
        for row in test[len(data):]:
            result=solve(row)
            f.write(json.dumps(result,ensure_ascii=False)+'\n')
            f.flush()
            data.append(result)
            print(suite,row['id'],result['prediction'] or '-',result['correct'],result['sec'],flush=True)
    print(suite,sum(x['correct'] for x in data),len(data),'median',statistics.median(x['sec'] for x in data),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('suite',choices=['lookup','unseen','past','holdout','generalization'],nargs='+')
    p.add_argument('--tag',default='run1',help='报告前缀，同名断点续跑。更换配置时请另取名。')
    p.add_argument('--generator',action='store_true',help='测量核对选项前的模型输出')
    a=p.parse_args()
    if a.generator:
        engine.verify=lambda q: None
    if not re.fullmatch('[A-Za-z0-9_-]+',a.tag): p.error('tag 只可含字母、数字、横杠或下划线')
    for suite in a.suite: run(suite,a.tag)
