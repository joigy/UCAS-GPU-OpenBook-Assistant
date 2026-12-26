"""严格的选项文本匹配。只有共用条件、题干和全部选项都相同才尝试换序。"""
import re, unicodedata

def split_options(query):
    parts=re.split(r"(?m)^\s*([A-E])[.、)]\s*",unicodedata.normalize('NFKC',query))
    if len(parts)<5: return
    labels=parts[1::2]
    if labels!=list("ABCDE"[:len(labels)]): return
    stem=re.sub(r'^\s*(?:【|\[)?(?:单选|多选)(?:题)?(?:】|\])?\s*[:.]?\s*','',parts[0]).strip()
    # 不忽略运算符、大小写、数字或选项间的交叉引用。
    options=[s.strip() for s in parts[2::2]]
    if not stem or not all(options) or len(options)!=len(set(options)): return
    if any(re.search(r'以上|上述|前几项|[A-E]项|选项[A-E]|\babove\b|\b(?:both|either|neither|option)\s+[a-e]\b|\b[A-E] (?:and|or) [A-E]\b',o,re.I) for o in options): return
    return stem,dict(zip(options,labels))

def reordered(db,query):
    parsed=split_options(query)
    if not parsed:return
    stem,opts=parsed
    found=[]
    for row in db.execute("SELECT * FROM exam_items ORDER BY line"):
        item=split_options((row['context']+'\n'+row['question']).strip())
        if not item or stem!=item[0] or opts.keys()!=item[1].keys():continue
        if row['needs_review'] or not row['kind'] or not re.fullmatch('[A-E]+',row['answer']): return
        kind=re.match(r'^\s*[【\[]?(单选|多选)',query)
        if kind and kind[1]!=row['kind']:return
        change={old:opts[text] for text,old in item[1].items()}
        if not set(row['answer'])<=set(change): return
        answer=''.join(sorted(change[c] for c in row['answer']))
        found.append((row,answer,change))
    if len({item[1] for item in found})!=1:return
    row,answer,change=found[0]
    detail='，'.join(f'{k} → {v}' for k,v in change.items())
    msg=f'按当前选项顺序，参考答案：{answer}\n\n已核对题干、共用材料和全部选项的文字，仅顺序不同。\n原卷到当前选项的对应关系为 {detail}。\n请在来源中核对原卷讲评，原卷字母与本题顺序不同。'
    return [v[0] for v in found],msg
