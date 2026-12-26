"""对结构明确的数组、规约和容量选择题独立算值。只解析允许的表达式和参数，遇到歧义不直接选择。"""
from fractions import Fraction as F
from itertools import groupby
from math import prod
import re
from statistics import median

from option_math import number, match, formula
from variants import split_options

SIZE = {'int8':1,'uint8':1,'int16':2,'uint16':2,'float16':2,'fp16':2,'half':2,
        'double':8,'fp64':8,'float64':8,'float':4,'float32':4,'fp32':4,
        'int32':4,'uint32':4,'int64':8,'uint64':8,'bf16':2}
DIGIT = r'[1-9][0-9]{0,8}'
SIGNED = r'[+-]?[0-9]{1,8}(?:\.[0-9]{1,5})?'

def flat(s):
    return re.sub(r'\s+','',s.replace('−','-').lower())

def nums(s):
    if len(s)>500:raise ValueError()
    parts=re.split('[,、]',s)
    if not 1<=len(parts)<=48 or not all(re.fullmatch(SIGNED,p) for p in parts):
        raise ValueError()
    return tuple(F(p) for p in parts)

def single(opts,parse,target,why):
    """所有选项都可读且仅一个值吻合才出结论。"""
    found=[]
    for option,key in opts.items():
        value=parse(flat(option))
        if value is None:return
        if value==target:found.append(key)
    if len(found)==1:return found[0],why

def choose(opts,parse,why):
    matching=[]
    for option,key in opts.items():
        valid=parse(flat(option))
        if valid is None:return
        if valid:matching.append(key)
    if len(matching)>=2:return ''.join(matching),why

def pair(s):
    a,b=re.split(r'、|和|,|与',s)
    return number(a),number(b)

def segment(s,opts,multi):
    if multi or 'reduce_by_key' not in s or '加法' not in s:return
    if re.search('排序|自定义|奇偶|取模|相乘|乘法|按位|初值|先将|降序|升序|非连续|不同于|跨段|逆序|倒序|再合并|再次|重排|分组后|除以|求平均|第二次',s):return
    if not re.search('和值|输出值序列|和序列|各段和',s):return
    pattern=r'(?:keys?|键)(?:=|为)?\[([^\[\]]{1,500})\][,、](?:values?|值)(?:=|为)?\[([^\[\]]{1,500})\]'
    arrays=re.findall(pattern,s)
    if len(arrays)!=1 or s.count('[')!=2:return
    keys,values=map(nums,arrays[0])
    if len(keys)!=len(values):return
    sums=tuple(sum(v for _,v in group) for key,group in groupby(zip(keys,values),lambda p:p[0]))
    def series(o):
        if o.startswith('[') and o.endswith(']'):o=o[1:-1]
        return nums(o)
    desc='reduce_by_key 只合并相邻且等键的元素。按输入顺序逐段求和，得到 ['+', '.join(map(str,sums))+']。'
    return single(opts,series,sums,desc)

