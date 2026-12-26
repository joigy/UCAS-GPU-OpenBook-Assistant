"""矩阵、分块指针偏移和 MPI 消息匹配的保守核验，仅解析明确参数。"""
import re
import unicodedata


def _norm(s):
    return ' '.join(unicodedata.normalize('NFKC', s).split()).strip()


def _pick(stem, opts, offset, reason):
    # 先算元素下标。仅在问题明确询问字节时再换单位。
    byte = re.search(r'字节偏移|多少(?:个)?字节|byte offset|how many bytes|offset in bytes', stem)
    if byte:
        size = _width(stem)
        if not size:
            return
        reason += f' 每元素 {size} 字节，字节偏移为 {offset}×{size}={offset*size}。'
        offset *= size
    labels=[]
    for value, label in opts.items():
        m = re.fullmatch(r'([0-9]{1,18})\s*(个?元素|elements?|字节|bytes?|b)?[。.]?', _norm(value).lower())
        if not m:
            return
        if m[2] and bool(byte) != (m[2] in ('字节','byte','bytes','b')):
            return
        if int(m[1]) == offset:
            labels.append(label)
    if len(labels) == 1:
        return labels[0], reason


def _width(s):
    widths = {int(x)//8 for x in re.findall(r'(?:float|fp|int|bf)(8|16|32|64)(?!\d)',s)}
    widths.update(int(x) for x in re.findall(r'(?<!\d)(\d{1,2})\s*[- ]?\s*(?:字节|bytes?\b)',s))
    if len(widths)==1:
        return widths.pop()


def _matrix(s, opts):
    row = re.search(r'行(?:主序|优先|为主)|row[- ]major', s)
    col = re.search(r'列(?:主序|优先|为主)|column[- ]major|col[- ]major', s)
    if bool(row)==bool(col) or not re.search('偏移|offset|线性下标|linear index',s):
        return
    if re.search(r'转置|transpos|子矩阵|submatrix|first index is the column|第一.*?下标.*?为列',s):
        return
    ij = re.search(r'[a-z_][a-z_0-9]*\s*[\[(]\s*(\d{1,8})\s*(?:,|\]\s*\[)\s*(\d{1,8})\s*[\])]',s)
    if not ij:
        ij = re.search(r'(?:row|行号|行索引)\s*[=:为]?\s*(\d{1,8})\s*[,、 ]+\s*(?:col(?:umn)?|列号|列索引)\s*[=:为]?\s*(\d{1,8})',s)
    if not ij:
        return
    one = bool(re.search(r'one[- ]based|1[- ]based|(?:从|自)\s*1\s*开始|1\s*基下标',s))
    if one and not re.search(r'(?:zero|0)[- ]based (?:element )?offset|起点偏移|相对.*?起始',s):
        return
    i,j = (int(x)-one for x in ij.groups())
    if min(i,j)<0:
        return
    dims = re.search(r'(\d{1,8})\s*(?:[x×*]|by|行\s*[,、]?\s*)\s*(\d{1,8})',s)
    ld = re.search(r'(?:leading[ _-]?dimension|主维(?:度|长度)?|前导维(?:度|数)?|[行列](?:跨度|步长)|\bld[abc]?(?![a-z]))\s*(?:\(ld[abc]?\))?\s*(?:of|is|为|是|[:=])?\s*(\d{1,8})\s*(字节|bytes?)?',s)
    pitch=re.search(r'(?:adjacent row starts are|行距(?:为|是)|pitch[=为:]?)\s*(\d{1,9})\s*(?:bytes?|字节)',s)
    if row and pitch and not ld:
        # 行距为字节数时，不能把行距视作元素宽度来换算。
        stripped=s[:pitch.start()]+s[pitch.end():]
        size=_width(stripped)
        width=re.search(r'(\d{1,8})\s*(?:floats?|elements?)\s*per logical row',s)
        nbytes=int(pitch[1])
        if not size or not nbytes or nbytes%size or j>=nbytes//size:return
        if width and (j>=int(width[1]) or int(width[1])*size>nbytes):return
        index=i*(nbytes//size)+j
        return _pick(stripped,opts,index,f'行距 {nbytes} 字节，每元素 {size} 字节，行主序元素下标为 {i}×{nbytes//size}+{j}={index}。')
    if not (dims or ld):
        return
    if dims:
        m,n=map(int,dims.groups())
        if i>=m or j>=n:
            return
    if ld:
        stride=int(ld[1])
        if ld[2]:
            size=_width(s[:ld.start()]+s[ld.end():])
            if not size or stride%size:
                return
            stride//=size
    else:
        if re.search(r'(?<!no )(?<!without )padding|(?<!无)(?<!不)填充|leading dimension|\blda\b|pitch',s):
            return
        stride=n if row else m
    major,minor=(i,j) if row else (j,i)
    if stride<=minor or (dims and stride<(n if row else m)):
        return
    offset=major*stride+minor
    layout='行主序按行跨度乘行号再加列号' if row else '列主序按列跨度乘列号再加行号'
    return _pick(s,opts,offset,f'{layout}。以零为起点，元素偏移为 {major}×{stride}+{minor}={offset}。')


def _triton(s,opts):
    if not re.search(r'triton|[a-z]_ptr',s) or not re.search(r'前移|推进|next|advance|increment|前进|移动',s):
        return
    if re.search(r'previous|backward|后退|反向|倒退|字节步长|stride in bytes',s):
        return
    dims = re.findall(r'(?:下一(?:个)?块\s*|下一(?:个)?\s*|next\s+|沿\s*|advance\s+(?:along\s+)?)([kmnxy])(?![a-z])',s)
    dims+=re.findall(r'([kmnxy])\s*(?:维|方向|轴)\s*(?:向前|前进|推进)',s)
    if len(set(dims))!=1:
        return
    axis=dims[0]
    values={}
    for k,v in re.findall(r'((?:stride|block(?:_size)?)_?[a-z]{1,3})\s*(?:=|:|为|是|is)\s*(\d{1,9})(?![\d*/+\-]|\.\d)',s):
        if k in values and values[k]!=int(v):
            return
        values[k]=int(v)
    block=[v for k,v in values.items() if k.startswith('block') and k.endswith(axis)]
    strides=[k for k in values if k.startswith('stride') and k.endswith(axis)]
    if len(block)!=1 or not block[0] or len(strides)!=1:
        return
    stride=strides[0]
    if '*' in s and not re.search(rf'(?<![a-z]){axis}\s*\*\s*{stride}|{stride}\s*\*\s*{axis}(?![a-z])',s):
        return
    if not re.search(r'下一|next|一个块|one (?:tile|block)',s):
        return
    offset=values[stride]*block[0]
    return _pick(s,opts,offset,f'同一块内相对位置沿 {axis.upper()} 轴推进一个块，其他维度的地址项不变。元素偏移增量为块长乘该轴步长，即 {block[0]}×{values[stride]}={offset}。')


def _mpi(s,opts):
    if re.search(r'不匹配|不能|无法|哪.*?错误|not match|cannot|invalid',s,re.I):
        return
    send=re.search(r'\bMPI_Send\s*\(([^()]+)\)',s,re.I)
    if not send:
        return
    rank=r'(?:\brank|\bprocess|进程|秩)\s*(?:号|编号)?\s*[=:为]?\s*(\d{1,7})'
    senders=re.findall(rank,s[:send.start()],re.I)
    receivers=re.findall(rank,s[send.end():],re.I)
    args=[x.strip() for x in send[1].split(',')]
    if not senders or len(args)!=6:
        return
    src=senders[-1]
    _,count,dtype,dest,tag,comm=args
    if not all(re.fullmatch(r'\d{1,9}',x) for x in (count,dest,tag)):
        return
    if receivers and receivers[0]!=dest:
        return
    if not re.fullmatch(r'MPI_[A-Z_0-9]+',dtype) or not re.fullmatch(r'\w+',comm):
        return
    hits=[]
    for text,label in opts.items():
        call=re.fullmatch(r'MPI_Recv\s*\(([^()]+)\)\s*[;。.]?',_norm(text),re.I)
        if not call:
            return
        args=[x.strip() for x in call[1].split(',')]
        if len(args)!=7:
            return
        _,capacity,typ,source,t,ctx,_=args
        if not re.fullmatch(r'\d{1,9}',capacity):
            return
        if (source in (src,'MPI_ANY_SOURCE') and t in (tag,'MPI_ANY_TAG') and typ==dtype
                and ctx==comm and int(capacity)>=int(count)):
            hits.append((label,capacity))
    if len(hits)==1:
        label,capacity=hits[0]
        return label,f'进程 {src} 向 {dest} 发送消息。接收端应匹配源 {src}、标签 {tag}、通信域 {comm}（源和标签可用通配符）。按 {dtype} 接收，容量 {capacity} ≥ 发送量 {count}，可完整接收。'


def solve(stem,opts):
    if len(stem)>6000 or not 1<len(opts)<=10:
        return
    raw=_norm(stem)
    if 'mpi_send' in raw.lower():
        return _mpi(raw,opts)
    s=raw.lower().replace('×','*')
    if re.search(r'不正确|错误的是|not correct|incorrect|does not',s):
        return
    return _triton(s,opts) or _matrix(s,opts)
