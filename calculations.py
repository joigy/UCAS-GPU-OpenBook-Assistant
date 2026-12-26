"""从题干读取常见 GPU 参数，生成供模型复核的可追溯算式。绝不执行输入代码。"""
import re
import unicodedata

def stem(q):
    return re.split(r'(?m)^\s*A[、.．)]\s*',unicodedata.normalize("NFKC",q),maxsplit=1)[0]

def read(pattern,q):
    m=re.search(pattern,q,re.I)
    return tuple(int(t) for t in m.groups()) if m else ()

def numeric_hints(q):
    if re.search(r'active mask|活跃掩码|活动掩码|reconvergence|重汇',q,re.I):
        yield from simt_masks(q)
    text=stem(q).lower().replace('×','x').replace('−','-')
    s=re.sub(r'\s+','',text)
    pair=r'[(（](\d{1,6}),(\d{1,6})[)）]'
    block=read(r'(?:线程块(?:尺寸|大小|维度)?|blockdim|blocksize|block)(?:为|是|=|:)?'+pair,s)
    idx=read('blockidx[=:]?'+pair,s)
    tid=read('threadidx[=:]?'+pair,s)
    width=read(r'(?:宽度?|width|\bw)(?:为|是|=|:)?(\d{1,8})',s)
    if block and idx and tid and min(block)>0:
        bx,by=block
        gx,gy=idx
        tx,ty=tid
        if tx<bx and ty<by:
            x,y=bx*gx+tx,by*gy+ty
            yield f'常规一线程一元素映射 x={gx}*{bx}+{tx}={x}，y={gy}*{by}+{ty}={y}。块内线性编号={ty*bx+tx}。'
            if width and width[0]>x and re.search(r'行主|row-?major',s):
                w=width[0]
                yield f'若行距为宽度且零起始，线性元素偏移=y*W+x={y}*{w}+{x}={y*w+x}。'
    if re.search(r'卷积|convolution',s):
        wh=r'宽(?:度)?[为=:]?(\d{1,4})[,、]?高(?:度)?[为=:]?(\d{1,4})'
        out=read(r'输出(?:分?块|tile)'+wh,s)
        ker=read(r'(?:卷积核|滤波器|掩码)'+wh,s)
        if out and ker and min(*out,*ker)>0:
            x,y=out
            a,b=ker
            u,v=x+a-1,y+b-1
            yield f'在步长1、无膨胀、内部块时，输入范围为({x}+{a}-1)×({y}+{b}-1)={u}×{v}={u*v}个不同输入元素/通道。'
    if re.search(r'字节|bytes?|扇区|sector|segment',s):
        unit=read(r'(?:各读[取]?一个|每个元素(?:占|为)?|sizeof\(\w+\)=)(\d{1,2})字节',s)
        seg=read(r'(\d{1,3})字节(?:对齐)?(?:区段|扇区|段)',s)
        shift=read(r'(?:数组元素|元素下标|\[)(?:i|lane(?:id)?|tid)\+(\d{1,6})(?!\d|\*)',s)
        bounds=read(r'i从(\d{1,3})(?:到|至)(\d{1,3})',s)
        if unit and seg and shift and bounds and min(unit+seg)>0 and bounds[0]<=bounds[1]:
            first=(bounds[0]+shift[0])*unit[0]
            last=(bounds[1]+shift[0]+1)*unit[0]-1
            size=seg[0]
            yield f'若基址按{size}字节对齐且下标连续，每元素{unit[0]}字节，首末字节偏移为{first}和{last}。段号从{first//size}至{last//size}，覆盖{last//size-first//size+1}个段。'
    if 'r2c' in s or '实数傅里叶' in s:
        n=read(r'(\d{1,8})(?:real(?:input)?samples|个实数|个采样点)',s)
        if n and n[0]>0: yield f'一维实数到复数 FFT 的非冗余频谱含 floor({n[0]}/2)+1={n[0]//2+1} 个复数。'
    k=read(r'a\[(\d{1,6}),(\d{1,6})\].{0,25}?b\[(\d{1,6}),(\d{1,6})\]',s)
    t=read(r'(\d{1,4})x(\d{1,4})tiles?',s)
    if k and t and t[0]==t[1] and t[0] and k[1]==k[2]:
        m,n,h=k[0],k[3],t[0]
        yield f'M={m},N={n},K={k[1]}，方形tile边长{h}，输出tile数为{(m+h-1)//h}×{(n+h-1)//h}，每块沿K迭代{(k[1]+h-1)//h}轮。'
    if 'arange' in s:
        step=read(r'arange\(0,(\d{1,7})\)',s)
        limit=read(r'(?:offsets?|idx|index|indices)<(\d{1,9})(?![\d=])',s)
        if step and limit and min(step+limit)>0:
            h,n=step[0],limit[0]
            yield f'若从0开始按{h}无重叠连续分块，N={n}需{(n+h-1)//h}块，最后一块有效{(n-1)%h+1}个。'
    cap=read(r'(\d{1,8})个\d+字节(?:基本)?单元',s)
    per=read(r'每(?:个)?线程(?:使用|需|需要)(\d{1,5})个共享内存(?:基本)?单元',s)
    fixed=read(r'每块(?:另外|额外)?(?:需要|需|使用)(\d{1,6})个(?:基本)?单元',s)
    allowed=re.search(r'候选[为: ]?([\d、,]+)',s)
    if cap and per and fixed and allowed and cap[0] and per[0]:
        for a in re.findall(r'\d+',allowed[1])[:8]:
            if len(a)>7 or not int(a): continue
            n=int(a)
            val=n*per[0]+fixed[0]
            yield f'{n}线程/块需{n}*{per[0]}+{fixed[0]}={val}单元，单计共享内存上限可驻留{cap[0]//val}块/SM。'
    if 'bank' in s:
        banks=read(r'(\d{1,4})个(?:单端口)?bank',s)
        stride=read(r'(?:字地址|word(?:address)?|w=)(\d{1,5})\*(?:i|lane|tid)(?![a-z*])',s)
        lanes=read(r'(\d{1,4})个lane',s)
        if stride and lanes and banks and min(stride+banks+lanes)>0:
            b,n,d=banks[0],lanes[0],stride[0]
            counts={}
            for i in range(n):
                key=(i*d)%b
                counts[key]=counts.get(key,0)+1
            yield f'按连续{n}个lane、字步长{d}、{b}个bank取模，常数偏移只平移bank号，共访问{len(counts)}个bank，最忙bank有{max(counts.values())}个不同字，单端口需{max(counts.values())}轮。'
    rows=read(r'(?:int)?rows=(\d{1,8});',s)
    cols=read(r'(?:int)?cols=(\d{1,8});',s)
    unit=read(r'sizeofintegeris(\d{1,3})bytes?',s)
    if rows and cols and unit:
        yield f'逻辑输入矩阵按每整数{unit[0]}字节连续存储时，大小={rows[0]}×{cols[0]}×{unit[0]}={rows[0]*cols[0]*unit[0]}字节。'
    regs=read(r'(\d{1,9})(?:个32位寄存器|registers)/sm',s)
    warp=read(r'(\d{1,3})threads/warp',s)
    warps=read(r'(\d{1,4})warps/sm',s)
    tail=s[-400:]
    maxreg=read(r'maxnreg(?:,.{0,90}?,)?(?:=|issetas|issetto|为)(\d{1,4})',tail)
    nw=read(r'num_warps(?:=|issetas|issetto|为)(\d{1,4})',tail)
    if regs and warp and maxreg and nw and min(warp+maxreg+nw)>0:
        threads=warp[0]*nw[0]
        need=threads*maxreg[0]
        yield f'假定按每线程Maxnreg上限分配且忽略分配粒度，每块{warp[0]}×{nw[0]}={threads}个线程，需{need}个寄存器，寄存器最多允许{regs[0]}//{need}={regs[0]//need}块。'
        if warps: yield f'另按warp上限可放{warps[0]//nw[0]}块，资源限制取最小值。'
    sm=read(r'(\d{1,7})kbshared?memoryper(?:simtcore|sm)',s)
    per=read(r'eachthread(?:needs|uses)(\d{1,4})(\d)-byte(?:data|elements?)insharedmemory',s)
    fixed=read(r'eachblock(?:needs|uses)(\d{1,5})(\d)-byte(?:data|elements?)insharedmemory',s)
    size=read(r'blocksize(?:is|=)(\d{1,5})',s)
    if sm and per and fixed and size and min(sm+per+size)>0:
        t=size[0]
        nbytes=t*per[0]*per[1]+fixed[0]*fixed[1]
        total=sm[0]*1024
        yield f'共享内存每块需要({t}×{per[0]}×{per[1]}+{fixed[0]}×{fixed[1]})={nbytes}字节，容量{total}字节，可放{total//nbytes}块，含{t*(total//nbytes)}个线程。不能将共享内存需求计为寄存器。'
    if re.search(r'post[ -]?dominat|后支配',text):
        yield from postdominators(stem(q))