def stats(s,opts,multi):
    if multi or not ('总体方差' in s or '中位数' in s):return
    if re.search('样本方差|有偏|无偏|四舍五入|舍入|精度|加权|截断|偏移|标准差|取整|最大|最小|删除|去除|近似',s):return
    values=re.findall(r'\[([^\[\]]{1,500})\]',s)
    if len(values)!=1 or s.count('[')!=1:return
    data=nums(values[0])
    if '总体方差' in s and '中位数' not in s:
        if re.search('更新|变为|替换|预处理|方差的|开方|随机|缩放|归一化|归约前|仅求|先对|每个元素|翻倍|平方根|的倍数|变化|扩大|以外|去掉|移除|乘以|样本数减',s):return
        if s.count('总体方差')>1 or not re.search('最终|总体方差(?:是|为|等于|多少)|分别是多少',s):return
        avg=sum(data)/len(data)
        ss=sum((x-avg)**2 for x in data)
        var=ss/len(data)
        why=f'均值为 {avg}，平方差之和为 {ss}。总体方差用 N 作分母，{ss}/{len(data)} = {var}。'
        if re.search(r'(?:归约结果|平方差之和|平方差和)(?:与|及|和)(?:最终报告值|总体方差)分别',s):
            return single(opts,pair,(ss,var),why)
        if '分别' in s:return
        return match(var,opts,why)
    if '中位数' in s and '前两步' in s and '更新后' in s and len(data)%2:
        expr=rf'([a-z])(?:←|=)\1\+({SIGNED})[×*]\(({SIGNED})-\1\)'
        step=re.findall(expr,s)
        if len(step)!=1 or re.search('初始也|每隔|每两步|交换|只对|部分|仅对|再加|再减|再乘|再除',s):return
        _,rate,goal=step[0]
        med=[]
        for _ in range(2):
            data=tuple(x+F(rate)*(F(goal)-x) for x in data)
            med.append(median(data))
        return single(opts,pair,tuple(med),f'每步先更新、后取中位数。初始值不作第一步。两次中位数为 {med[0]}、{med[1]}。')

def histogram(s,opts,multi):
    if not re.search('直方图|blockhistogram',s):return
    if re.search('忽略零|跳过|非空|溢出时|有的块|加权|可选|部分线程|二维线程|三维线程|修改|改成|改为',s):return
    if multi:
        cub=re.search(r'blockhistogram<[a-z0-9_:]+,(\d+),(\d+),(\d+)>',s)
        if cub:
            if '一维' not in s or s.count('blockhistogram')!=1:return
            t,k,b=map(int,cub.groups())
        else:
            params=[re.findall(k+r'=(\d+)(?![\d.+*/-])',s) for k in ('block_size','items_per_thread','num_bins')]
            if any(len(v)!=1 for v in params):return
            t,k,b=(int(v[0]) for v in params)
        if not (0<t<=1024 and 0<k<=4096 and 0<b<=10**7):return
        rules=((r'(?:该块共处理|每块汇总|每块处理)(\d+)个(?:输入)?样本',t*k),
               (r'每个线程(?:贡献|要提供|提供|处理)(\d+)个(?:输入)?(?:样本|bin编号)',k),
               (r'(?:输出包含|每块的直方图(?:必须)?有)(\d+)个(?:不同)?桶(?:的计数)?',b))
        def test(opt):
            for p,want in rules:
                if x:=re.fullmatch(p,opt):return int(x[1])==want
            if x:=re.fullmatch(r'有效桶号为(\d+)(?:到|至)(\d+)',opt):return (int(x[1]),int(x[2]))==(0,b-1)
        return choose(opts,test,f'每线程 {k} 个输入，{t} 个线程共处理 {t*k} 个。桶数是 {b}，合法编号为 0 到 {b-1}。')
    chunks=re.search(rf'每块(?:处理|统计)({DIGIT})个样本',s)
    bins=re.search(rf'(?:固定|设置|共)({DIGIT})个(?:桶|bin)',s)
    if chunks and bins and re.search('每块对每个全局(?:桶|bin)只(?:合并|更新)一次',s) and '逐样本' in s:
        if not re.search('包括零值|包含零值|含零值|无条件',s) or not re.search('合并后全局原子加次数为原来的|合并后与合并前之比',s):return
        n,b=int(chunks[1]),int(bins[1])
        return match(F(b,n),opts,f'每块原本全局更新 {n} 次，合并后为 {b} 次。块数相同，比值为 {b}/{n} = {F(b,n)}。')

