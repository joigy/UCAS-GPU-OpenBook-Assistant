"""保守核验可由题干完整确定的浮点、矩阵和链路算式。"""
import math
import re
import struct
import unicodedata

NUM = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?'
WIDTHS = {'16': 5, '32': 8, '64': 11, '128': 15}


def _fields(s):
    if not (re.search(r'指数|阶码|exponent',s) and re.search(r'尾数|小数|fraction|mantissa|significand',s)):
        return
    if re.search(r'including the hidden|包含隐含|含隐藏|含隐含|不相同|different from',s):
        return
    reference = set(re.findall(r'(?:binary|float|fp)\s*(16|32|64|128)(?!\d)',s))
    if '单精度' in s: reference.add('32')
    if '双精度' in s: reference.add('64')
    if '半精度' in s: reference.add('16')
    if len(reference)!=1: return
    ref = reference.pop()
    bits = set(re.findall(r'(?<![\da-z])(\d{1,3})\s*[- ]?\s*(?:bits?\b|位)',s))
    if len(bits)>1: return
    n = int(next(iter(bits),ref))
    if n!=int(ref) and not re.search(r'same|retain|match|相同|一样|一致|等宽|保留|相等',s): return
    e = WIDTHS[ref]
    f = n-e-1
    if f<1: return
    return (1,e,f), f'binary{ref} 的指数字段占 {e} 位。共 {n} 位，扣除 1 位符号和 {e} 位指数，显式尾数为 {n}−1−{e}={f} 位。'


def _f32(n):
    return struct.unpack('>f',struct.pack('>f',n))[0]


def _addition(s):
    if not re.search(r'binary32|float32|fp32|单精度',s): return
    if not re.search(r'最近|就近|nearest|ties.to.even|取偶',s): return
    if re.search(r'toward|向零|向上|向下|ties away|远离零',s): return
    s=re.sub(r'\s+','',s)
    values={}
    for key,raw in re.findall(r'([a-z])=([+-]?2\^[+-]?\d{1,3}|'+NUM+r')(?![\d^*/+\-]|\.\d)',s):
        if key in values: return
        if '^' in raw:
            x,k=raw.split('^')
            values[key]=_f32(math.copysign(2.0**int(k),float(x)))
        else:
            values[key]=_f32(float(raw))
    sums=[]; steps=[]
    for m in re.finditer(r'(?<![+*/-])(?:\(([a-z])\+([a-z])\)\+([a-z])|([a-z])\+\(([a-z])\+([a-z])\))(?![+*/-])',s):
        a,b,c=m.groups()[:3] if m[1] else (m[5],m[6],m[4])
        if not {a,b,c} <= values.keys(): return
        t=_f32(values[a]+values[b])
        ans=_f32(t+values[c])
        if not math.isfinite(ans):return
        steps.append(f'{a}+{b} 先舍入为 {t:.10g}，再加 {c} 得 {ans:.10g}')
        sums.append(ans)
    if 1<=len(sums)<=2:
        return tuple(sums),'按 binary32 最近偶数逐步舍入。'+'。'.join(steps)+'。'


