"""逐题评测，本机独立答题只接收题文和选项。给新实验换 --tag，不覆盖历史记录。"""
import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import statistics
import time
import engine
import evaluate

ROOT = Path(__file__).resolve().parent
OUT = ROOT/'reports'/'banks'
SECTIONS = ('course','practice','nvidia','cann','transfer','validation')

def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()

def cases(name):
    if name == 'course':
        with closing(engine.database()) as db:
            rows = db.execute("""SELECT * FROM exam_items WHERE canonical_id=id
                    AND NOT supplement AND NOT needs_review AND kind IN ('单选','多选')
                    ORDER BY line""")
            return [dict(id=r['id'], topic=r['paper'], answer=r['answer'],
                         query='【'+r['kind']+'】'+(r['context']+'\n'+r['question']).strip())
                    for r in rows if re.fullmatch('[A-E]+',r['answer'])]
    if name == 'practice':
        return [row for f in ('unseen','holdout','generalization')
                for row in json.loads((ROOT/'tests'/(f+'.json')).read_text())]
    if name=='validation':
        return json.loads((ROOT/'tests'/'validation.json').read_text(encoding='utf-8'))
    if name not in SECTIONS:
        raise ValueError(name)
    return json.loads((ROOT/'banks'/(name+'.json')).read_text())

def digest(rows):
    return sha(json.dumps([(r['id'],r['query'],r['answer']) for r in rows],ensure_ascii=False))

def solve(row,ask):
    start=time.monotonic()
    reply,route,refs='','',[]
    done=False
    stats={}
    events=(ask(row['query'],'study') if ask is engine.ask else ask(row['query'],'study',stats=stats))
    for event in events:
        if event['type']=='sources':
            if any(i['kind']!='course' for i in event['items']):
                raise RuntimeError('独立测试中出现题库来源')
            refs=[s['id'] for s in event['items']]
            route=event['route']
        elif event['type']=='delta':
            reply+=event['text']
        elif event['type']=='error':
            raise RuntimeError(event['text'])
        elif event['type']=='done':
            done=True
    if not done or not route:
        raise RuntimeError('未收到完整回答，暂停并保留已完成记录。')
    parsed=evaluate.parse_reply(reply)
    predicted=parsed.pop('prediction')
    answer=''.join(sorted(row['answer']))
    return dict(id=row['id'],expected=answer,prediction=predicted,correct=predicted==answer,
                kind='多选' if row['query'].startswith('【多选】') else '单选',
                query_hash=sha(row['query']),route=route,sources=refs,reply=reply,
                answer_parser_version=evaluate.ANSWER_PARSER_VERSION,**parsed,
                sec=round(time.monotonic()-start,3),**stats)

def read(tag,suite):
    target=OUT/f'{tag}-{suite}.jsonl'
    return [json.loads(line) for line in target.read_text().splitlines()] if target.exists() else []

def summary(suite,data):
    if not data: return
    print(suite,sum(r['correct'] for r in data),'/',len(data),'median',
          statistics.median(r['sec'] for r in data),'s',flush=True)

def run(suite,tag,version='original',status_only=False):
    items=cases(suite)
    if not items or len(set(r['id'] for r in items))!=len(items):
        raise RuntimeError('题集为空或 ID 重复')
    data=read(tag,suite)
    for row,result in zip(items,data,strict=False):
        if (row['id'],sha(row['query']),''.join(sorted(row['answer'])))!=(result['id'],result['query_hash'],result['expected']):
            raise RuntimeError('题文或答案变动，请另选标签')
    if len(data)>len(items):
        raise RuntimeError('已有记录长度异常')
    if status_only:
        summary(suite,data)
        return
    ask=engine.ask
    code=['engine.py','verify_options.py','calculations.py','address_math.py','execution_math.py',
          'vector_math.py','numerics.py','course_search.py','knowledge/concepts.json','knowledge/documents.db',
          'evaluate.py','tokens.py','lookup.py']
    if version in ('expanded','checked'):
        import assistant
        ask=assistant.ask
        code+=['assistant.py','banks/reference.json','generation.py','technical_refs.py',
               'simt_trace.py','exam_math.py','option_math.py','variants.py','question_bank.py']
    if version=='checked':
        import choice_assistant
        ask=choice_assistant.ask
        code+=['array_checks.py','choice_assistant.py']
    models=engine.local_models()
    if engine.MODEL not in models or engine.EMBED_MODEL not in models:
        raise RuntimeError('本机生成或向量模型不可用')
    config=dict(version=version,mode='study',suite=suite,size=len(items),dataset=digest(items),
                models={n:models[n] for n in (engine.MODEL,engine.EMBED_MODEL)},
                sha256={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in code})
    OUT.mkdir(exist_ok=True,parents=True)
    manifest=OUT/f'{tag}-{suite}.json'
    if manifest.exists():
        if json.loads(manifest.read_text())!=config:
            raise RuntimeError('环境已变动，请另选标签')
    else:
        manifest.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    print(suite,len(items),version,engine.MODEL,config['dataset'][:12],flush=True)
    with (OUT/f'{tag}-{suite}.jsonl').open('a',encoding='utf-8') as f:
        for i,row in enumerate(items[len(data):],len(data)+1):
            rec=solve(row,ask)
            rec['at']=datetime.now().astimezone().isoformat(timespec='seconds')
            f.write(json.dumps(rec,ensure_ascii=False)+'\n')
            f.flush()
            data.append(rec)
            if i==1 or i%5==0:
                print(suite,i,'/',len(items),'correct',sum(r['correct'] for r in data),
                      'last_sec',rec['sec'],engine.processor(),flush=True)
    summary(suite,data)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('suite',nargs='+',choices=SECTIONS)
    p.add_argument('--tag',required=True)
    p.add_argument('--version',choices=['original','expanded','checked'],default='checked')
    p.add_argument('--status',action='store_true')
    a=p.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]{1,48}',a.tag): p.error('标签只能使用字母、数字、横线和下划线')
    for name in a.suite:
        run(name,a.tag,a.version,a.status)
