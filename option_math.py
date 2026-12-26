"""只计算白名单算式。所有数值按分数处理，不执行题干代码，也不调用 eval。"""
import ast
import operator
import re
from fractions import Fraction as F

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}

def parse(s,variables=False):
    s=s.strip().replace('×','*').replace('−','-').replace('÷','/')
    if len(s)>110 or not s:
        raise ValueError()
    s=re.sub(r'(?<=\d),(?=\d{3}(?:,|\D|$))','',s)
    s=re.sub(r'(?<=[\dnm)])\s*[xX]\s*(?=[(\dnm])','*',s)
    if variables:
        s=re.sub(r'(?<=\d)(?=[nm])','*',s)
    if not re.fullmatch(r'[nm0-9+*/(). \t-]+',s):
        raise ValueError()
    try:
        root=ast.parse(s,mode='eval').body
    except (SyntaxError,RecursionError) as exc:
        raise ValueError() from exc
    if sum(1 for _ in ast.walk(root))>50:
        raise ValueError()
    def check(node,depth=0):
        if depth>10:
            raise ValueError()
        if isinstance(node,ast.Constant) and type(node.value) in [int,float]:
            raw=ast.get_source_segment(s,node)
            if not re.fullmatch(r'\d{1,14}(?:\.\d{1,10})?',raw):raise ValueError()
            return F(raw)
        if isinstance(node,ast.Name) and variables and node.id in ('n','m'):
            return node.id
        if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
            return (operator.mul, F(-1 if isinstance(node.op,ast.USub) else 1),check(node.operand,depth+1))
        if isinstance(node,ast.BinOp) and type(node.op) in OPS:
            return (OPS[type(node.op)],check(node.left,depth+1),check(node.right,depth+1))
        raise ValueError()
    return check(root)

def compute(expr,**values):
    if isinstance(expr,F):return expr
    if isinstance(expr,str):return F(values[expr])
    op,l,r=expr
    return op(compute(l,**values),compute(r,**values))

def number(s):
    return compute(parse(s))

def match(value,options,reason,*,percent=False,rounded=False):
    """每个候选都必须能解析。包含等式的候选每一项都要成立。"""
    hits=[]
    for opt,letter in options.items():
        opt=opt.strip()
        if percent!=opt.endswith('%'):return
        terms=opt.removesuffix('%').split('=')
        if len(terms)>2:return
        values=[number(t) for t in terms]
        if len(set(values))>1:continue
        candidate=values[0]
        if rounded and candidate.denominator==1:
            ok=candidate==int(value+F(1,2))
        else:
            ok=candidate==value
        if ok:hits.append(letter)
    if len(hits)==1:
        return hits[0],reason

def degree(e):
    if isinstance(e,str):return 1
    if isinstance(e,F):return 0
    return degree(e[1])+degree(e[2])

def equivalent(a,b):
    """交叉相乘后的差按每个变量计次数不超过变量出现总数。用次数+1 个不同点逐维检验恒等式。"""
    bound=degree(a)+degree(b)
    if bound>10:return False
    for i in range(bound+1):
        for j in range(bound+1):
            # 选 m>=3 的奇数和 n>=m，符合经典卷积的取值域。
            x=dict(n=2*bound+5+i,m=3+2*j)
            if compute(a,**x)!=compute(b,**x):return False
    return True

def formula(target,options,reason):
    expr=parse(target,True)
    hits=[]
    for o,label in options.items():
        if re.fullmatch(r'neither|none of (?:the )?above|以上都不是',o,re.I):
            continue
        if equivalent(expr,parse(o,True)):
            hits.append(label)
    if len(hits)==1:
        return hits[0],reason
