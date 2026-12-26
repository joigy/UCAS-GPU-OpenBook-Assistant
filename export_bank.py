"""把选择题、解析与来源封装成一个无需服务的离线练习页面。"""
import json
from pathlib import Path
from urllib.parse import urlsplit
from question_bank import ROOT,TOPIC,all_questions,load

TARGET=ROOT/'扩展题库.html'

def data():
    questions=all_questions()
    references=load('reference')
    sources=load('sources')
    ids=set()
    for row in questions+references:
        if row['id'] in ids:raise ValueError(row['id'])
        ids.add(row['id'])
        for key in row['sources']:
            meta=sources[key]
            url=urlsplit(meta['url'])
            if url.scheme!='https' or url.netloc!='github.com' or meta['revision'] not in url.path:
                raise ValueError(key)
    return dict(items=questions,notes=references,sources=sources,names=TOPIC)

def export():
    token='__LOCAL_BANK_DATA__'
    template=(ROOT/'bank.html.in').read_text(encoding='utf-8')
    if template.count(token)!=1:raise ValueError('题库网页缺少数据标记')
    pack=data()
    payload=json.dumps(pack,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    html=template.replace(token,payload)
    TARGET.write_text(html,encoding='utf-8')
    if TARGET.read_text(encoding='utf-8')!=html:raise OSError('写入不完整')
    print('已导出选择题',len(pack['items']),'道，技术资料',len(pack['notes']),'条')

if __name__=='__main__':export()
