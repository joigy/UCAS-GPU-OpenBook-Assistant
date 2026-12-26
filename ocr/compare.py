"""用户主动对照当前题文。仅读真题文字，不把相似度作为答题依据。"""
from difflib import SequenceMatcher
import re
from paper_ocr import NARROW

KIND = re.compile(r"^\s*(?:【|\[|\()?(单选|多选)(?:题)?(?:】|\]|\))?\s*[:.]?\s*")


def _compact(text):
    """保留原字符串中的位置，方便从差异定位回可编辑的输入框。"""
    text=text.translate(NARROW)
    tag=KIND.match(text)
    indexes=[i for i in range(tag.end() if tag else 0,len(text)) if not text[i].isspace()]
    return ''.join(text[i] for i in indexes),indexes,tag[1] if tag else ""


def _grams(s):
    return {s[i:i+2] for i in range(len(s)-1)}


def _range(indexes,i,j):
    start=indexes[i] if i<len(indexes) else indexes[-1]+1
    return start,(indexes[j-1]+1 if j>i else start)


def _changes(left,right,match):
    _,ix,_=_compact(left)
    _,jx,_=_compact(right)
    diffs=[]
    for op,i,j,k,l in match.get_opcodes():
        if op=="equal":
            continue
        begin,end=_range(ix,i,j)
        old,end_old=_range(jx,k,l)
        diffs.append(dict(start=begin,end=end,before=left[max(0,begin-14):begin],
            after=left[end:end+14],seen=left[begin:end],historical=right[old:end_old]))
    return diffs


def check(db,text):
    query,_,kind=_compact(text)
    if len(query)<16:
        return dict(message="请先填入一道完整题目及选项。")
    if len(query)>3400:
        return dict(message="当前文字较长，请先框选一道题。")
    grams=_grams(query)
    candidates={}
    for row in db.execute("SELECT id,paper,number,kind,question,context FROM exam_items ORDER BY line"):
        for with_context in ((False,True) if row['context'] else (False,)):
            raw=(row['context']+'\n' if with_context else '')+row['question']
            key,_,_=_compact(raw)
            if len(key)<16 or not .72*len(query)<=len(key)<=1.39*len(query):
                continue
            if key in candidates:
                candidates[key]["refs"].append(row)
                continue
            other=_grams(key)
            if 2*len(grams & other)<.57*(len(grams)+len(other)):
                continue
            weight=2*len(grams & other)/(len(grams)+len(other))
            candidates[key]=dict(refs=[row],raw=raw,shared=with_context,weight=weight)
    best=[]
    for key,c in sorted(candidates.items(),key=lambda item:item[1]['weight'],reverse=True)[:10]:
        match=SequenceMatcher(None,query,key,autojunk=False)
        ratio=match.ratio()
        if ratio < .84:
            continue
        if c["shared"]:
            # 即使共用材料很长，也要求实际小题的文字接近。
            question=_compact(c["refs"][0]["question"])[0]
            if len(question)<12 or SequenceMatcher(None,query[-len(question):],question,autojunk=False).ratio()<.78:
                continue
        best.append((ratio,c,match))
    if not best:
        return dict(message="没有找到足够相似的真题。请按纸面核对，保留当前题设。")
    best.sort(key=lambda row:row[0],reverse=True)
    _,candidate,match=best[0]
    diffs=_changes(text,candidate["raw"],match)
    refs=candidate["refs"]
    return dict(refs=[dict(id=r['id'],name=f"{r['paper']} 第{r['number']}题") for r in refs],
                kind_changed=bool(kind and any(r['kind'] and r['kind']!=kind for r in refs)),
                multiple=len(best)>1 and best[0][0]-best[1][0]<.025,
                missing_context=not candidate['shared'] and any(r['context'] for r in refs),
                count=len(diffs),differences=diffs[:16])
