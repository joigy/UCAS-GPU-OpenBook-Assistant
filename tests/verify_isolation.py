"""离线逐题检查「独立答题」。保留全文检索和公式，禁止题库读操作，用假生成器截取最终提示。"""
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import assistant
import choice_assistant
import engine
import question_bank
from assess_banks import SECTIONS, cases
from evaluate import choice

def run():
    data={name:cases(name) for name in SECTIONS}
    open_db=engine.database
    blocked=[]
    prompts=[]

    def guard(action,table,field,db,source):
        if action==sqlite3.SQLITE_READ and str(table).startswith('exam_'):
            blocked.append(table)
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def protected_db():
        conn=open_db()
        conn.set_authorizer(guard)
        return conn

    def capture(history,limit,stats=None):
        assert [m['role'] for m in history]==['system','user']
        assert limit==assistant.CHOICE_LIMIT
        prompts.append(history[-1]['content'])
        yield '答案：无法确定'

    total=Counter()
    with ExitStack() as context:
        def replace(obj,attr,value):
            context.enter_context(patch.object(obj,attr,value))
        def denied(*args,**kwargs):
            raise AssertionError('独立答题不应访问题库或联网')
        replace(engine,'database',protected_db)
        replace(engine,'local_models',lambda:{engine.MODEL:'offline-test'})
        replace(engine,'ollama',denied)
        replace(assistant.generation,'generate',capture)
        for name in ('database','match','search','get','all_questions','load'):
            replace(question_bank,name,denied)
        for name in ('by_exam','reordered','related'):
            replace(engine,name,denied)
        for suite,rows in data.items():
            count=Counter()
            for row in rows:
                q=row['query']
                prompts.clear()
                events=list(choice_assistant.ask(q,'study'))
                assert [e['type'] for e in events]==['sources','delta','done'],row['id']
                assert all(r['kind']=='course' for r in events[0]['items']),row['id']
                assert not blocked,blocked
                if events[0]['route']=='本机公式核对':
                    assert not prompts
                    count['formula']+=1
                    count['matched']+=choice(events[1]['text'])==''.join(sorted(row['answer']))
                else:
                    assert len(prompts)==1 and '\n\n当前题目\n'+q+'\n\n' in prompts[0],row['id']
                    assert not row.get('explanation') or row['explanation'] not in prompts[0],row['id']
                    count['captured']+=1
            assert count['formula']+count['captured']==len(rows)
            print(suite,len(rows),'生成提示',count['captured'],'公式一致',count['matched'],'/',count['formula'],flush=True)
            total.update(count)
    print('独立路径已检查',total['formula']+total['captured'],'题，未访问试卷表或扩展题库。模拟生成不计推理成绩。')
    return total

if __name__=='__main__':
    run()