def indexing(s,opts,multi):
    if multi:return
    if re.search('偏移|倒序|翻转后|填充|切片|逆序|循环移位|padding|pitch|跨距|倒数|右移|左移|列主序|stride|转置|从1开始|非零基',s):return
    if 'mdspan' in s and '行主序' in s and '连续' in s and '(row,col)' in s:
        obj=re.search(r'mdspan([a-z]\w*)\(\w+,(?:height|rows|h),(?:width|cols|w)\)',s)
        if not obj or 'layout_left' in s or 'layout_stride' in s:return
        name=re.escape(obj[1])
        ix=re.search('线性下标([a-z]+)',s)
        if not ix:return
        idx=ix[1]
        axis=name+r'\.(?:extent\([01]\)|size\(\))'
        def decode(opt):
            x=re.fullmatch(rf'row={idx}([/%])({axis})[,、]col={idx}([/%])({axis})',opt)
            if x:return x.groups()
        width=obj[1]+'.extent(1)'
        return single(opts,decode,('/',width,'%',width),f'行主序下列数为 {width}。对线性下标整除列数得到行，取余得到列。')
    if '上下镜像' in s and '同一列' in s and re.search(r'从0开始|零基',s) and 'h行' in s and '行r' in s:
        if re.search('轴|中心以外|对角|周期|环绕|不含边缘|跳过|[0-9]{2,}',s):return
        variants={flat(o).replace('h','n').replace('r','m'):key for o,key in opts.items()}
        if len(opts)!=len(variants) or any(re.search(r'[^hr0-9+*/().\-]',flat(o)) for o in opts):return
        return formula('n-1-m',variants,'H 行按 0 到 H−1 编号。上下镜像的两个行下标之和为 H−1，所以另一行为 H−1−r。')
    if '行主序' in s and 'reduce_by_key' in s and '非负' in s and '下标i' in s and '逐行相同' in s:
        w=re.search(rf'每行宽({DIGIT})(?!\d)',s)
        if not w or int(w[1])<=1 or '从1' in s:return
        width=int(w[1])
        def key(opt):
            m=re.fullmatch(r'(?:i|\(i\+(\d+)\))([/%*])([1-9]\d*)(?:做整数除法)?',opt)
            if m:return int(m[1] or 0),m[2],int(m[3])
        return single(opts,key,(0,'/',width),f'每行的 {width} 个相邻元素共享一个行键，整数商 i / {width} 在一行中不变且恰在行尾后加一。')

def traffic(s,opts,multi):
    if multi or not re.search('流量|总字节数',s):return
    if re.search('广播|原地|复用|换算带宽|稀疏|压缩|重复|缓存|对齐后|读两|写两|读两遍|额外|乘加|累加|偏移',s):return
    dims=re.findall(r'形状(?:为)?\[([\d,]{1,65})\](?:的)?([a-z]+\d*)张量',s)
    if len(dims)!=1 or dims[0][1] not in SIZE:return
    shape=tuple(map(int,dims[0][0].split(',')))
    if not 1<=len(shape)<=6 or min(shape)<1 or max(shape)>10**7:return
    label=re.search('输入([a-z])[,、]([a-z])(?:和|与)输出([a-z])均',s)
    if not label or len(set(label.groups()))<3:return
    a,b,c=label.groups()
    if not re.search(rf'{a}[、,]{b}各读(?:1|一)(?:遍|次),{c}写(?:1|一)(?:遍|次)',s):return
    unit=re.search('(?:多少|单位为)(kib|mib|字节|b)',s)
    if not unit:return
    n=prod(shape);size=SIZE[dims[0][1]]
    units={'b':1,'字节':1,'kib':1024,'mib':1024**2}
    want=n*size*3
    def convert(o):
        p=re.fullmatch(r'(\d+(?:\.\d+)?)(kib|mib|b|字节)?',o)
        if p:return number(p[1])*units[p[2] or unit[1]]
    return single(opts,convert,want,f'共 {n} 个元素，每个 {size} B，两读一写。有效流量 = {n}×{size}×3 = {want} B，即 {F(want,1024)} KiB。')

