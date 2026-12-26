"""同题、同摘录、同采样参数的输出上限与格式对照。以截断题及等量分层对照为诊断样本。"""
import json, random
from unittest.mock import patch
import engine
from generation import generate, prepare
from assess_banks import cases,solve,read,OUT,sha

def sample():
    rnd=random.Random(12625)
    selected=[]
    for group in ['course','practice']:
        rows=cases(group)
        records=read('baseline',group)
        if len(rows)!=len(records):
            raise RuntimeError('先完成基线')
        pairs=[(q,r) for q,r in zip(rows,records) if r['route']=='课件混合检索']
        cut=[p for p in pairs if '达到输出上限' in p[1]['reply']]
        intact=[p for p in pairs if '达到输出上限' not in p[1]['reply']]
        for q,r in cut:
            selected.append((q,r,'截断'))
            options=[p for p in intact if p[1]['kind']==r['kind'] and p[0].get('topic')==q.get('topic')]
            if not options: options=[p for p in intact if p[1]['kind']==r['kind']]
            control=rnd.choice(options or intact)
            intact.remove(control)
            selected.append((*control,'对照'))
    return selected

def run():
    rows=sample()
    if not engine.status()['ready']: raise RuntimeError('请启动本机 Ollama')
    for tag,limit,first in [('last640',640,False),('first320',320,True)]:
        prev=read(tag,'budget')
        for (q,r,kind),rec in zip(rows,prev):
            assert (q['id'],r['query_hash'],kind)==(rec['id'],rec['query_hash'],rec['cohort'])
        path=OUT/f'{tag}-budget.jsonl'
        print(tag,len(prev),len(rows),flush=True)
        with path.open('a',encoding='utf-8') as f:
            for q,r,kind in rows[len(prev):]:
                stats={}
                def chat(query,refs):
                    assert [s['id'] for s in refs]==r['sources']
                    history=prepare(query,refs,first)
                    stats['prompt_hash']=sha(json.dumps(history,ensure_ascii=False))
                    return generate(history,limit,stats)
                with patch.object(engine,'chat',chat):
                    rec=solve(q,engine.ask)
                assert r['query_hash']==rec['query_hash'] and r['route']==rec['route']
                rec.update(**stats,limit=limit,first=first,cohort=kind)
                f.write(json.dumps(rec,ensure_ascii=False)+'\n')
                f.flush()
                print(tag,q['id'],rec['done_reason'],rec['tokens'],rec['correct'],flush=True)

if __name__=='__main__':
    run()
