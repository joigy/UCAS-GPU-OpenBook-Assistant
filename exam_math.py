"""选择题的补充核对。只读题设和选项。公式适用条件不明或选项不唯一时交回模型。"""
import re
from fractions import Fraction as F
from variants import split_options
from option_math import match,formula

def ceildiv(n,d):
    return (n+d-1)//d

def mixed(flags,width):
    """按块线性线程序枚举。一个 warp 至少需要一真一假才发生分歧。"""
    return sum(any(flags[p:p+width]) and not all(flags[p:p+width]) for p in range(0,len(flags),width))

def rectangle(w,h,bx,by,warp=32):
    if not (1<=w<=10**8 and 1<=h<=10**8 and bx>0 and by>0 and bx*by<=1024 and 1<=warp<=64):
        raise ValueError()
    def bands(n,b):
        q,r=divmod(n,b)
        if q:yield b,q
        if r:yield r,1
    partial=0
    for x,nx in bands(w,bx):
        for y,ny in bands(h,by):
            if x==bx and y==by:continue
            flags=[i%bx<x and i//bx<y for i in range(bx*by)]
            partial+=nx*ny*mixed(flags,warp)
    cols,rows=ceildiv(w,bx),ceildiv(h,by)
    return cols,rows,cols*rows*ceildiv(bx*by,warp),partial

def picture(s,opts):
    if not ('row=blockidx.y*blockdim.y+threadidx.y;' in s and
            'col=blockidx.x*blockdim.x+threadidx.x;' in s):return
    if s.count('if(')!=1 or re.search(r'blockdim.z|threadidx.z|gridstride|另设|改用|改为|instead|withoutboundary',s):return
    pair=r'(\d{1,8})x(\d{1,8})'
    if 'if((row<m)&&(col<n))' in s:
        shape=re.search(r'm(?:=|[’\x27]svalueis)(\d{1,8})(?:,|and)n(?:=|[’\x27]svalueis)(\d{1,8})(?!\d)',s)
        block=re.search('(?:2d|采用)'+pair+'(?:arrayofthreads|的二维线程块)',s)
    elif 'if((row<width)&&(col<width))' in s:
        shape=re.search('on(?:a|an)'+pair+'matrix',s)
        block=re.search('blocksizeof'+pair,s)
        if not shape or shape[1]!=shape[2]:return
    else:return
    if not shape or not block:return
    h,w=map(int,shape.groups())
    bx,by=map(int,block.groups())
    size=re.findall(r'(?:每个warp有|warpsize(?:is|=))(\d{1,3})(?!\d)',s)
    if len(size)>1:return
    warp=int(size[0]) if size else 32
    cols,rows,total,partial=rectangle(w,h,bx,by,warp)
    blocks=cols*rows
    why=f'按覆盖全图的最小网格计算，横向 ⌈{w}/{bx}⌉={cols} 块，纵向 ⌈{h}/{by}⌉={rows} 块，共 {blocks} 块。'
    tail=s.rsplit('}',1)[-1]
    if '线程块数量' in tail:
        return match(blocks,opts,why)
    if '无效线程' in tail:
        idx=re.search(r'blockidx.x=(\d{1,8})[,、]blockidx.y=(\d{1,8})(?![\d.])',tail)
        if not idx:return
        x,y=map(int,idx.groups())
        if x>=cols or y>=rows:return
        nx,ny=min(bx,w-x*bx),min(by,h-y*by)
        unused=bx*by-nx*ny
        return match(unused,opts,why+f'该块覆盖 {nx} 列、{ny} 行有效像素，无效线程 {bx}×{by}−{nx}×{ny}={unused}。')
    if 'simd利用率' in tail and '四舍五入' in tail and '实际处理像素' in tail:
        v=F(w*h*100,blocks*bx*by)
        return match(v,opts,why+f'有效线程占比 {w*h}/{blocks*bx*by}≈{float(v):.3f}%。',percent=True,rounded=True)
    if 'howthreadsinthelastblockaredivided' in tail:
        a=(w-(cols-1)*bx)*(h-(rows-1)*by)
        b=bx*by-a
        pairs=[]
        for o,l in opts.items():
            if o.lower()=='neither':continue
            m=re.fullmatch(r'(\d+)\s+and\s+(\d+)',o,re.I)
            if not m:return
            if sorted(map(int,m.groups()))==sorted((a,b)):pairs.append(l)
        if len(pairs)==1:return pairs[0],why+f'末块有 {a} 个有效线程和 {b} 个无效线程。'
    why+=f'每块 ⌈{bx*by}/{warp}⌉ 个 warp，共 {total} 个。'
    if re.search('howmanywarpswillbegenerated|总共生成多少个warp',tail) and 'divergen' not in tail:
        return match(total,opts,why)
    if re.search('howmanywarps(?:willhavecontrol|are)divergen|发散的warp有多少',tail):
        why+=f'按 x 最快的顺序检查边缘块，同一 warp 内边界条件有真有假才发散，共 {partial} 个发散。'
        if '未发生分支发散' in tail:
            return match(total-partial,opts,why+f'未发散 {total-partial} 个。')
        return match(partial,opts,why)

def vector(s,opts):
    if not ('vectoraddition' in s and 'eachthreadcalculatesoneoutputelement' in s):return
    if re.search('stride|coars|elementsperthread|except|atleast|additional|double|instead|grid(?:has|of)',s):return
    length=re.search(r'vectorlengthis(\d{1,10}),',s)
    size=re.search(r'threadblocksizeis(\d{1,4})threads',s)
    if not length or not size:return
    n,b=int(length[1]),int(size[1])
    if not (0<n and 1<=b<=1024):return
    k=ceildiv(n,b)
    why=f'一线程一个元素，最少 ⌈{n}/{b}⌉={k} 块，启动 {k*b} 个线程。'
    if 'howmanythreadswillbeinthegrid' in s:
        return match(k*b,opts,why)
    if 'howmanywarps' in s and 'divergenceduetotheboundarycheck' in s:
        w=re.search(r'warpsize(?:is|=)(\d{1,3})(?!\d)',s)
        if 'warpsize' in s and not w:return
        width=int(w[1]) if w else 32
        if not 1<=width<=64:return
        valid=n-(k-1)*b
        count=mixed([i<valid for i in range(b)],width)
        return match(count,opts,why+f'末块有 {valid} 个有效线程。每 {width} 线程分组，{count} 个 warp 同时有有效和越界的线程。')

def resources(s,opts):
    budget=re.search(r'upto(\d{1,6})threadsandupto(\d{1,5})threadblocks',s)
    if budget and re.search(r'(largest|most)numberofthreads',s) and 'sm' in s:
        if re.search('register|shared|warp|limitperblock|threadsperblock|cooperative',s):return
        cap,maxb=map(int,budget.groups())
        if min(cap,maxb)<1:return
        result={}
        for o,l in opts.items():
            p=re.fullmatch(r'(\d{1,4})threads?perblock',o.lower().replace(',','').replace(' ',''))
            if not p or not 1<=int(p[1])<=1024 or int(p[1])%32:return
            t=int(p[1])
            result[l]=min(cap//t,maxb)*t
        best=max(result.values())
        hits=[l for l,v in result.items() if best==v]
        if len(hits)==1 and best:
            return hits[0],f'仅考虑给定上限，每块 t 个线程时驻留线程数为 t×min(⌊{cap}/t⌋,{maxb})。'+ '，'.join(k+' 为 '+str(v) for k,v in result.items())+'。'
    cfg=re.search(r'two(\d{1,7})x(\d{1,7})matrices',s)
    per=re.search(r'upto(\d{1,4})threadsperblock',s)
    if not (cfg and per and cfg[1]==cfg[2] and 'tiledmatrixmultiplication' in s and 'configurationparametersarepossible' in s):return
    if re.search('multipleoutputs|coars|register|shared|padding|boundary',s):return
    side,limit=int(cfg[1]),int(per[1])
    if not side or not 0<limit<=1024:return
    hits=[]
    for o,l in opts.items():
        shape=r'\((\d{1,7})(?:\.0)?,(\d{1,7})(?:\.0)?,1(?:\.0)?\);'
        parsed=re.fullmatch('dim3dimgrid'+shape+'dim3dimblock'+shape,re.sub(r'\s+','',o.lower()))
        if not parsed:return
        x,y,bx,by=map(int,parsed.groups())
        if min(x,y,bx,by)<1:return
        if x*bx==y*by==side and bx*by<=limit:hits.append(l)
    if len(hits)==1:
        return hits[0],f'按每线程一项、网格恰好覆盖 {side}×{side} 输出，每块横纵维度之积须 ≤{limit}。每 SM 的驻留块上限不限制总网格大小。'

def reduction(s,opts):
    spec=re.search(r'(simple|improved)reductionkernel,iftheblocksizeis(\d{1,4})and(?:the)?warpsizeis(\d{1,3}),',s)
    step=re.search(r'divergenceduringthe(\d{1,2})(?:st|nd|rd|th)iteration',s)
    if not spec or not step or re.search(r'tid|stride|unroll|starting|startfrom|offset|switch|instead',s):return
    b,w,k=int(spec[2]),int(spec[3]),int(step[1])
    if not (0<w<=64 and 1<b<=1024 and b&(b-1)==0 and 1<=k<b.bit_length()):return
    if spec[1]=='simple':
        flags=[i%(1<<k)==0 for i in range(b)]
        test=f'交错归约 tid % {1<<k} == 0'
    else:
        flags=[i<b>>k for i in range(b)]
        test=f'连续折半归约 tid < {b>>k}'
    count=mixed(flags,w)
    return match(count,opts,f'按课内{test}，第 {k} 轮每 {w} 线程分一组。组内条件同时有真有假才分歧，共 {count} 组。')


def one_dim(s,opts):
    if not re.search('1dconvolution|一维卷积|卷积',s):return
    if re.search('stride|dilat|膨胀|步长|环绕|镜像|reflect|periodic|逆序|reverse|(?<!不)翻转|flip|忽略|跳过|不计|不包含',s):return
    items=re.findall(r'([nm])=\{(-?\d{1,6}(?:,-?\d{1,6}){0,120})\}',s)
    if len(items)==2 and [k for k,v in items]==['n','m']:
        a,b=[list(map(int,v.split(','))) for k,v in items]
        n,m=len(a),len(b)
        if m%2==0 or n<m:return
        phrase=re.split(r'[。?]',s.rstrip('。?'))[-1]
        mode=re.search(r'(有效|同尺寸|完全)卷积',phrase)
        if mode:
            if not ('不翻转' in s and ('零填充' in s or '补零' in s or mode[1]=='有效')):return
            pad={'有效':0,'同尺寸':m//2,'完全':m-1}[mode[1]]
        elif re.fullmatch(r'considerperforminga1dconvolutiononarrayn=\{[-\d,]+\}withmaskm=\{[-\d,]+\}\.whatistheresultingp\[\d+\]\?',s):
            pad=m//2
        else:return
        length=n+2*pad-m+1
        why=f'按题设或课内默认约定，掩码不翻转、步长 1，左右各补 {pad} 个零。'
        index=re.findall(r'p\[(\d{1,4})\]',phrase)
        if len(index)==1 and m<=21:
            p=int(index[0])
            if p>=length:return
            x=[a[i] if 0<=i<n else 0 for i in range(p-pad,p-pad+m)]
            v=sum(u*t for u,t in zip(x,b))
            dot=' + '.join(f'{u}×{t}' for u,t in zip(x,b))
            return match(v,opts,why+f'P[{p}] = {dot} = {v}。')
        if '共需填充' in phrase and 'halo' in phrase:
            return match(2*pad,opts,why+f'两侧共 {2*pad} 个单元。')
        why+=f'输出长度 {n}+2×{pad}−{m}+1={length}。'
        if 'p的尺寸' in phrase or 'p的长度' in phrase:return match(length,opts,why)
        if '多少次乘法' in phrase:
            return match(length*m,opts,why+f'按计入补零位置乘法的稠密实现，乘法次数 {length}×{m}={length*m}。')
    mask=re.fullmatch(r'whatdoyouthinkthe1dconvolutionmask\[([01]{3,11})\]aredoing\?',s)
    if mask and len(mask[1])%2==1 and mask[1].count('1')==1:
        d=mask[1].index('1')-len(mask[1])//2
        if abs(d)>1:return
        key=['Repeat the value','Shift left','Shift right'][0 if d==0 else 1 if d>0 else 2]
        if key in opts and len(set(x.lower() for x in opts))==len(opts):
            return opts[key],f'按课内不翻转约定，P[i] 取 N[i{d:+}]。'+{0:'原位置不变。',1:'右侧输入写到左邻位置，信号左移。',-1:'左侧输入写到右邻位置，信号右移。'}[d]

def convolution(s,opts):
    dim=re.search(r'([123])dconvolution',s)
    if not dim or re.search(r'stride|dilat|nottreated|validmode|fullmode|nonzero|periodic|3dtile|multiplechannel|channels|non-square',s):return
    d=int(dim[1])
    tile=re.search(r'outputtileisa(?:square|cube)with(\d{1,4})elements?oneachside',s)
    mask=re.search(r'maskisa(?:square|cube)with(\d{1,4})elements?oneachside',s)
    if 'tiled' in s:
        if 'cube' in s and d!=3 or 'square' in s and d!=2:return
        if tile and mask:
            t,k=int(tile[1]),int(mask[1])
            if not (t and k):return
            i=t+k-1
            why=f'单位步长、无膨胀，每维输入边长 {t}+{k}−1={i}，共有 {i}^{d}={i**d} 个输入元素。'
            if 'howmanyelementsareineachinputtile' in s:
                return match(i**d,opts,why)
            if 'averagenumberoftimes' in s and 'fromthesharedmemory' in s and 'donotinvolveanyghost' in s:
                avg=F((t*k)**d,i**d)
                why+=f'总访问量 {t}^{d}×{k}^{d}，除以输入元素数得到 {float(avg):.4g} 次。'
                return match(avg,opts,why,rounded=True)
        if mask and 'trend' in s and 'averagenumberoftimes' in s and 'functionoftheinputtilewidth' in s:
            k=int(mask[1])
            if k<=1:return
            hits=[]
            for o,l in opts.items():
                change=re.fullmatch(r'(increases|decreases) with the width of (?:the )?tile size with a limit of (\d+)',o,re.I)
                if not change:return
                if change[1].lower()=='increases' and int(change[2])==k**d:hits.append(l)
            if len(hits)==1:return hits[0],f'设输入边长 W，平均读取次数为 [{k}×(W−{k-1})/W]^{d}，随 W 增大趋向 {k**d}。'
        small=re.fullmatch(r'inatiled2dconvolutionwith(\d{1,4})x(\d{1,4})outputtilesand(\d{1,3})x(\d{1,3})mask,howmanywarpsineachthreadblockwillhavecontroldivergence\?',s)
        if small:
            x,y,k,l=map(int,small.groups())
            if not (x==y and k==l and k%2 and x>0):return
            w=x+k-1
            if w*w>1024:return
            count=mixed([p%w<x and p//w<y for p in range(w*w)],32)
            return match(count,opts,f'假设按课内输入分块法，{w}×{w} 线程装入一个输入块，左上 {x}×{y} 线程计算输出。按 x 优先分组，计算条件有真有假的 warp 共 {count} 个。')
        return
    if d not in (1,2) or not re.search('ofsizen(?:xn)?witha(?:square)?maskm?ofsizem',s) or re.search('except|valid|full|paddingof|without|instead|excluded',s):return
    if 'howmanyhalocellsarethereintotal' in s:
        target='m-1' if d==1 else '(n+m-1)*(n+m-1)-n*n'
        return formula(target,opts,f'按同尺寸卷积，含两侧 halo 的边长为 n+m−1，补齐后减原有单元数，得到 ({target})。')
    if 'halocellsaretreatedasmultiplications(by0)' in s:
        return formula('n*m' if d==1 else 'n*n*m*m',opts,f'一共有 n^{d} 个输出，每个输出计入补零的 m^{d} 次乘法。')
    if d==1 and 'averagenumberoftimes' in s and 'includingthehaloelements' in s and 'fromthesharedmemory' in s:
        return formula('n*m/(n+m-1)',opts,'按同尺寸卷积，n 个输出各读 m 次，含 halo 的 n+m−1 个输入平均被读 n×m/(n+m−1) 次。')
    if d==1 and s.endswith('withtheresultarrayp:whatisthesizeofp?'):
        return formula('n',opts,'按本课基础卷积的默认同尺寸、步长 1 约定，输出与输入等长，长度 n。若改用有效卷积则为 n−m+1。')

def matmul(s,opts):
    tile=re.search(r'usea(\d{1,3})x(\d{1,3})tile,',s)
    if tile and tile[1]==tile[2] and 'tiledmatrix-matrixmultiplication' in s and 'bandwidthusageforinputmatrices' in s:
        size=int(tile[1])
        if not 1<=size<=32 or not all(o.endswith(' of the original usage') for o in opts):return
        terms={o.removesuffix(' of the original usage'):l for o,l in opts.items()}
        return match(F(1,size),terms,f'按方形整块的理想复用计算，每个输入元素供 {size} 个输出线程使用，两矩阵的输入流量各降至原来的 1/{size}。')
    case=re.search(r'use(\d{1,3})x(\d{1,3})tilestoprocesssquarematricesof(\d{1,7})x(\d{1,7})',s)
    if case and 'tiledmatrixmultiplication' in s and 'maximalnumberofwarps' in s and 'loadingatiles' in s:
        t,y,w,h=map(int,case.groups())
        if not (t==y and w==h and w>=t and 0<t<=32) or re.search(r'warpsize|transpose|padding|different|vectoriz',s):return
        r=w%t or t
        values=[mixed([i%t<cols and i//t<rows for i in range(t*t)],32) for rows in (t,r) for cols in (t,r)]
        v=max(values)
        return match(v,opts,f'按行主序 A、每线程装入一个元素，每块 {t}×{t} 线程，末片有效列数 {r}。枚举整块与边缘块，按 32 线程分组，最多 {v} 个 warp 的加载条件不一致。')

def triton(s,opts):
    if 'triton' not in s or 'tl.arange(0,block_size)' not in s:return
    if re.search(r'(?:改变|改为|instead|except|n_rows=\d+)',s):return
    if 'block_size=triton.next_power_of_2(n_cols)' in s and 'returny' in s:
        tail=s.rsplit('returny',1)[-1]
        if 'block_size' in tail or 'next_power_of_2' in tail:
            size=re.search(r'n_cols(?:isn_elements)?=(\d{1,6})(?![\d.+*/-])',tail)
            if not size or not 0<int(size[1])<=65536:return
            width=int(size[1])
            block=1<<(width-1).bit_length()
            if 'suitablevaluesforblock_size' in tail or ('next_power_of_2' in tail and '返回' in tail):
                return match(block,opts,f'代码令 BLOCK_SIZE 等于不小于列数 {width} 的最小 2 的幂，即 {block}。用掩码屏蔽多出的 {block-width} 个位置。')
        sms=re.search(r'(\d{1,5})sm,',s)
        resident=re.search(r'每个sm能驻留(\d{1,3})块',tail)
        if sms and resident and '算力饱和' in tail and 'num_programs=min(num_sm*occupancy,n_rows)' in s:
            n,r=int(sms[1]),int(resident[1])
            if n*r and r<=64:
                return match(n*r,opts,f'按有足够多行、所有 SM 同时满驻留的题设，{n} 个 SM × 每 SM 驻留 {r} 块 = {n*r} 块。实际 program 数还受行数和资源限制。')
        warps=re.search(r'(\d{1,4})warps/sm',s)
        cap=re.search(r'(\d{1,4})blocks/sm',s)
        nw=re.search(r'num_warpsis(?:setas|setto)(\d{1,3}),',tail)
        if nw and cap and warps and 'possiblemaximumnumberofblocks' in tail and 'maxnreg' not in s and not re.search(r'n_regs=\d|size_smem=\d',s):
            w,b,t=int(warps[1]),int(cap[1]),int(nw[1])
            if min(w,b,t)>0 and t<=w:
                lim=min(w//t,b)
                return match(lim,opts,f'只求给定硬件约束的理论上限。每个 program 使用 {t} 个 warp，最多 min(⌊{w}/{t}⌋,{b})={lim} 块/SM。实际驻留还可能受寄存器和共享内存限制。')

def check(q):
    if not re.match(r'^\s*[【\[]?单选',q) or re.search(r'[⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]',q):return
    parsed=split_options(re.sub(r'(?i)(\n[B-E][.)、]\s*)none of (?:the )?above\s*$',r'\1Neither',q))
    if not parsed:return
    stem,opts=parsed
    if re.search(r'不正确|错误|不成立|不符合|例外|无关|except|incorrect|which.*\bnot\b|which.*false',stem,re.I):return
    s=re.sub(r'\s+','',stem.lower().replace('×','x').replace('−','-'))
    s=re.sub(r'(?<=\d),(?=\d{3}(?!\d))','',s) if '{' not in s else s
    for fn in (picture,resources,vector,reduction,one_dim,convolution,matmul,triton):
        try:
            result=fn(s,opts)
        except (ValueError,ArithmeticError,RecursionError):
            continue
        if result:
            label,reason=result
            if label in opts.values():
                return f'答案：{label}\n{reason}'
