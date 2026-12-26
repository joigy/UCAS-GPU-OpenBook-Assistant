"""课堂用传统 SIMT 栈。仅解析带 PC 标号、无副作用的结构化 if/else 示例。"""
import operator
import re
from variants import split_options
from option_math import match

CMP={'<':operator.lt,'>':operator.gt,'==':operator.eq,'!=':operator.ne,'<=':operator.le,'>=':operator.ge}
LABEL=re.compile(r'\s*(?:PC\s*=?\s*)?([A-Z])\s*')

def trace(code,tail):
    sizes=re.findall(r'warp\s*(?:size\s*(?:is|=|of)|大小为)\s*(\d{1,2})(?!\d)',code,re.I)
    var=re.search(r'int\s+(\w+)\s*=\s*threadIdx\.x\s*;',code)
    if len(sizes)!=1 or not var or 'threadIdx.y' in code or 'blockIdx.' in code:return
    n=int(sizes[0])
    change=re.search(r'warp\s*(?:大小由\s*(\d+)\s*增至|size[^?]{0,60}?(?:changes|increases) to)\s*(\d{1,2})(?!\d)',tail,re.I)
    if change:
        if change[1] and change[1]!=sizes[0]:return
        n=int(change[2])
    elif re.search(r'warp\s*(?:大小|size)|\b(?:instead|change)\b|改为|增至|改变|减至|翻倍',tail,re.I):return
    if not 1<=n<=64 or re.search('从右|反向|从高|right to left|按位取反|倒序|逆序|高位|低位|从 1 开始',code+tail,re.I):return
    params={k:int(v) for k,v in re.findall(r'\bint\s+([a-zA-Z]\w*)\s*=\s*(\d{1,6})\s*;',code[:var.start()])}
    for k in params:
        override=re.findall(r'\b'+re.escape(k)+r'\s*=(?!=)\s*(\d{1,6})(?!\w|[+*/.-])',tail)
        if len(override)>1:return
        if override:params[k]=int(override[0])
        elif re.search(r'\b'+re.escape(k)+r'\s*=',tail):return
    stack=[]
    masks={}
    pairs={}
    joins={}
    divergent=[]
    active=set(range(n))
    pending=[]
    for line in code[var.start():].splitlines():
        stmt,_,comment=line.partition('//')
        clean=re.sub(r'\s+','',stmt)
        if not clean:continue
        token=LABEL.fullmatch(comment)
        label=token[1] if token else None
        if label and label in masks:return
        if clean.startswith('if('):
            cond=re.fullmatch(r'if\('+re.escape(var[1])+r'(?:%(\d{1,5}))?(==|!=|<=|>=|<|>)([A-Za-z]\w*|\d{1,6})\)\{',clean)
            if not cond or not label or pending or (cond[1] and int(cond[1])==0):return
            rhs=int(cond[3]) if cond[3].isdigit() else params.get(cond[3])
            if rhs is None:return
            sub={i for i in active if CMP[cond[2]](i%int(cond[1]) if cond[1] else i,rhs)}
            masks[label]=active
            if sub and active-sub:divergent.append(label)
            stack.append((label,active,active-sub))
            active=sub
            continue
        if clean=='}else{':
            if not stack or not label or pending:return
            pc,parent,other=stack[-1]
            if other is None:return
            active=other
            pairs[pc]=label
            stack[-1]=(pc,parent,None)
        elif clean=='}':
            if not stack or stack[-1][2] is not None:return
            pc,active,_=stack.pop()
            pending.append(pc)
        elif clean!='__syncthreads();' and clean!=f'int{var[1]}=threadIdx.x;':
            return
        if label:
            masks[label]=active
            for pc in pending:joins[pc]=label
            pending.clear()
    if stack or pending or not joins:return
    return n,masks,joins,pairs,divergent

def solve(q):
    parsed=split_options(q)
    if not parsed:return
    stem,opts=parsed
    code,mark,tail=stem.rpartition('}')
    if not mark or not ('threadIdx.x' in code and 'else' in code):return
    if re.search(r'不正确|错误|不成立|不发散|相反|未发生|不活跃|\b(?:not|except|incorrect|inactive)\b',tail,re.I):return
    info=trace(code,tail)
    if not info:return
    n,masks,joins,pairs,divergent=info
    detail='按传统 SIMT 栈，分支与重收敛点为 '+ '，'.join(k+' → '+v for k,v in joins.items())+'。'
    if re.search(r'how many instructions lead to divergence|触发.*分支发散.*有多少',tail,re.I):
        why=f'按 {n} 个 lane 逐层代入条件，同一入口的活跃线程中既有真又有假才发散。'
        return match(len(divergent),opts,why+'发散 PC 为 '+('、'.join(divergent) or '无')+'。')
    if re.search(r'active mask|活跃掩码|活跃线程|活动掩码',tail,re.I):
        target=re.findall(r'\b(?:PC|[Ii]nstruction)\s*=?\s*([A-Z])\b',tail)
        if len(target)!=1 or target[0] not in masks:return
        pc=target[0]
        lanes=sorted(masks[pc])
        bits=''.join('1' if i in lanes else '0' for i in range(n))
        why=f'按 {n} 个 lane，左起为 lane 0，PC {pc} 入口活跃集合 {lanes}，掩码 {bits}。'
        if 'threadIdx.x' in tail:
            if len(lanes)==1:return match(lanes[0],opts,why)
            return
        if bits in opts and all(re.fullmatch('[01]{'+str(n)+'}',o) for o in opts):
            return opts[bits],why
        return
    if '多选' in q and re.search(r'which instructions are reconvergence PC',tail,re.I):
        if all(re.fullmatch('[A-Z]',o) for o in opts) and set(joins.values())<=set(opts):
            return ''.join(sorted(opts[c] for c in set(joins.values()))),detail
    if '单选' in q and all(re.fullmatch('[A-Z]',o) for o in opts):
        pair=re.search(r'PC\s*([A-Z])\s*和\s*([A-Z])\s*的(?:分支)?收敛点',tail)
        post=re.search(r'post[- ]dominator of (?:the )?instruction ([A-Z])',tail)
        pc=pair[1] if pair and pairs.get(pair[1])==pair[2] else post[1] if post else None
        if joins.get(pc) in opts:
            return opts[joins[pc]],detail
    if '多选' in q and '收敛点' in tail and len(joins)==3:
        # 只在三个分支确实形成一条嵌套链时使用“最内层/中间层/全局”。
        keys=list(joins)
        if keys!=list(pairs) or min(list(masks).index(k) for k in pairs.values()) < max(list(masks).index(k) for k in keys):
            return
        if keys!=list(reversed([k for k in masks if k in joins])):return
        layers=dict(zip(['最内层','中间层','最外层'],joins.values()))
        layers['全局']=layers['最外层']
        hits=[]
        for o,l in opts.items():
            m=re.fullmatch(r'PC\s*=\s*([A-Z])\s*是(最内层|中间层|最外层|全局)的?收敛点',o)
            if not m:return
            if m[1]==layers[m[2]]:hits.append(l)
        if hits:return ''.join(hits),detail

def check(q):
    if 'threadIdx.x' not in q or 'else' not in q or 'warp' not in q.lower():return
    try:
        found=solve(q)
    except (ValueError,ArithmeticError):
        return
    if not found:return
    answer,detail=found
    if len(answer)>1 and '多选' not in q:return
    return f'答案：{answer}\n{detail}'
