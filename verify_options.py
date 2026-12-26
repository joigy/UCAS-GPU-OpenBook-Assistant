"""核对给出明确单位或地址关系的选择题。只看当前问题，不读题库和参考答案。"""
import re
from variants import split_options

def unique_number(value,opts):
    if not all(re.fullmatch(r"[0-9]{1,12}",o) for o in opts):
        return
    hit=[label for o,label in opts.items() if int(o)==value]
    if len(hit)==1:
        return hit[0]

def access(stem, opts):
    """基址对齐、每个 lane 一次读取的线性地址区段数。"""
    seg=re.search(r'基址(?:按|为)(\d{1,4})字节对齐',stem)
    target=re.search(r'(\d{1,4})字节(?:对齐)?(?:扇区|区段|段)(?:数|共|,|一共|有|多少|是)',stem)
    width=re.search(r'(?:各读(?:取)?一个|每个元素(?:宽|占|为))(\d{1,2})字节',stem)
    extent=re.search(r'i从(\d{1,3})(?:到|至)(\d{1,3})(?!\d)',stem)
    index=re.search(r'(?:数组元素|下标|\w+\[)(?:(\d{1,5})\*)?i(?:\+(\d{1,6}))?(?=[,。;\]])',stem)
    if not all((seg,target,width,extent,index)) or re.search('掩码|未对齐|不对齐|跳过|只激活|部分lane|除外|不读',stem):return
    n,b,a=int(target[1]),int(width[1]),int(seg[1])
    lo,hi=map(int,extent.groups())
    if not n or not b or not a or a%n or not lo<=hi<64:return
    step,shift=int(index[1] or 1),int(index[2] or 0)
    touched={(b*(i*step+shift)+j)//n for i in range(lo,hi+1) for j in range(b)}
    label=unique_number(len(touched),opts)
    if label:
        start,stop=b*(lo*step+shift),b*(hi*step+shift+1)-1
        return label,f'每元素 {b} B，元素下标为 {step}×i+{shift}。首末字节偏移 {start} 和 {stop}。将每个访问字节的偏移除以 {n} 并向下取整，去重后共有 {len(touched)} 个区段。'

def registers(stem, opts):
    """同一条寄存器 bank 映射公式，对当前请求和所有选项独立取模。"""
    modulus=re.search(r'bank=\((?:寄存器(?:编号|号)?|reg(?:ister)?(?:_?id)?|r)\+(?:warp(?:编号|号|_?id)?|w)\)(?:mod|%)(\d{1,5})(?![\d+*/-])',stem)
    if not modulus or not re.search(r'同一(?:个)?bank|相同(?:的)?bank|samebank',stem):return
    n=int(modulus[1])
    if not n:return
    def pair(s):
        s=re.sub(r'\s+','',s.lower())
        warp=re.findall(r'warp[=#]?(\d{1,5})(?!\d)',s)
        reg=re.findall(r'r(\d{1,5})(?!\d)',s)
        if len(warp)==len(reg)==1:
            return int(warp[0]),int(reg[0])
    values=[pair(s) for s in [stem]+list(opts)]
    if not all(values):return
    w,r=values[0]
    goal=(w+r)%n
    mapping={label:(wi+ri)%n for label,(wi,ri) in zip(opts.values(),values[1:])}
    result=''.join(label for label,v in mapping.items() if v==goal)
    if result:
        detail='，'.join(f'{k} 为 {v}' for k,v in mapping.items())
        return result,f'目标 Bank = ({r} + {w}) mod {n} = {goal}。用同一公式逐项取模，{detail}。'

def transfers(stem,opts):
    """仅接受相同缓冲对、字节数一致、地址空间和输入输出角色明确的 cudaMemcpy 题。"""
    if '主机' not in stem or '输入' not in stem or '输出' not in stem or not re.search(r'相符|正确|符合',stem):return
    if not re.search(r'输入.{0,16}h_in',stem) or not re.search(r'(?:结果|输出).{0,16}h_out',stem):return
    if not ('d_in' in stem and 'd_out' in stem):return
    match=re.compile(r'cudaMemcpy\(([hd]_(?:in|out)),([hd]_(?:in|out)),([^,]{1,60}),cudaMemcpy(HostToDevice|DeviceToHost)\);?')
    sizes=set()
    valid=[]
    for text,label in opts.items():
        m=match.fullmatch(re.sub(r'\s+','',text))
        if not m:return
        dst,src,size,kind=m.groups()
        if dst[2:]!=src[2:]:return
        sizes.add(size)
        direction=('h','d','HostToDevice') if src.endswith('_in') else ('d','h','DeviceToHost')
        if (src[0],dst[0],kind)==direction:valid.append(label)
    if len(sizes)!=1 or not valid:return
    size=next(iter(sizes))
    typed=re.fullmatch(r'(\w+)\*sizeof\((float|double|int|short|char)\)',size)
    reverse=re.fullmatch(r'sizeof\((float|double|int|short|char)\)\*(\w+)',size)
    if not typed and not reverse:return
    count,kind=typed.groups() if typed else reverse.groups()[::-1]
    if stem.count(count.lower()+'个'+kind)<2:return
    return ''.join(valid),f'cudaMemcpy 的前两个参数依次是目的地址和源地址。输入从 h_in 到 d_in，方向 HostToDevice。输出从 d_out 到 h_out，方向 DeviceToHost。各项长度均为 {size}。'

def verify(q):
    parsed=split_options(q)
    if not parsed:return
    stem,opts=parsed
    s=re.sub(r'\s+','',stem.lower())
    if re.search(r'不正确|错误|不符合|不相符|不同(?:的)?bank|不同一|(?:不|未)会|不落|例外|except|nottrue',s): return
    for fn in (registers,access,transfers,mask_choice,contiguous,resource_options,numeric_check):
        found=fn(s if fn in (registers,access,transfers) else stem,opts)
        if not found:continue
        letters,explanation=found
        if len(letters)>1 and '多选' not in q:return
        return f'{explanation}\n答案：{letters}'

def mask_choice(question,opts):
    """只处理标注单个 PC、静态嵌套的 lane 掩码。"""
    from calculations import simt_masks
    if all(re.fullmatch(r'[A-Z]',o) for o in opts) and re.search(r'reconvergence pc|重汇点',question,re.I):
        masks=' '.join(simt_masks(question))
        m=re.search('合流标号依次是([A-Z、]+)',masks)
        if m and set(m[1].split("、"))<=set(opts):
            return ''.join(sorted(opts[k] for k in m[1].split("、"))),masks+' 各层 if/else 在分支结束后恢复进入该分支时的掩码，外层若未标注括号则取其后首条有标号的指令。'
    if not all(re.fullmatch('[01]{2,64}',o) for o in opts):return
    if re.search(r'改为|设为|从右|从高|right to left|instead|change.*to|else\s+if|\b(?:while|for)\s*\(',question,re.I):return
    tail=question.rsplit('}',1)[-1]
    pc=re.search(r'\b(?:instruction|PC)\s*=?\s*([A-Z])\b',tail,re.I)
    if not pc:return
    masks=' '.join(simt_masks(question))
    goal=pc[1].upper()
    result=re.search(r'\b'+goal+r'=([01]+)',masks)
    if result and result[1] in opts:
        return opts[result[1]],f'{masks}\n目标 PC {goal} 对应 {result[1]}，如题设反向书写掩码需翻转。'

def contiguous(q,opts):
    """辨认最简单的行主序相邻列访问，不求解通用 CUDA。"""
    if not re.search(r'coalesced access|合并访存',q,re.I) or not re.search(r'row.major|行主序',q,re.I):return
    if not re.search(r'(?i)\brow\s*=[^;\n]*\+\s*threadIdx\.y\s*;',q):return
    if not re.search(r'(?i)\bcol\s*=[^;\n]*\+\s*threadIdx\.x\s*;',q):return
    hits,explain=[],[]
    for opt,label in opts.items():
        if opt.lower() in ('neither','none','都不是'):continue
        m=re.fullmatch(r'\w+\[([a-zA-Z_]\w*)\*(\w+)\+([a-zA-Z_]\w*)\]',re.sub(r'\s+','',opt))
        if not m or m[2] in ('col','row'):return
        if m[3]=='col' and m[1]!='col': hits.append(label)
        explain.append(label+(' 相邻' if label in hits else ' 跨行' if m[1]=='col' else ' 同址'))
    if hits:return ''.join(hits),'假设相邻 lane 在同一行沿 x 相邻，循环变量保持不变。按连续相邻字计合并，同址广播另计。'+'，'.join(explain)+'。'

def resource_options(question,opts):
    from calculations import numeric_hints
    if not all(re.fullmatch(r'\d{1,8}',o) for o in opts):return
    entries={}
    calculation=list(numeric_hints(question))
    if re.search(r'maximum number of blocks|最多.*(?:驻留|容纳).*块',question[-230:],re.I):
        reg=next((x for x in calculation if '寄存器最多允许' in x),None)
        warp=next((x for x in calculation if '按warp上限' in x),None)
        if reg and warp:
            limits=[int(re.search(r'=(\d+)块',reg)[1]),int(re.search(r'可放(\d+)块',warp)[1])]
            if hw:=re.search(r'(\d+)\s*blocks/SM',question,re.I):limits.append(int(hw[1]))
            if not re.search(r'每块.{0,5}共享内存|shared memory per block',question,re.I):
                bound=min(limits)
                label=unique_number(bound,opts)
                if label:return label,reg+warp+f' 题目未给出每块实际共享内存用量，按无其他约束的理论上限计为 {bound} 块。'
    for line in calculation:
        match=re.match(r'(\d+)线程/块需.*?=(\d+)单元，单计共享内存上限可驻留(\d+)块/SM',line)
        if match: entries[match[1]]=(int(match[2]),int(match[3]),line)
    feasible=[t for t in entries if entries[t][1]>0 and int(t)<=1024]
    if len(feasible)!=1:return
    threads=feasible[0]
    parts='\n'.join(x[2] for x in entries.values())
    target=question.strip().splitlines()[-1]
    if re.search('可能.*块大小|可行.*块大小',target) and set(opts)==set(entries):
        return opts[threads],parts+'\n假定单块上限 1024 线程，且无其他更紧的资源限制。'
    if re.search('单块.*共享内存.*单元',target):
        label=unique_number(entries[threads][0],opts)
        if label:return label,parts+f'\n按候选中的 {threads} 线程/块计算。'


def numeric_check(stem,opts):
    from numerics import solve as scalar
    from vector_math import solve as vector
    from address_math import solve as address
    from execution_math import solve as execution
    for fn in (scalar,vector,address,execution):
        try:
            result=fn(stem,opts)
        except (ArithmeticError,ValueError,IndexError,KeyError,TypeError):
            continue
        if result and result[0] in opts.values():return result
