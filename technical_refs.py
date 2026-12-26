"""按技术词与 API 检索短资料。只读独立的技术说明，不读练习题、参考答案或评测回复。"""
from functools import lru_cache
from pathlib import Path
import json
import re

FILE=Path(__file__).resolve().parent/'banks'/'reference.json'
ASCEND=re.compile(r'(?<![a-z])(?:acl(?:rt|mdl|dvpp|_|init|finalize|create|data)|ascend|cann\b|aipp\b|dvpp|atik\b|tik\b|vpc\b|atc\b|npu|torchnpu|msprof|tilingkey|initbuffer|tpipe|tque|vecin|vecout|getblock(?:num|idx)|globaltensor|localtensor|datacopy|mmad|privateuse1|\.om\b)|昇腾|算子营|模型营|训练营|达芬奇',re.I)
CUDA=re.compile(r'cuda|nvidia|thrust|nsight|nvtx|cub::|__global__|threadidx|blockidx|warp\b|host_vector|device_vector|mdspan|nsys|\bblockhistogram|英伟达',re.I)
WEAK={'stream','context','设备内存','主机内存','行号','一列','分段','切分','profiling','内存管理','异步操作','内存传输轨迹','逐元素','depth','逻辑位置','输入队列','双缓冲','计数器','流水线次序','形状推导','归一化','softmax','输出空间','dataset','序列化','静态预处理','性能指标','模型推理','每个核','每核','二维网格','准备','写文件','写盘','线性下标','迭代器','设备排序','方差','中位数','主机缓冲','异步复制','异步传输'}

WEAK.update({'最后一维','copyin','copyout','核函数','线程块大小','每线程一列','最少块数','越界线程','异步任务'})

def normalize(s):
    return re.sub(r'\s+',' ',s).strip().lower()

@lru_cache(maxsize=1)
def cards():
    result=[]
    for row in json.loads(FILE.read_text()):
        tags=[]
        for tag in map(normalize,row['tags']):
            # 支持 aclmdl、aclrt 这类函数前缀，短英文词需要边界。
            prefix=r'(?<![a-z])' if re.match('[a-z]',tag) and len(tag)<=7 else ''
            suffix=r'(?![a-z])' if tag in {'atc','vpc','tik','tbuf','tque','meta','depth','stream','context','msprof'} else ''
            pattern=re.compile(prefix+re.escape(tag).replace(r'\ ',r'\s*')+suffix)
            tags.append((pattern,tag in WEAK,1+min(len(tag),16)*0.06))
        result.append((row,tags))
    return result

def find(q,limit=3):
    stem,*body=re.split(r'(?m)^[ \t]*[A-E][.、．)）][ \t]*',q)
    first=normalize(stem)
    other=normalize(' '.join(body))
    a,c=bool(ASCEND.search(first)),bool(CUDA.search(first))
    if not a and not c:a,c=bool(ASCEND.search(other)),bool(CUDA.search(other))
    scores=[]
    for row,tags in cards():
        cann=row['vendor']=='CANN'
        if (a and not c and not cann) or (c and not a and cann):continue
        if cann and not a and re.search(r'openacc|triton|tilelang|layernorm|opencl|openmp',first):continue
        scope=a if cann else c
        score=0
        for pattern,weak,weight in tags:
            if weak and not scope:continue
            if pattern.search(first):score+=weight*(1.3 if weak else 2.6)
            elif pattern.search(other):score+=weight*(.55 if weak else 1.1)
        if score>=1.5:scores.append((score,row))
    if not scores:return []
    scores.sort(key=lambda x:-x[0])
    return [dict(kind='course',technical=True,id=row['id'],text=row['text'],
                 label=row['vendor']+' · '+row['title'],url='/bank#'+row['id'])
            for score,row in scores[:limit] if score>=min(3.5,scores[0][0]*.19)]
