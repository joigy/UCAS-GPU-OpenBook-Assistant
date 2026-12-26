"""与原引擎同一套本机 Ollama 配置，允许测量格式、截断和实际 token 用量。"""
from contextlib import closing
import http.client
import json
import engine

FIRST = ('先独立一行只写“答案：”加大写选项字母。单选只写一项，多选按顺序连写全部正确选项。'
         '按原文逐项核对，注意否定词、单位和代码标签。没有充分条件可写“答案：无法确定”。'
         '下一行用不超过80字解释关键判据或代入式，不要复述题目、改写答案或展开试错过程。')

def prepare(q,refs,first=False):
    history=engine.messages(q,refs)
    if first and engine.is_choice(q):
        prompt=history[-1]['content']
        prefix,marker,rest=prompt.rpartition('\n\n先给不超过80字')
        if not marker or not prefix.endswith(q):
            raise ValueError('无法定位原引擎的选择题输出要求')
        history[-1]['content']=prefix+'\n\n'+FIRST
    return history

def generate(history,limit,stats=None):
    if not (0<limit<=1500):
        raise ValueError('输出长度无效')
    config=dict(model=engine.MODEL,messages=history,stream=True,think=False,keep_alive='30m',
                options=dict(num_ctx=8192,temperature=0,seed=17,num_predict=limit))
    with closing(http.client.HTTPConnection('127.0.0.1',11434,timeout=170)) as conn:
        conn.request('POST','/api/chat',json.dumps(config,ensure_ascii=False).encode(),
                     {'Content-Type':'application/json'})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError(f'本机生成返回 HTTP {response.status}')
        for line in response:
            token=json.loads(line)
            if token.get('error'):
                raise RuntimeError(str(token['error']))
            if delta:=token.get('message',{}).get('content'):
                yield delta
            if token.get('done'):
                reason=token.get('done_reason','')
                if stats is not None:
                    stats.update(done_reason=reason,tokens=token.get('eval_count'),prompt_tokens=token.get('prompt_eval_count'))
                if reason=='length':
                    yield '\n（已达到输出上限，可缩小问题后重试。）'
                return
        raise RuntimeError('本机模型的输出未正常结束')
