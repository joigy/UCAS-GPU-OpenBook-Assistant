"""在课程原文中检索，并按命中页离线生成预览。运行时不需要 pypdf。"""

import os
import re
import shutil
import subprocess
import unicodedata
from functools import lru_cache
from pathlib import Path

if __package__:
    from .tokens import tokenize
else:
    from tokens import tokenize

PDF_ROOT = Path(__file__).resolve().parent / "materials"

# 同一行的名称表示相同概念。用讲义的中英文写法检索，避免把翻译写进原文。
_TERMS = (
    "光栅化|栅格化|rasterization", "图元|primitive", "着色器|shader",
    "通用计算|gpgpu", "单指令多线程|simt", "单指令多数据|simd",
    "流多处理器|流式多处理器|streaming multiprocessor|streaming multiprocessors|sm",
    "线程束|线程组|warp|warps", "线程块|thread block|thread blocks|block|blocks|cta",
    "线程|thread|threads", "线程束调度|warp调度|warp scheduling|warp scheduler",
    "调度器|调度|scheduler|scheduling", "并行度|parallelism",
    "线程网格|网格|grid", "核函数|内核函数|kernel", "占用率|occupancy",
    "指令级并行|ilp|instruction level parallelism", "线程级并行|tlp|thread level parallelism",
    "张量核|tensor core|tensor cores", "张量内存加速器|tma|tensor memory accelerator",
    "并行线程执行|ptx", "机器码|sass", "编译器|compiler",
    "全局内存|全局存储器|global memory", "共享内存|共享存储器|shared memory|scratchpad memory",
    "本地内存|局部内存|local memory", "常量内存|常量存储器|constant memory",
    "统一内存|统一存储器|unified memory", "锁页内存|页锁定内存|固定内存|pinned memory",
    "可分页内存|pageable memory", "合并访存|访存合并|合并访问|合并内存访问|内存合并|coalesced|coalescing",
    "存储体冲突|存储库冲突|bank冲突|bank conflict|bank conflicts", "带宽|bandwidth",
    "延迟隐藏|隐藏延迟|延迟掩盖|latency hiding|latency tolerance", "吞吐量|throughput",
    "浮点数|浮点|floating point", "舍入|rounding", "数值稳定性|numerical stability",
    "规约|归约|reduction|reduce", "向量加法|向量相加|矢量加法|vector addition",
    "矩阵乘法|矩阵乘|矩阵相乘|matrix multiplication|matmul|gemm", "分块|平铺|tiling|tiled",
    "卷积|convolution", "边界条件|boundary condition|boundary conditions", "模板计算|stencil",
    "灰度|grayscale|gray scale", "图像模糊|image blur", "异步|asynchronous|async",
    "流并发|多流|multi stream|streams", "预取|prefetch|prefetching", "原子操作|atomic operations|atomic",
    "同步屏障|栅栏同步|屏障同步|块内同步|barrier synchronization|syncthreads",
    "同步|synchronize|synchronization|syncthreads", "通信|communication|communications",
    "消息传递接口|mpi", "对等访问|peer access|p2p", "多卡|多gpu|multi gpu",
    "层归一化|layer normalization|layer norm", "注意力机制|注意力|attention|flashattention",
    "算子融合|融合算子|fusion|fused", "自动调优|自动调参|autotune",
    "分支分歧|分支发散|控制流发散|branch divergence|control divergence",
    "控制流图|cfg|control flow graph", "基本块|basic block", "后支配|后支配点|post dominator|post dominance",
    "重汇聚|重聚合|重收敛|再汇合|reconvergence", "独立线程调度|its|independent thread scheduling",
    "死锁|deadlock", "自旋锁|spin lock|spinlock", "互斥锁|mutex", "轮询|round robin",
    "记分板|计分板|scoreboard", "操作数收集器|operand collector", "指令重放|重放指令|instruction replay",
    "写后读|raw", "读后写|war", "写后写|waw", "结构冒险|结构冲突|structural hazards",
    "寄存器文件|寄存器堆|register file", "寄存器|register|registers",
    "标量化|scalarization", "仿射变量|affine variable", "统一变量|一致变量|uniform variable",
    "一级缓存|一级高速缓存|l1", "二级缓存|二级高速缓存|l2", "高速缓存|缓存|cache",
    "内存分区单元|memory partition unit", "内存访问调度器|memory access scheduler",
)


