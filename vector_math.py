"""只核对有唯一数值选项的向量题。未知语法和不明确的边界条件直接放弃。"""
import ast
import math
import operator
import re
import unicodedata

NUM = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[fF]?'
VEC = r'[\[{(]' + NUM + r'(?:[,、]' + NUM + r')*[\]})]'
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def clean(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', s)).translate(str.maketrans('−×÷', '-*/'))


def values(s):
    if re.fullmatch(VEC, s) and s[-1] == {'[':']','{':'}','(':')'}[s[0]]:
        s = s[1:-1]
    elif not re.fullmatch(NUM, s):
        raise ValueError
    a = [float(x.rstrip('fF')) for x in re.split('[,、]', s)]
    if not all(math.isfinite(x) for x in a):
        raise ValueError
    return a


def arithmetic(tree, x, y):
    # 只遍历数字、占位符、正负号和四则运算，无代码执行或名称查找。
    if isinstance(tree, ast.Name) and tree.id in ('_1','_2'):
        return x if tree.id == '_1' else y
    if isinstance(tree, ast.Constant) and type(tree.value) in (int,float):
        return float(tree.value)
    if isinstance(tree, ast.UnaryOp) and isinstance(tree.op,(ast.UAdd,ast.USub)):
        return (-1 if isinstance(tree.op,ast.USub) else 1)*arithmetic(tree.operand,x,y)
    if isinstance(tree, ast.BinOp) and type(tree.op) in OPS:
        return OPS[type(tree.op)](arithmetic(tree.left,x,y),arithmetic(tree.right,x,y))
    raise ValueError


def transform(s):
    m = re.search(r'transform\((\w+?)\.begin\(\),\1\.end\(\),(\w+?)\.begin\(\),(\w+?)\.begin\(\),',s)
    if not m or s.count('transform(') != 1:
        return
    arrays = {}
    for name in m.group(1,2):
        parts = re.findall(r'(?<![a-zA-Z_0-9])'+re.escape(name)+r'(?:=|为)('+VEC+r')',s)
        if len(parts) != 1:
            return
        arrays[name] = values(parts[0])
    x,y = arrays[m[1]],arrays[m[2]]
    if len(x)!=len(y):
        return
    depth = 1
    for i,ch in enumerate(s[m.end():m.end()+180]):
        depth += (ch=='(')-(ch==')')
        if not depth:
            break
    else:
        return
    expr = s[m.end():m.end()+i].replace('thrust::placeholders::','')
    expr = re.sub(r'(?<=\d)[fF](?!\w)', '', expr)
    if not re.fullmatch(r'[0-9_eE()+*/.\-]+',expr) or not all(p in expr for p in ('_1','_2')):
        return
    if re.search(r'(?<!_)\d_|_[12]\d|__',expr):
        return
    tree = ast.parse(expr).body[0].value
    out = [arithmetic(tree,a,b) for a,b in zip(x,y)]
    return out, f'逐元素按 {expr} 计算，_1 对应 {m[1]}，_2 对应 {m[2]}，写入 {m[3]}。'


def mean_filter(s):
    rows = [values(row) for row in re.findall(r'\[[^\[\]]+\]',s)]
    radius = re.search(r'(?:半径|radius|r)(?:为|=|:)?(\d{1,4})(?![\d.])',s,re.I)
    size = re.search(r'(\d{1,4})[xX*]\1(?:的)?(?:窗口|均值|平均|滤波核)',s)
    if not rows or len({len(row) for row in rows})!=1 or re.search(r'镜像|复制|反射|环绕|加权|不含中心|去除中心|不计中心',s):
        return
    if radius:
        r = int(radius[1])
    elif size and int(size[1])%2:
        r = int(size[1])//2
    else:
        return
    h,w = len(rows),len(rows[0])
    if '左上角' in s:
        i,j = 0,0
    elif '右上角' in s:
        i,j = 0,w-1
    elif '左下角' in s:
        i,j = h-1,0
    elif '右下角' in s:
        i,j = h-1,w-1
    elif re.search(r'(?:图像|矩阵|图中)(?:的)?(?:正)?中心',s) and h%2 and w%2:
        i,j = h//2,w//2
    else:
        return
    if '前' in s and ('前几行' in s or re.search(r'前[一二三四五六七八九十\d]+行',s)) and (i+r>=h or '下角' in s):
        return
    cells = [v for row in rows[max(0,i-r):i+r+1] for v in row[max(0,j-r):j+r+1]]
    n = (2*r+1)**2
    if re.search(r'实际|仅累计|仅计|只计|忽略越界|有效像素|不补零|不填充',s):
        n = len(cells)
    elif n!=len(cells) and not re.search(r'补零|填零|补0|零填充|越界.*(?:取|为)0',s):
        return
    total = math.fsum(cells)
    return [total/n], f'窗口内有效像素 {len(cells)} 个，总和 {total:g}，均值为 {total:g} ÷ {n}。'


def layer_norm(s):
    m = re.search(r'(?:输入(?:向量|数据)?(?:[xX])?|[xX])(?:为|=|:|是)?('+VEC+')',s)
    eps = re.search(r'(?:ε|ϵ|epsilon|eps)(?:为|=|:)('+NUM+')',s,re.I)
    if not m or re.search(r'样本方差|无偏|除以[nN]-1|RMSNorm',s):
        return
    x = values(m[1])
    e = values(eps[1])[0] if eps else 0
    if e<0 or (not eps and re.search('ε|epsilon|eps',s,re.I)):
        return
    def parameter(symbol, default):
        p = re.search('(?:'+symbol+r')(?:=|为|:)('+VEC+'|'+NUM+')',s,re.I)
        if not p and re.search(symbol,s,re.I) and not re.search('不使用仿射|无仿射',s):
            raise ValueError
        v = values(p[1]) if p else [default]
        if len(v) == 1:
            return v*len(x)
        if len(v)!=len(x):
            raise ValueError
        return v
    gamma,beta = parameter('γ|gamma',1),parameter('β|beta',0)
    mu = math.fsum(x)/len(x)
    var = math.fsum((v-mu)**2 for v in x)/len(x)
    scale = math.sqrt(var+e)
    out = [g*(v-mu)/scale+b for v,g,b in zip(x,gamma,beta)]
    return out,f'均值 μ={mu:g}，总体方差={var:g}，逐元素计算 γ·(x−μ)/√({var:g}+{e:g})+β。'


def solve(stem,opts):
    if len(stem)>6000 or len(opts)<2:
        return
    s = clean(stem)
    if re.search(r'不正确|错误的是|不可能|不等于|取整|截断',s):
        return
    try:
        if 'transform(' in s:
            result = transform(s)
        elif re.search('均值滤波|平均滤波|meanfilter',s,re.I):
            result = mean_filter(s)
        elif re.search('layer_?norm|层归一化',s,re.I):
            result = layer_norm(s)
        else:
            return
        if not result:
            return
        out,why = result
        hits = []
        for text,letter in opts.items():
            candidate = values(re.sub(r'^[a-zA-Z]+=','',clean(text).rstrip('。')))
            if len(candidate)==len(out) and all(math.isclose(a,b,rel_tol=1e-6,abs_tol=1e-6) for a,b in zip(candidate,out)):
                hits.append(letter)
        if len(hits)==1:
            answer = ', '.join(f'{x:.7g}' for x in out)
            return hits[0],why+' 结果为 '+('['+answer+']' if len(out)>1 else answer)+'。'
    except (ValueError,SyntaxError,ArithmeticError,RecursionError):
        return