def tiles(s,opts,multi):
    """只计算给出每轮公式、整除且使用同一元素类型的等长分片。"""
    if 'blocklength/tilenum/buffer_num' not in s:return
    if re.search(r'非整除|尾块|不等|奇数|对齐|padding|头尾|稀疏|跨步|不同长度|余数',s):return
    values={}
    for name in ('blocklength','totallength','blockdim','tilenum','buffer_num'):
        hits=re.findall(rf'{name}=({DIGIT})(?=[,、。;]|$)',s)
        if len(hits)>1:return
        if hits:values[name]=int(hits[0])
    if not {'tilenum','buffer_num'}<=values.keys():return
    if 'blocklength' in values:
        n=values['blocklength']
        if 'totallength' in values or 'blockdim' in values:return
    elif {'totallength','blockdim'}<=values.keys():
        if values['totallength']%values['blockdim']:return
        n=values['totallength']//values['blockdim']
    else:return
    steps=values['tilenum']*values['buffer_num']
    if n%steps:return
    count=n//steps
    why=f"每核 {n} 个元素，执行 {values['tilenum']}×{values['buffer_num']} = {steps} 轮，每轮 {count} 个。"
    if not multi:
        if not re.search(r'每轮处理几个元素,共执行几轮|每轮元素数和轮数',s):return
        def per_turn(o):
            m=re.fullmatch(r'(\d+)个元素[,、](\d+)轮',o)
            if m:return tuple(map(int,m.groups()))
        return single(opts,per_turn,(count,steps),why)
    dtype=re.search(r'/buffer_num个([a-z]+\d*)(?:[,。;]|$)',s)
    if not dtype or dtype[1] not in SIZE:return
    size=count*SIZE[dtype[1]]
    numbers={'一':1,'二':2,'两':2,'三':3,'四':4}
    def amount(value):
        return numbers[value] if value in numbers else int(value)
    def valid(o):
        if m:=re.fullmatch(r'每轮(?:处理)?(\d+)个元素',o):return int(m[1])==count
        if m:=re.fullmatch(r'(?:循环)?共(\d+)轮',o):return int(m[1])==steps
        if m:=re.fullmatch(r'每个输入队列的单个缓冲块至少容纳(\d+)字节的有效数据',o):
            if int(m[1])<size:return
            return int(m[1])==size
        if m:=re.fullmatch(r'([一二两三四]|\d+)个输入队列每个都分配([一二两三四]|\d+)个块,只需合计(\d+)字节有效容量',o):
            need=amount(m[1])*amount(m[2])*size
            if int(m[3])>need:return
            return int(m[3])==need
    return choose(opts,valid,why+f'单块有效数据为 {count}×{SIZE[dtype[1]]} = {size} B，多个队列要乘以队列数和每队块数。')

def datacopy(stem,opts):
    """保留函数和参数大小写，排除字节偏移、结构体重载和未对齐的连续拷贝。"""
    if not re.search(r'Ascend\s*C',stem) or not re.search('基础连续拷贝|连续元素拷贝',stem):return
    if re.search(r'字节偏移|起始偏移|跨距|步长|多段|尾部|不对齐|补齐|重叠',stem):return
    src=re.search(rf'将\s*({DIGIT})\s*个\s*([A-Za-z]+\d*)\s*从\s*([A-Za-z_]\w*?)\s*的元素偏移\s*(\d{{1,9}})\s*(?:搬到|拷到|复制到)\s*([a-zA-Z_][a-zA-Z_0-9]*)\s*[,。]',stem)
    if not src or src[2].lower() not in SIZE or src[3]==src[5]:return
    size=SIZE[src[2].lower()]
    count,offset=int(src[1]),int(src[4])
    if count*size%32 or offset*size%32:return
    def tensor(name,index):
        return name,int(index or 0)
    arg=r'([a-zA-Z_][a-zA-Z0-9_]*)(?:\[(\d+)\])?'
    want=tensor(src[5],0),tensor(src[3],offset),count
    found=[]
    for option,letter in opts.items():
        m=re.fullmatch(rf'DataCopy\({arg},{arg},(\d+)\);?',re.sub(r'\s+','',option))
        if not m:return
        if (tensor(m[1],m[2]),tensor(m[3],m[4]),int(m[5]))==want:found.append(letter)
    if len(found)==1:
        return found[0],f'连续张量拷贝为 DataCopy(目标, 源, 元素数)。目标 {src[5]}，源 {src[3]}[{offset}]，计数 {count}；下标和数量都按元素计算。'

