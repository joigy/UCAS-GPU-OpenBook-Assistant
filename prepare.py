"""首次启动准备，完全在本机执行。重建只替换已生成的索引与 HTML，不改导入的资料。"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

import ingest_course
import ingest_exams
import question_bank
import export_practice
import export_bank

ROOT=Path(__file__).resolve().parent
MATERIALS=ROOT/'materials'

def read_custom(path):
    if path.is_symlink():raise ValueError('题库应为普通文件')
    raw=path.read_bytes()
    items=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(items,list) or not items:
        raise ValueError('题库应为非空 JSON 数组，请参考 examples/questions.json')
    result=[]
    ids=set()
    sample=path.name=='questions.json' and path.parent.name=='examples'
    for j,row in enumerate(items,1):
        def field(key,default=''):
            val=row.get(key,default)
            if not isinstance(val,str):raise ValueError(f'第 {j} 题的 {key} 需要字符串')
            return val.strip()
        if not isinstance(row,dict):raise ValueError(f'第 {j} 题需要一个对象')
        key=field('id')
        query=field('query').replace('\r\n','\n')
        answer=field('answer')
        detail=field('explanation')
        context=field('context')
        if not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}',key) or key.lower() in ids or question_bank.ID.fullmatch(key):
            raise ValueError(f'第 {j} 题编号重复、与扩展库冲突或格式错误')
        ids.add(key.lower())
        m=re.match('【(单选|多选)】',query)
        opts=re.split(r'(?m)^[ \t]*([A-E])[.、．)][ \t]*',query)
        labels=''.join(opts[1::2])
        if not (m and 2<=len(labels)<=5 and labels=='ABCDE'[:len(labels)] and all(v.strip() for v in opts[2::2])
            and len(set(v.strip() for v in opts[2::2]))==len(labels)
            and answer and ''.join(sorted(set(answer)))==answer and set(answer)<=set(labels)
            and (m[1]=='单选')==(len(answer)==1) and detail and len(query)+len(context)+1<=6000
            and opts[0][m.end():].strip()):
            raise ValueError(f'第 {j} 题不完整。请检查【单选】或【多选】、分行选项、答案字母和解析')
        paper=field('paper','示例选择题' if sample else '本机题库')
        result.append(dict(id=key,paper=paper,number=str(j),topic=field('topic','综合'),canonical_id=key,
            context_id=key if context else '',context=context,question=query[m.end():],heading=key,
            kind=m[1],bonus=0,supplement=0,line=j,recording='',answer=answer,
            basis=field('basis','本项目示例' if sample else '用户自行导入'),needs_review=int(row.get('review') is True),explanation=detail))
    return result,raw

def local_pages(directory):
    cards=json.loads((ROOT/'knowledge'/'concepts.json').read_text(encoding='utf-8'))
    rows=[('课程概念卡',i,None,None,row['text'],'concept') for i,row in enumerate(cards,1)]
    if directory.is_symlink():raise ValueError('materials 应为普通目录，不能是符号链接')
    for p in sorted(directory.iterdir()):
        if not p.is_file() or p.is_symlink() or p.name.startswith('.'):continue
        ext=p.suffix.lower()
        if ext in ('.md','.txt'):
            contents=p.read_text(encoding='utf-8-sig').strip()
            for j,pos in enumerate(range(0,len(contents),810),1):
                rows.append((p.name,j,None,None,contents[pos:pos+900],'notes'))
        if ext=='.pdf':
            try:from pypdf import PdfReader
            except ImportError:raise SystemExit('导入 PDF 需要 pypdf。请先安装 requirements.txt 中的依赖。')
            for i,sheet in enumerate(PdfReader(p).pages,1):
                rows.append((p.name,i,None,None,ingest_course._extract(sheet),'pdf'))
    return rows

def prepare(rebuild=False,ucas=False,archive=False):
    MATERIALS.mkdir(exist_ok=True)
    if MATERIALS.is_symlink():raise ValueError('请勿使用符号链接作为材料目录')
    db=ingest_exams.DB
    db.parent.mkdir(exist_ok=True)
    if db.is_file() and not rebuild:
        if ucas or archive:raise SystemExit('添加导入参数时请同时指定 --rebuild')
        print('保留现有课程索引。如已更新材料，请停服后用 --rebuild 重建。')
    else:
        with TemporaryDirectory(dir=db.parent) as tmp:
            target=Path(tmp)/db.name
            if archive:
                ingest_exams.ingest(target)
            else:
                path=MATERIALS/'questions.json'
                if not path.exists():path=ROOT/'examples'/'questions.json'
                rows,raw=read_custom(path)
                ingest_exams.insert_rows(target,rows,path.name,raw)
            pages=ingest_course._read_pages() if ucas else local_pages(MATERIALS)
            ingest_course.insert_pages(target,pages)
            with closing(sqlite3.connect(target)) as con,con:
                con.execute('CREATE TABLE course_vectors(page_id INTEGER,pos INTEGER,sha TEXT,digest TEXT,vector BLOB,PRIMARY KEY(page_id,pos))')
                con.execute('CREATE TABLE exam_vectors(id TEXT PRIMARY KEY,content_sha TEXT,model TEXT,digest TEXT,vector BLOB NOT NULL)')
                if con.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('数据库完整性检查失败')
            os.replace(target,db)
    ingest_exams.export()
    count=question_bank.build()
    export_bank.export()
    export_practice.export()
    with closing(sqlite3.connect(db)) as con:
        print('本机选择题',con.execute('SELECT count(*) FROM exam_items').fetchone()[0],
              '扩展题',count,'页与笔记片段',con.execute('SELECT count(*) FROM course_pages').fetchone()[0])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rebuild',action='store_true',help='资料变动后重建，向量索引也需重算')
    p.add_argument('--ucas-layout',dest='ucas',action='store_true',help='仅完整 26 秋分周 PDF 严格按原页码映射，替代普通材料导入')
    p.add_argument('--archive',action='store_true',help='从 sources/ 读取专用历史试卷 Markdown，替代 JSON 导入')
    prepare(**vars(p.parse_args()))