def postdominators(text):
    """显式列边且有唯一出口的 CFG，按后支配集合的固定点求直接后支配点。"""
    edges=re.findall(r'\b([A-Za-z]\w{0,15})\s*(?:→|->)\s*([A-Za-z]\w{0,15})\b',text)
    nodes=set(v for e in edges for v in e)
    sinks=nodes-set(u for u,v in edges)
    if len(sinks)!=1 or len(nodes)>32: return
    succ={n:{v for u,v in edges if u==n} for n in nodes}
    reach=sinks.copy()
    for _ in nodes: reach.update(u for u,v in edges if v in reach)
    if reach!=nodes: return
    pd={n:({n} if n in sinks else nodes.copy()) for n in nodes}
    for _ in nodes:
        for n in nodes-sinks:
            pd[n]={n}|set.intersection(*(pd[k] for k in succ[n]))
    for n in sorted(nodes):
        if len(succ[n])<2: continue
        strict=pd[n]-{n}
        first=[v for v in strict if strict-{v} <= pd[v]]
        if len(first)==1:
            yield f'按所列边求交，节点 {n} 的严格后支配集合为 {sorted(strict)}，最近的严格后支配点是 {first[0]}。'

def simt_masks(q):
    """仅识别无循环、无跳出的简易结构化分支。按 lane 集合求谓词交集与合流。"""
    import operator
    cmp={'==':operator.eq,'!=':operator.ne,'<':operator.lt,'>':operator.gt,
         '<=':operator.le,'>=':operator.ge}
    q=stem(q)
    n=read(r'warp\s*(?:size\s*(?:of|is|=)|大小为)\s*(\d{1,2})(?!\d)',q)
    var=re.search(r'int\s+(\w+)\s*=\s*threadIdx\.x\s*;',q)
    if not (n and 0<n[0]<=64 and var): return
    if re.search(r'\b(?:for|while|goto|return|break|continue)\b',q[var.start():].split('__syncthreads')[0]): return
    params={k:int(v) for k,v in re.findall(r'int\s+(\w+)\s*=\s*(\d{1,6})\s*;',q)}
    active=set(range(n[0]))
    stack=[]
    merge=[]
    results={}
    incoming=False
    for line in q[var.start():].splitlines():
        code,_,comment=line.partition('//')
        label=re.fullmatch(r'\s*(?:PC\s*=\s*)?([A-Z])\s*',comment)
        if not code.strip(): continue
        if re.search(r'\bif\s*\(',code):
            m=re.search(r'if\s*\(\s*'+re.escape(var[1])+r'\s*(?:%\s*(\d{1,5}))?\s*([!<>=]=|[<>])\s*(\w{1,8})\s*\)',code)
            if not m or m[1]=='0': return
            rhs=int(m[3]) if m[3].isascii() and m[3].isdigit() else params.get(m[3])
            if rhs is None: return
            sub={i for i in active if cmp[m[2]](i%int(m[1]) if m[1] else i,rhs)}
            stack.append((active,active-sub,False))
            if label: results[label[1]]=active
            active=sub
            continue
        if re.search(r'\belse\b',code):
            if not stack or stack[-1][2]: return
            parent,active,_=stack.pop()
            stack.append((parent,set(),True))
        elif '}' in code and stack:
            if not stack[-1][2]: continue
            active=stack.pop()[0]
            incoming=True
        if label:
            results[label[1]]=active
            if incoming: merge.append(label[1])
            incoming=False
        if '__syncthreads' in code: break
    if stack or not results or not merge: return
    yield '在给出的原始参数下，按结构化if/else合流标号依次是'+'、'.join(merge)+'。'
    if re.search(r'active mask|活跃掩码|活动掩码',q,re.I):
        yield '假设从左到右lane从0递增，按原始参数模拟各PC入口掩码：'+'，'.join(
            k+'=' + ''.join('1' if i in lanes else '0' for i in range(n[0])) for k,lanes in results.items())