def api(s,opts,multi):
    if multi:return
    if 'aclrtmemcpy' in s and re.search('destmax[,、]count和kind',s) and '完整目标容量' in s:
        if any('ACL_MEMCPY_' not in opt for opt in opts):return
        spec=re.search(rf'(host|device)(?:的)?({DIGIT})个([a-z]+\d*)元素(?:需要|全部)?(?:复制|拷贝)到(?:一个)?(?:已分配的|容量为)?({DIGIT})字节(host|device)缓冲',s)
        if not spec or spec[1]==spec[5] or spec[3] not in SIZE:return
        if re.search('截取|只复制|连续两|偏移|分批|改变|异步|源容量|压缩|忽略一|仅复制|剩余',s):return
        count=int(spec[2])*SIZE[spec[3]]
        cap=int(spec[4])
        if count>cap:return
        kind=f'acl_memcpy_{spec[1]}_to_{spec[5]}'
        def unpack(o):
            m=re.fullmatch(r'(\d+)[、,](\d+)[、,](acl_memcpy_\w+)',o)
            if m:return int(m[1]),int(m[2]),m[3]
        return single(opts,unpack,(cap,count,kind),f'目标容量 destMax = {cap} B。实际复制 count = {spec[2]}×{SIZE[spec[3]]} = {count} B。方向为 {kind.upper()}。')
    if '依次' in s and '释放' in s and re.search('分别通过|分别调用|依次用|依次调用',s):
        funcs={'aclrtmallochost':'aclrtFreeHost','aclrtmalloc':'aclrtFree',
               'acldvppmalloc':'acldvppFree','cudamallochost':'cudaFreeHost',
               'cudahostalloc':'cudaFreeHost','cudamalloc':'cudaFree','cudamallocmanaged':'cudaFree'}
        calls=re.findall(r'(?:aclrt|acldvpp|cuda)[a-z]+',s)
        if len(calls)!=2 or any(c not in funcs for c in calls) or '相反' in s or '逆序' in s:return
        order=tuple(funcs[c] for c in calls)
        def unpack(o):
            m=re.fullmatch(r'([a-z]+)(?:、|,|和|与)([a-z]+)',o)
            if m:return m.groups()
        hits=[letter for o,letter in opts.items() if tuple(re.split('[、,和与]',o.replace(' ','')))==order]
        if len(hits)!=1 or not all(unpack(flat(o)) for o in opts):return
        return hits[0],'按分配顺序对应释放函数，依次为 '+'、'.join(order)+'。'

def solve(q):
    if len(q)>1800 or not re.match(r'^\s*(?:【|\[)?(?:单选|多选)',q):return
    if re.search(r'[⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]',q):return
    split=split_options(q)
    if not split:return
    stem,opts=split
    if re.search(r'不正确|不成立|不符合|错误|不合理|例外|不是|反例|不安全|改为|改用|假如|忽略上述|不应该|不应|不可以|不含|改动|改变|except|incorrect|false|\bnot\b',stem,re.I):return
    if any(len(o)>180 for o in opts) or len({flat(o) for o in opts})!=len(opts):return
    multi=bool(re.match(r'^\s*(?:【|\[)?多选',q))
    if not multi and 'DataCopy' in q:
        result=datacopy(stem,opts)
        if result:return '答案：'+result[0]+'\n'+result[1]
    s=flat(stem)
    for f in (segment,stats,histogram,indexing,traffic,tiles,api):
        try:
            result=f(s,opts,multi)
        except (ValueError,ArithmeticError,RecursionError):
            continue
        if result:
            answer,why=result
            if set(answer)<=set(opts.values()) and multi==(len(answer)>1):
                return f'答案：{answer}\n{why}'