def _intensity(s):
    if not re.search(r'算术强度|计算强度|arithmetic intensity|operational intensity',s):return
    if not re.search(r'仅读|仅计|只计|仅考虑|只考虑|only|ignoring|ignore|不计|忽略',s):return
    if not re.search(r'读|读取|read|input|load',s):return
    if re.search(r'加上写|还要写|计入写|including write|read and write|读写',s):return
    dims=[tuple(map(int,d)) for d in re.findall(r'(\d{1,6})\s*[×x*]\s*(\d{1,6})',s)]
    if not dims:return
    m,k=dims[0]
    if len(set(dims))==1 and m==k:
        n=m
    elif len(dims)>=2 and k==dims[1][0] and all(d==(m,dims[1][1]) for d in dims[2:]):
        n=dims[1][1]
    else:return
    if not min(m,n,k):return
    steps=re.search(r'(\d+)\s*(?:次乘加|fmas?)',s)
    if steps and int(steps[1])!=k:return
    sizes=set(map(int,re.findall(r'(\d+)\s*(?:字节|[- ]?bytes?\b)',s)))
    sizes.update(int(bits)//8 for bits in re.findall(r'(?:fp|float|binary)(16|32|64)',s))
    if len(sizes)!=1:return
    size=sizes.pop()
    op=re.search(r'(?<![\d.])([12])\s*flops?\b',s)
    if not op or not size:return
    work=m*n*k*int(op[1])
    traffic=(m*k+k*n)*size
    return (work/traffic,),f'乘加工作量 {m}×{n}×{k}×{op[1]}={work} FLOP。A、B 各读一次，共 ({m}×{k}+{k}×{n})×{size}={traffic} B，强度 {work/traffic:.9g} FLOP/B。'


def _link(s,raw):
    coding=re.search(r'(\d{1,4})\s*b?\s*[/或:]\s*(\d{1,4})\s*b',s)
    rate=re.search(r'(\d+(?:\.\d+)?)\s*(?:gbit/s|gb/s|gbps|gt/s)',s)
    if not coding or not rate or not re.search(r'编码|encoding|coding',s):return
    if re.search(r'GiB|\d\s*GB/s|\d\s*GBps|额外开销|%|另扣',raw):return
    words='one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen'.split()
    lane=re.search(r'(\d{1,3}|\b' + r'|\b'.join(words)+r')\s*[- ]?\s*(?:条|个)?\s*(?:lanes?\b|通道)',s)
    if not lane:lane=re.search(r'\bx(\d{1,3})\b',s)
    if not lane or not re.search(r'每条|每个通道|每通道|每lane|per[- ]lane|each lane|each of|单通道',s):return
    count=int(lane[1]) if lane[1].isdigit() else words.index(lane[1])+1
    a,b=map(int,coding.groups())
    if not (0<a<b and count and float(rate[1])>0):return
    directions=1 if re.search(r'单向|单方向|one[- ]way|one direction|single direction',s) else 2 if re.search(r'双向合计|双向总|both directions combined|aggregate bidirectional',s) else 0
    if not directions: return
    units=re.findall(r'GB/s|GBps|Gbps|Gbit/s|Gb/s',raw)
    if not units:return
    byte=units[-1] in ('GB/s','GBps')
    val=count*float(rate[1])*a/b*directions/(8 if byte else 1)
    return (val,),f'{count} 条通道，每条 {rate[1]} Gbit/s，有效编码比例 {a}/{b}。计 {directions} 个方向，{count}×{rate[1]}×{a}/{b}×{directions}'+('÷8' if byte else '')+f'={val:.9g} {units[-1]}。'


def solve(stem,opts):
    if not 1<len(opts)<=10 or len(stem)>6000:return
    raw=unicodedata.normalize('NFKC',stem).replace('−','-')
    s=' '.join(raw.casefold().split())
    if re.search(r'错误的是|不正确|不符合|which is false|which is not',s):return
    try:
        result=_addition(s) or _fields(s) or _intensity(s) or _link(s,raw)
        if not result:return
        target,reason=result
        hits=[]
        for text,label in opts.items():
            text=unicodedata.normalize('NFKC',text).strip().replace('−','-')
            text=re.sub(r'\s*(?:FLOPs?\s*/\s*(?:B|byte)|GB/s|GBps|Gbit/s|Gb/s|Gbps|位|bits?)\s*$', '', text, flags=re.I)
            parts=re.split(r'\s*(?:,|、|与|和|及|/|:|\band\b)\s*|\s+',text.strip(' ()[]'), flags=re.I)
            if len(parts)!=len(target) or not all(re.fullmatch(NUM,x,re.I) for x in parts):return
            if all(math.isclose(v,float(x),rel_tol=1e-8,abs_tol=0) for v,x in zip(target,parts)):
                hits.append(label)
        if len(hits)==1:return hits[0],reason
    except (ArithmeticError,ValueError,struct.error):
        return None