def _compact(value):
    return "".join(re.findall("[a-z0-9一-鿿]+", unicodedata.normalize("NFKC", value).casefold()))


_ALIASES = {name: group.split("|") for group in _TERMS for name in group.split("|")}
_ALIAS_RE = re.compile("|".join(
    (r"(?<![a-z0-9_])" if name[0].isascii() else "")
    + re.escape(name).replace(r"\ ", r"[\s-]+")
    + (r"(?![a-z0-9_])" if name[-1].isascii() else "")
    for name in sorted(_ALIASES, key=len, reverse=True)
))
_FILLER = re.compile(
    r"为什么|是什么|有哪些|请说明|请简述|如何|怎样|什么|怎么|有关|下列|以下|哪个|哪项|正确|错误|说法|"
    r"区别|不同|作用|关系|描述|特点|定义|理解|解释|关于|请问|可以|是否|同一|[的与和及了在中是有或对吗]"
)
_STOP = set("the an of in on to for and or is are what how why does which by with from this".split())


def _query(query):
    q = unicodedata.normalize("NFKC", query[:800]).casefold()
    q = re.sub(r"(?<=[a-z])\s+(?=[一-鿿])", "", q)
    groups = {}

    def alias(m):
        name = re.sub(r"[\s-]+", " ", m[0])
        names = _ALIASES[name]
        groups.setdefault(names[0], (name, names))
        return " "

    rest = _FILLER.sub(" ", _ALIAS_RE.sub(alias, q))
    # 拆分前保留函数名和带下划线的标识符，避免以公共后缀匹配其他函数。
    for word in re.findall(r"[a-z_][a-z0-9_]*(?:\.[a-z0-9_]+)*|[一-鿿]+", rest):
        words = tokenize(word).split() if "一" <= word[0] <= "鿿" else [word]
        for w in words:
            if len(_compact(w)) > 1 and w not in _STOP:
                groups.setdefault(w, (w, [w]))
    return list(groups.values())[:40]


def _result(r, terms):
    text = r["text"]
    if len(text) > 900:
        # 长页选取命中术语最多的一段，保留原始字符和换行。
        chunks = [text[i:i+900] for i in range(0, len(text)-400, 450)]
        text = max(chunks, key=lambda c: len(terms.intersection(tokenize(c).split())))
    if r["kind"] in {"concept","notes"}:
        return {"id":r["id"],"kind":"course","url":"","label":r["filename"]+f" · 第{r['page']}段","text":text,"review":False}
    where = f"汇总第{r['merged_page']}页{r['half']}" if r["merged_page"] else {
        "pdf":"自备教材","supplement": "课程补充", "background": "背景资料", "textbook": "英文教材",
    }[r["kind"]]
    return {"id": r["id"], "kind": "course", "url": f"/page/{r['id']}",
            "label": f"{where} · {r['filename']}/第{r['page']}页", "text": text, "review": False}


