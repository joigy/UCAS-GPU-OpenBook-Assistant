"""可确定的 CUDA 资源与流水线题。只在题设充分且唯一匹配时返回答案。"""
import re
import unicodedata
from fractions import Fraction as F

D = r'(\d{1,10})'
NUM = r'(\d{1,10}(?:\.\d{1,10})?)'
TIME = {'ms':1,'毫秒':1,'s':1000,'秒':1000,'us':F(1,1000),'μs':F(1,1000),'微秒':F(1,1000)}
UNIT = '('+'|'.join(TIME)+')'


def clean(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC',s).lower().replace('×','x'))


def number(s,*patterns,default=None):
    for p in patterns:
        m = re.search(p,s)
        if m:
            return int(m[1])
    if default is None:
        raise ValueError
    return default


def ceildiv(x,y):
    return (x+y-1)//y


def warp(s):
    return number(s,r'warp(?:大小|宽度|size|has|contains|包含|为|of|is)*(?:为|是|=|:)?'+D,
                  D+r'(?:个)?(?:线程|threads?|lanes?)(?:/|per|组成(?:一个)?)warp',default=32)


def memory(s):
    m = re.search(D+r'(kib|kb|b|字节)(?:的)?(?:共享内存|sharedmemory|smem)',s)
    if not m:
        return None
    return int(m[1])*(1024 if m[2].startswith('k') else 1)


def occupancy(s):
    parts = re.split(r'每(?:个)?(?:线程)?块|each(?:thread)?block|perblock',s,maxsplit=1)
    if len(parts)!=2 or (re.search('分配粒度|allocationgranularity',s) and not re.search('忽略.{0,8}粒度|ignore.{0,12}granularity',s)):
        return
    sm,block = parts
    w = warp(s)
    cap = number(sm,D+r'(?:个)?(?:线程(?!块)|threads?(?!blocks?))')
    t = number(block,D+r'(?:个)?(?:线程(?!块)|threads?(?!blocks?))')
    b = number(sm,D+r'(?:个)?(?:线程块|块|(?:thread)?blocks?)')
    wc = number(sm,D+r'(?:个)?warps?',default=cap//w)
    if not 0<t<=1024 or not min(b,cap,w,wc)>0:
        return
    limits = [b,cap//t,wc//ceildiv(t,w)]
    if re.search(r'共享|shared|smem',block):
        used = memory(block)
        if used is None:
            return
        if used:
            limits.append(memory(sm)//used)
    if re.search(r'寄存器|registers?',block):
        reg = number(sm,D+r'(?:个)?(?:寄存器|registers?)')
        per = number(block,r'(?:每(?:个)?线程|eachthread)(?:使用|占用|需|用|uses|requires)?'+D+r'(?:个)?(?:寄存器|registers?)',
                     D+r'registers?(?:per|/)thread')
        if per:
            limits.append(reg//(t*per))
    resident = min(limits)
    active = resident*ceildiv(t,w)
    return F(active,wc),'ratio',f'每块 ⌈{t}/{w}⌉ 个 warp。各资源允许块数取最小值 min{tuple(limits)}={resident}，占用率 {active}/{wc}。'


def grid(s):
    if 'warp' not in s or re.search(r'不计|不含|忽略|excluding|onlyfull|perblock\?',s):
        return
    w = warp(s)
    def shape(label):
        m = re.search(label+r'(?:大小|维度|size)?(?:为|=|:)?\(?'+D+r'[,x]'+D+r'(?:,1)?\)?',s)
        return (int(m[1]),int(m[2])) if m else None
    block = shape(r'(?:blockdim|block|线程块)')
    if not block:
        block = (number(s,r'blocks?of'+D+r'threads?',
                        r'(?:每(?:个)?(?:线程)?块|eachblock)(?:含有|有|含|包含|为|has|contains)?'+D,
                        D+r'threads?(?:per|/)block'),1)
    bx,by = block
    if not 0<bx*by<=1024 or w<1:
        return
    t = bx*by
    dims = shape(r'(?:griddim|grid|网格)')
    image = shape(r'(?:图像|矩阵|image|数据)')
    if not image:
        m = re.search(D+r'x'+D+r'(?:的)?(?:图像|矩阵|image)',s)
        if m:
            image = tuple(map(int,m.groups()))
    if image:
        nx,ny = image
        calc = ceildiv(nx,bx),ceildiv(ny,by)
        if dims and dims!=calc:
            return
        dims = calc
    if not dims:
        dims = number(s,D+r'(?:个)?(?:线程块|(?:thread)?blocks?)'),1
    gx,gy = dims
    n = gx*gy
    if n<=0:
        return
    if re.search('分歧|分支发散|diverg',s):
        if not image or not re.search('越界|边界|boundary|bounds',s):
            return
        mixed = 0
        for dx,cx in [(bx,nx//bx),(nx%bx,int(nx%bx>0))]:
            for dy,cy in [(by,ny//by),(ny%by,int(ny%by>0))]:
                for start in range(0,t,w):
                    bits = [i%bx<dx and i//bx<dy for i in range(start,min(t,start+w))]
                    if any(bits) and not all(bits):
                        mixed += cx*cy
        return F(mixed),'count',f'按 x 维优先将每块划为 {w} 线程一组，越界与有效线程并存的 warp 共 {mixed} 个。'
    if re.search('不满|未满|howmanypartial',s):
        return F(n if t%w else 0),'count',f'每块 {t} 个线程除以 {w} 余 {t%w}，有余数时每块有一个不满的 warp。'
    if not re.search('总|共|整个|entire|total|distinct|allblocks',s):
        return
    return F(n*ceildiv(t,w)),'count',f'不同块不能拼成一个 warp。{gx}×{gy}×⌈{t}/{w}⌉={n*ceildiv(t,w)}。'


def conv(s):
    if not re.search('比|ratio|复用|reuse',s) or re.search('膨胀|dilat|边界|padding',s):
        return
    k = number(s,r'(?:掩码|卷积核|kernel|mask)(?:的)?(?:宽度?|长度?|大小|width|size)?(?:为|=|:|of)?'+D)
    d = number(s,r'(?:步长|stride)(?:为|=|:|of)?'+D)
    n = number(s,r'(?:连续|相邻)'+D+r'(?:个)?(?:内部|相邻)?输出',D+r'(?:consecutive|adjacent)(?:interior)?outputs?')
    if min(k,d,n)<=0:
        return
    distinct = k+(n-1)*min(d,k)
    return F(k*n,distinct),'ratio',f'朴素读取 {k}×{n} 次，不同输入 {k}+({n}−1)×min({d},{k})={distinct} 个，比值为 {k*n}/{distinct}。'


def pipeline(s):
    if not re.search('完美重叠|完全重叠|充分重叠|overlapperfectly|perfectoverlap|fullyoverlap',s):
        return
    if re.search('不可|不能|无法|cannot|not|稳态|steady',s):
        return
    n = number(s,D+r'(?:个)?(?:独立的?|independent)?(?:chunks?|分块|数据块|任务|批次|批|块)')
    m = re.search(NUM+UNIT+r'?[,、]'+NUM+UNIT+r'?(?:,?and|[,、和及])'+NUM+UNIT,s)
    if not m or not n:
        return
    times = [F(m[i])*TIME[m[i+1] or m[6]] for i in (1,3,5)]
    if min(times)<=0:
        return
    total = sum(times)+(n-1)*max(times)
    return total,'time',f'首块用时 {float(sum(times)):g} ms，后续每块间隔 {float(max(times)):g} ms，共 {float(sum(times)):g}+({n}−1)×{float(max(times)):g}={float(total):g} ms。'


def solve(stem,opts):
    if len(stem)>6000 or len(opts)<2:
        return
    words = 'one two three four five six seven eight nine ten eleven twelve'.split()
    s = clean(re.sub(r'\b('+'|'.join(words)+r')(?=\s+(?:independent\s+)?chunks?\b)',lambda m:str(words.index(m[0])+1),stem.lower()))
    if re.search('错误|不正确|负数|[-−]\\d',s):
        return
    try:
        fn = occupancy if re.search('占用率|occupancy',s) else conv if re.search('一维卷积|1dconv',s) else pipeline if re.search('流水|pipeline|chunks',s) else grid
        result = fn(s)
        if not result:
            return
        value,kind,explanation = result
        hits = []
        for option,letter in opts.items():
            m = re.fullmatch(NUM+r'(?:[/：:]'+NUM+r')?(%|个|warps?|ms|毫秒|s|秒|μs|us|微秒|倍)?',clean(option))
            if not m:
                return
            u = m[3]
            actual = F(m[1])/F(m[2] or '1')
            if kind=='time':
                if u not in TIME: return
                actual *= TIME[u]
            elif kind=='ratio' and u=='%':
                actual /= 100
            elif u in TIME or u=='%':
                return
            if actual==value or (kind=='ratio' and '.' in m[1] and not m[2] and abs(actual-value)<=F(1,2*10**len(m[1].split('.')[1]))/(100 if u=='%' else 1)):
                hits.append(letter)
        if len(hits)==1:
            return hits[0],explanation
    except (TypeError,ValueError,ZeroDivisionError):
        return
