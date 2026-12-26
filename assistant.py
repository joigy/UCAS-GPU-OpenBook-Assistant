"""本机选择题助手。独立模式仅查询课件和独立技术资料，题库只用于原题回查及展示。"""
from contextlib import closing
import re

import engine
import exam_math
import generation
import question_bank
import simt_trace
import technical_refs

# 每个生成请求独立。提示中不会出现题号、标答、历史答卷或相似题。
CHOICE_LIMIT=320
ANSWER_FIRST=True

def status():
    result=engine.status()
    result['extension']=question_bank.count()
    return result

def card_hits(q,refs):
    if re.fullmatch(r'(?:汇总)?第?\s*\d+\s*页[上下]?',q):return refs
    extra=technical_refs.find(q)
    return (extra+refs)[:6]

def course_notes(q):
    """用课内常规术语解释容易混淆的接口。数值推导另行处理。"""
    rules=(
       (r'cuBLAS|\bBLAS\b','经典 cuBLAS 沿用 Fortran 列主序。BLAS level 1 是向量与标量，level 2 是矩阵与向量，level 3 是矩阵与矩阵。cuBLASLt 可显式描述布局。'),
       (r'thrust.*stream|thrust.*流','Thrust 可把 thrust::cuda::par.on(stream) 作为执行策略传给算法。'),
       (r'\bOpenCL\b|get_global_size|get_local_id','OpenCL 的组内 id、组大小、组编号和组数对应 CUDA 的 threadIdx、blockDim、blockIdx 和 gridDim。全局工作项数还要乘组大小。clSetKernelArg 设置参数，clBuildProgram 构建程序，clEnqueueNDRangeKernel 入队。'),
       (r'OpenACC|#pragma\s+acc\b','OpenACC 的 parallel 启动并行区域，loop gang 把迭代分配给各 gang。未分配的普通代码可能由不同 gang 重复执行。kernels 区域可拆为多个核。copyin 传入，copyout 传回。'),
       (r'operand collector|操作数收集器','收集器通过仲裁器分配寄存器 bank 访问，交叉开关把各 bank 的数据路由到收集单元，源操作数齐备后送执行单元。'),
       (r'cudaFree\b','检查释放接口与分配器的配对。cudaFree 可释放常规、带 pitch 和托管的设备指针，也可在确认相关访问已完成后释放流有序分配的指针，后者不会隐式同步。锁页主机内存用 cudaFreeHost。'),
       (r'cuobjdump|nvdisasm|disassemble.*cubin','cuobjdump 与 nvdisasm 都可以把 cubin 反汇编为 SASS，nvcc 是编译驱动，ptxas 将 PTX 汇编为机器码。'),
       (r'TileLang|T\.gemm|T\.alloc_shared','分块大小应兼顾共享内存容量与数据复用。较小块减少单块占用，但可能增多全局加载。分块尺度、线程数和累加数据类型是不同的设计参数。'),
       (r'thread.*register|寄存器.*(?:溢出|使用|优化)','可缩短变量生存期、复用寄存器、调整每块线程数来管理寄存器压力。过紧的限制可能使寄存器溢出到 local memory。资源上限只是合法性条件。'),
       (r'cooperative groups|multi.gpu.*sync','老版 CUDA 课程用 Cooperative Groups 的多设备协作网格屏障讨论设备间同步，需满足协作启动条件。普通设备同步只等待当前设备。新版本要另核接口可用性。'),
       (r'page.locked|锁页|pinned memory','映射的锁页主机内存可供设备直接访问，零拷贝避免单独建立显存副本。仅锁页没有改变反向地址访问权限。'),
    )
    return '\n'.join(text for pat,text in rules if re.search(pat,q,re.I|re.S))

def history(q,refs):
    usable=refs
    if refs and refs[0].get('technical') and refs[0]['label'].startswith('CANN'):
        # 仅作答提示去掉不相关的 CUDA 摘录，界面仍保留检索结果供比对。
        end=0
        for r in refs[:4]:
            if not r.get('technical') and not technical_refs.ASCEND.search(r['text'][:270]):break
            end+=1
        usable=refs[:end]
    messages=generation.prepare(q,usable,first=ANSWER_FIRST)
    if engine.is_choice(q):
        prompt=messages[-1]['content']
        if notes:=course_notes(q):
            prompt=prompt.replace('\n\n当前题目\n','\n'+notes+'\n\n当前题目\n',1)
        if any(r.get('technical') for r in usable):
            prompt=prompt.replace('参考摘录\n','参考摘录（优先核对同平台 API 的定义，注意单位和调用顺序）\n',1)
        if '多选' in q:
            prompt+='\n多选每项独立核对，所有成立的选项都要选，可选全部。'
        messages[-1]['content']=prompt
    return messages

def chat(q,refs,stats=None):
    yield from generation.generate(history(q,refs),CHOICE_LIMIT if engine.is_choice(q) else 1000,stats)

def check(q):
    if not engine.is_choice(q):return
    checked=simt_trace.check(q) or exam_math.check(q)
    if checked:return checked
    return engine.verify(q)

def exact(db,q,show):
    rows,explicit=engine.by_exam(db,q)
    label=re.match(r'^\s*[【\[]?(单选|多选)',q)
    if label and not explicit:
        rows=[r for r in rows if not r['kind'] or label[1]==r['kind']]
    if rows:
        return '原卷匹配',[engine.exam_source(r) for r in rows],engine.reference(rows,explicit) if show else ''
    variant=engine.reordered(db,q)
    if variant:
        items,reply=variant
        return '原题选项换序',[engine.exam_source(r) for r in items],reply if show else ''
    extra=question_bank.match(q,show)
    if extra:
        route,ref,answer=extra
        return route,[ref],answer

def query_vector(models,q):
    if engine.EMBED_MODEL in models:
        try:
            import faiss
            return models[engine.EMBED_MODEL],engine.embed(['search_query: '+q[:900]])[0]
        except (ImportError,OSError,ValueError,RuntimeError):
            pass

def ask(q,mode='auto',stats=None):
    q=q.strip()
    if mode not in ('auto','study','search') or not 0<len(q)<=6000:
        raise ValueError('请输入 1 至 6000 字的题目')
    with closing(engine.database()) as db:
        if mode!='study':
            result=exact(db,q,mode!='search')
            if result:
                route,sources,answer=result
                yield dict(type='sources',items=sources,route=route)
                if answer:yield dict(type='delta',text=answer)
                yield dict(type='done')
                return
        verified=check(q) if mode!='search' else None
        models=engine.local_models() if not verified else {}
        vec=query_vector(models,q)
        refs=engine.courses(db,q,vec)
        if engine.is_choice(q):refs=engine.focus(q,refs,db)
        refs=card_hits(q,refs)
        related=[]
        if mode!='study':
            related=engine.related(db,q,vec)+question_bank.search(q,2)
    route='本机公式核对' if verified else '课件混合检索' if vec else '课件全文检索'
    if not verified and any(r.get('technical') for r in refs):route+=' · 技术资料'
    yield dict(type='sources',items=refs+related,route=route)
    if verified:
        yield dict(type='delta',text=verified)
    elif mode!='search':
        if engine.MODEL not in models:
            raise RuntimeError("本机答题模型未就绪。可先查看资料，或启动 Ollama 后重试。")
        yield from (dict(type='delta',text=t) for t in chat(q,refs,stats))
    yield dict(type='done')