def search_course(db, query, limit=5):
    """在使用 sqlite3.Row 的连接中检索。分数由 BM25、概念覆盖和精确命中共同决定。"""
    limit = min(50, int(limit))
    if limit <= 0 or not query.strip():
        return []
    page = re.fullmatch(r"(?:汇总)?第?\s*(\d{1,3})\s*页\s*([上下]?)", query.strip())
    if page:
        rows = db.execute("SELECT * FROM course_pages WHERE merged_page=? AND half LIKE ? ORDER BY id LIMIT ?",
                          (int(page[1]), page[2] or "%", limit))
        return [_result(r, set()) for r in rows]

    groups = _query(query)
    phrases = {tokenize(name) for _, names in groups for name in names}
    phrases.discard("")
    if not phrases:
        return []
    # tokenize 只输出字母、数字和汉字，加引号后原始输入不会被解释成 FTS 运算符。
    expr = " OR ".join(f'"{p}"' for p in sorted(phrases))
    rows = db.execute("""
        SELECT p.*, course_fts.tokens, bm25(course_fts) AS cost FROM course_fts
        JOIN course_pages AS p ON p.id=course_fts.rowid
        WHERE course_fts MATCH ? ORDER BY cost, p.id LIMIT 160
    """, (expr,)).fetchall()
    if not rows:
        return []
    concepts = [(" " + tokenize(q) + " ", [" " + tokenize(n) + " " for n in names])
                for q, names in groups]
    identifiers = [q for q, _ in groups if "_" in q or "." in q]
    terms = set(tokenize(query[:800]).split())
    ranked = []
    seen = set()
    for r in rows:
        doc = _compact(r["text"])
        if not doc or doc in seen:
            continue
        seen.add(doc)
        tokens = " " + r["tokens"] + " "
        heading = " " + tokenize(r["text"].partition("\n")[0][:88]) + " "
        matched = sum(1 if q in tokens else 0.9 if any(n in tokens for n in names) else 0
                      for q, names in concepts)
        title = sum(any(n in heading for n in names) for _, names in concepts)
        score = 0.40 * r["cost"] / rows[0]["cost"] + (0.42 * matched + 0.18 * title) / len(groups)
        if identifiers:
            literal = re.sub(r"\s+", "", r["text"].casefold())
            score *= 0.3 + 0.7 * sum(n in literal for n in identifiers) / len(identifiers)
        if r["kind"] != "lecture":
            score *= 0.75
        if re.search(r"③|\nIII\. |讲授内容", r["text"]) or r["text"].count("Ø") >= 3:
            score *= 0.35
        elif len(doc) < 45:
            score *= 0.65
        ranked.append((score, r))

    # 邻页只适度降权，保留相邻两页提供互补证据的可能。
    found = []
    used = set()
    while ranked and len(found) < limit:
        def adjusted(item):
            score, row = item
            m = row["merged_page"]
            if m and m in used:
                return score * 0.78
            return score * 0.92 if m and (m-1 in used or m+1 in used) else score
        item = max(ranked, key=adjusted)
        ranked.remove(item)
        used.add(item[1]["merged_page"])
        found.append(_result(item[1], terms))
    return found


def _pdftoppm():
    options = [
        os.getenv("PDFTOPPM"), shutil.which("pdftoppm"),
        "/opt/homebrew/bin/pdftoppm", "/usr/local/bin/pdftoppm", "/usr/bin/pdftoppm",
    ]
    for option in options:
        if option and Path(option).is_file() and os.access(option, os.X_OK):
            return str(option)
    raise RuntimeError("找不到 Poppler 的 pdftoppm，请设置 PDFTOPPM 为可执行文件的绝对路径")


@lru_cache(maxsize=12)
def course_image(filename, page):
    """只读取课件目录中的 PDF，返回第 page 页的 PNG 字节。页码从 1 开始。"""
    src = PDF_ROOT / filename
    if (src.name != filename or src.suffix.lower() != ".pdf" or src.is_symlink()
            or not src.is_file() or type(page) is not int or page < 1):
        raise ValueError("无效的课程文件或页码")
    result = subprocess.run([_pdftoppm(), "-f", str(page), "-l", str(page), "-singlefile",
                             "-scale-to", "1800", "-png", str(src)], capture_output=True, timeout=15)
    if result.returncode != 0 or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"无法渲染 {filename} 第 {page} 页")
    return result.stdout
