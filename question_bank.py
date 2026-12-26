"""独立扩展库。只在真题优先和检索模式打开。全文索引不包含答案或解析。"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from tokens import tokenize

ROOT=Path(__file__).resolve().parent
BANK=ROOT/'banks'
FILE=ROOT/'knowledge'/'extension.db'
SETS=('nvidia','cann','transfer')
TOPIC={'nvidia':'NVIDIA 专项','cann':'CANN 专项','transfer':'综合变式'}
FULL_TO_ASCII=str.maketrans({k:k-0xfee0 for k in range(0xff01,0xff5f)})
TAG=re.compile(r'^\s*(?:【|\[)?(单选|多选)(?:题)?(?:】|\])?\s*[:.]?\s*')
LABEL=re.compile(r'(?m)^[ \t]*([A-D])[.、)][ \t]*')
ID=re.compile(r'(?:NV|CA|TR)[0-9]{2}',re.I)

def load(name):
    return json.loads((BANK/(name+'.json')).read_text(encoding='utf-8'))

def all_questions():
    return [dict(q,suite=name) for name in SETS if (BANK/(name+'.json')).is_file() for q in load(name)]

def compact(s):
    # 不使用 NFKC。上标 ² 与普通数字 2、大小写、运算符要保留。
    s=re.sub(r'[ \t\r\n\u3000]+',' ',s).strip()
    return re.sub(r'(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])','',s)

def parts(q):
    s=q.strip().translate(FULL_TO_ASCII)
    kind=TAG.match(s)
    rest=s[kind.end():] if kind else s
    groups=LABEL.split(rest)
    if len(groups)!=9 or groups[1::2]!=list('ABCD'):
        return None
    stem=compact(groups[0])
    opts=tuple(compact(s) for s in groups[2::2])
    if not stem or not all(opts) or len(set(opts))!=4:
        return None
    return (kind[1] if kind else ''),stem,opts

def fingerprint(q):
    parsed=parts(q)
    # 保留题文及全部选项。换序后仍可命中候选。
    value=json.dumps([parsed[1],sorted(parsed[2])],ensure_ascii=False) if parsed else q.strip().replace('\r\n','\n')
    return hashlib.sha256(value.encode()).hexdigest()

def build(data=None,target=FILE):
    rows=all_questions() if data is None else data
    sources=load('sources')
    if not rows:
        raise ValueError('题库为空')
    target.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        dest=Path(tmp)/'build.db'
        with closing(sqlite3.connect(dest)) as db,db:
            db.executescript("""
            CREATE TABLE prompts(id TEXT PRIMARY KEY COLLATE NOCASE, vendor TEXT, suite TEXT,
                         topic TEXT, origin TEXT, query TEXT, sources TEXT, fingerprint TEXT UNIQUE);
            CREATE TABLE solutions(id TEXT PRIMARY KEY, answer TEXT, explanation TEXT);
            CREATE VIRTUAL TABLE question_fts USING fts5(id UNINDEXED,subject,body,tokenize='unicode61');
            """)
            for item in rows:
                k=item['id']
                if not ID.fullmatch(k) or not 0<len(item['query'])<=6000:
                    raise ValueError(k)
                if not item['sources'] or any(x not in sources for x in item['sources']):
                    raise ValueError('来源不可追溯 '+k)
                parsed=parts(item['query'])
                expected=item['answer']
                if (item['suite'] not in SETS or not parsed or not re.fullmatch('[A-D]+',expected) or
                    ''.join(sorted(set(expected)))!=expected or not item['explanation'].strip() or
                    parsed[0]!=('单选' if len(expected)==1 else '多选')):
                    raise ValueError('选项或答案无效 '+k)
                db.execute('INSERT INTO prompts VALUES(?,?,?,?,?,?,?,?)',
                    (k,item['vendor'],item['suite'],item['topic'],item['origin'],item['query'],
                     json.dumps(item['sources']),fingerprint(item['query'])))
                db.execute('INSERT INTO solutions VALUES(?,?,?)',(k,item.get('answer',''),item['explanation']))
                db.execute('INSERT INTO question_fts VALUES(?,?,?)',
                    (k,tokenize(item['vendor']+' '+item['topic']),tokenize(item['query'])))
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise ValueError('新库完整性校验未通过')
        os.replace(dest,target)
    return len(rows)

def database():
    db=sqlite3.connect(FILE.as_uri()+'?mode=ro',uri=True,timeout=5)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    return db

def count():
    if not FILE.is_file(): return 0
    with closing(database()) as db:
        return db.execute('SELECT COUNT(*) FROM prompts').fetchone()[0]

def get(key):
    if not FILE.is_file() or not ID.fullmatch(key):return
    with closing(database()) as db:
        row=db.execute('SELECT id,query FROM prompts WHERE id=?',(key,)).fetchone()
    return dict(row) if row else None

def source(row):
    name=row['vendor']+' '+row['id']+' · '+row['topic']+' · '+row['origin']
    return dict(kind='exam',bank=True,id=row['id'],label=name,review=False,text=row['query'],
                url='/bank#'+row['id'])

def match(q,show_answer=True):
    if not FILE.is_file():return
    with closing(database()) as db:
        if ID.fullmatch(q.strip()):
            row=db.execute('SELECT * FROM prompts WHERE id=?',(q.strip(),)).fetchone()
            current=None
        else:
            row=db.execute('SELECT * FROM prompts WHERE fingerprint=?',(fingerprint(q),)).fetchone()
            current=parts(q)
        if not row:return
        remap=False
        old=parts(row['query'])
        if current:
            if not old or current[0] and current[0]!=old[0]:return
            if current[1]!=old[1] or set(current[2])!=set(old[2]):return
            remap=current[2]!=old[2]
            if remap and any(re.search(r'以上|上述|[A-D]项|选项[A-D]|\babove\b',s,re.I) for s in old[2]):return
        route='扩展题换序' if remap else '扩展题匹配'
        if not show_answer:return route,source(row),''
        solution=db.execute('SELECT * FROM solutions WHERE id=?',(row['id'],)).fetchone()
        answer=solution['answer']
        if remap:
            answer=''.join(sorted('ABCD'[current[2].index(old[2]['ABCD'.index(letter)])] for letter in answer))
        result=('按当前顺序，' if remap else '')+'参考答案：'+answer+'\n'
        result+=solution['explanation']+'\n\n'+row['id']+' · '+row['origin']+'。'
        if remap: result+='已按全部选项内容重排字母。'
        return route,source(row),result

STOP=set('a b c d e x y using of the this in on out or and to it for is are that 的 以下 下列 哪些 一项 正确 什么 选择 多选 单选 关于 说法 不是 一个 其中'.split())
def search(q,limit=3):
    if not FILE.is_file() or not q.strip() or limit<1:return []
    terms=list(dict.fromkeys(x for x in tokenize(q[:650]).split() if len(x)>1 and x not in STOP))[:45]
    if not terms:return []
    expr=' OR '.join('"'+x+'"' for x in terms)
    with closing(database()) as db:
        rows=db.execute("""SELECT p.* FROM question_fts JOIN prompts AS p USING(id)
                WHERE question_fts MATCH ? ORDER BY bm25(question_fts,0,4,1),p.id LIMIT 20""",(expr,))
        result=[]
        for row in rows:
            shared=set(tokenize(row['vendor']+' '+row['topic']+' '+row['query']).split()).intersection(terms)
            if len(shared)<min(3,len(terms)) and not any(len(w)>=5 for w in shared):
                continue
            result.append(source(row))
            if len(result)>=limit:break
    return result

if __name__=='__main__':
    print('扩展题库已生成',build(),'题')
