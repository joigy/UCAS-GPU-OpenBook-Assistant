"""独立的选择题参数回归集。只依赖标准库，不读取题号、原答案或答题代码。"""
from collections import Counter
import random
import struct

SEED = 20261226
COUNT = 10


def _fp32(x):
    return struct.unpack("!f", struct.pack("!f", x))[0]


def _vec(values):
    return "[" + ",".join(map(str, values)) + "]"


def _examples(r):
    lanes = r.choice([2, 4, 6, 8, 12, 16])
    rate = r.choice([2.5, 5.0, 6.25, 7.5, 10.0, 12.5])
    payload = lanes * rate * (8 / 10) / 8
    yield "link", (
        f"A hypothetical full-duplex serial GPU link has {lanes} lanes. Each lane transmits "
        f"{rate} Gbit/s of raw bits in each direction using 8b/10b encoding. Ignoring other "
        "overhead, what is the one-way payload rate in decimal GB/s?"
    ), [f"{payload*k:g}" for k in (1, 2, 1.25, 0.5)]

    t = r.randrange(2, 17) * 4
    intensity = (2 * t**3) // (2 * t**2 * 4)
    yield "intensity", (
        f"某分块矩阵乘的一轮计算从全局内存各读取一次 {t}×{t} 的 A 子块和 B 子块，元素为 4 字节 FP32。"
        f"计算 {t}×{t} 个输出的部分和，每个输出执行 {t} 次乘加，每次乘加按 2 FLOP 计。"
        "仅计本轮 A、B 的读流量，算术强度是多少？"
    ), [f"{intensity*k:g} FLOP/B" for k in (1, 2, 0.5, 4)]

    a = 2 ** r.randint(24, 29)
    b = r.randint(1, 23)
    c = -a
    left = int(_fp32(_fp32(a + b) + c))
    right = int(_fp32(_fp32(a + c) + b))
    yield "fp32", (
        "所有加法均按 IEEE 754 binary32 逐步舍入到最近值，中点取偶，禁止重排和额外精度。"
        f"设 a={a}、b={b}、c=−{a}。表达式 (a+b)+c 与 (a+c)+b 依次得到什么？"
    ), [f"{x} 与 {y}" for x, y in ((left, right), (left+1, right), (left, 0), (right+1, right+1))]

    rows = [[r.randrange(1, 64) * 4 for _ in range(3)] for _ in range(3)]
    total = sum(x for row in rows[:2] for x in row[:2])
    yield "blur", (
        "灰度图像前三行依次为 " + "、".join(map(_vec, rows)) + "。用半径 1 的方形均值滤波计算"
        "左上角像素，窗口含中心点，仅累计图像内的像素，分母为实际累计个数。输出值是多少？"
    ), list(map(str, (total//4, total//9, total//4-1, total//4+1)))

    x = [r.randint(1, 9), -r.randint(1, 9), r.randint(1, 9)]
    y = [r.randint(-9, 9) for _ in x]
    alpha = r.choice([-5, -4, -3, -2, 2, 3, 4, 5])
    yield "transform", (
        "执行 thrust::transform(x.begin(), x.end(), y.begin(), y.begin(), "
        f"{alpha}.0f * _1 + _2)，其中 _1、_2 分别引用两个输入序列的当前元素。"
        f"若 x={_vec(x)}、y={_vec(y)} 且两者不重叠，执行结束时 y 为多少？"
    ), [_vec(k*u+v for u,v in zip(x,y)) for k in (alpha, -alpha, 1, 0)]

    threads = r.choice([1024, 1536, 2048])
    blocks = r.choice([4, 8, 16])
    mem = r.choice([32, 48, 64, 96])
    regs = r.choice([32768, 65536])
    t = r.choice([64, 128, 192, 256, 384, 512])
    smem = r.randint(4, 18)
    per = r.choice([16, 24, 32, 48, 64])
    active = min(threads//t, blocks, mem//smem, regs//(per*t))
    percent = 100*active*t/threads
    # 只选能用有限小数精确表达的比例。
    if (1000*active*t) % threads == 0:
        choices = [percent] + r.sample([p for p in (6.25, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100)
                                        if p != percent], 3)
        yield "occupancy", (
            f"某 SM 上限为 {threads} 个线程、{blocks} 个线程块、{mem} KiB 共享内存和 {regs} 个寄存器。"
            f"每块 {t} 个线程，使用 {smem} KiB 共享内存，每线程用 {per} 个寄存器。warp 大小为 32，"
            "忽略资源分配粒度，任务充分。按驻留 warp 数除以最大 warp 数计算，理论占用率是多少？"
        ), [f"{p:g}%" for p in choices]

    b = r.randint(4, 21)
    t = 32*r.randint(1, 14) + r.randint(1, 22)
    w = b*((t+31)//32)
    yield "warps", (
        f"A 1D CUDA grid launches {b} blocks of {t} threads. A warp has 32 lanes. "
        "Counting partially filled warps, how many distinct warps are formed over the entire grid?"
    ), list(map(str, (w, (b*t+31)//32, b*(t//32), w+1)))

    n = r.randint(3, 12)
    h, k, d = r.sample(range(1, 11), 3)
    # 每一段只能在上游完成且本阶段的引擎空闲时开工。
    ready = [0, 0, 0]
    for _ in range(n):
        for j, duration in enumerate((h, k, d)):
            ready[j] = max(ready[j], ready[j-1] if j else 0) + duration
    yield "pipeline", (
        f"{n} independent chunks go through H2D copy, kernel execution and D2H copy, taking "
        f"{h}, {k} and {d} ms per chunk respectively. Each stage has one dedicated engine, different "
        "stages may overlap perfectly, and there are enough buffers. From an empty pipeline, "
        "what is the minimum time for all chunks to finish?"
    ), [f"{v} ms" for v in (ready[2], n*max(h,k,d), n*(h+k+d), ready[2]-1)]

    m, n = r.randint(5, 32), r.randint(4, 20)
    ld = m+r.randint(1, 8)
    i, j = r.randrange(1, m), r.randrange(1, n)
    yield "column", (
        f"A dense {m}×{n} matrix is stored in column-major order with a leading dimension of {ld} "
        f"elements, including padding. Which zero-based element offset corresponds to A[{i},{j}], "
        "where the first index is the row?"
    ), list(map(str, (ld*j+i, m*j+i, n*i+j, ld*j+i+1)))

    pitch = r.randint(5, 20)*32
    width = pitch//4-r.randint(2, 7)
    i, j = r.randint(2, 15), r.randrange(1, width)
    yield "pitch", (
        f"A row-major device array contains {width} floats per logical row. Adjacent row starts "
        f"are {pitch} bytes apart, and sizeof(float) is 4 bytes. What is the byte offset of "
        f"element [{i}][{j}] from the base, using zero-based indices?"
    ), list(map(str, (i*pitch+4*j, i*pitch+j, 4*(i*width+j), i*pitch//4+j)))

    src, dst = r.sample(range(8), 2)
    count, tag = r.randint(3, 24), r.randint(11, 97)
    calls = [(src, tag, count+r.randint(0, 5)), (dst, tag, count), (src, tag+1, count), (src, tag, count-1)]
    yield "mpi", (
        f"在通信域 comm 内，进程 {src} 执行 MPI_Send(buf, {count}, MPI_FLOAT, {dst}, {tag}, comm)。"
        f"进程 {dst} 有足够的接收空间，s 为有效状态指针。下列哪个调用能匹配这条消息并完整收下数据？"
    ), [f"MPI_Recv(x, {c}, MPI_FLOAT, {s}, {t}, comm, s)" for s,t,c in calls]

    k = r.choice([8, 16, 32, 64])
    stride = r.randrange(5, 65)*16
    yield "triton_stride", (
        "Triton 分块矩阵乘中，B 的地址表达式为 b_ptr + k*stride_bk + n*stride_bn。"
        f"当前 stride_bk={stride}，stride_bn=1，BLOCK_SIZE_K={k}。固定 n，推进到下一块 K 时，"
        "同一块内相对位置的指针应前移多少个元素？"
    ), list(map(str, (stride*k, stride, k, stride*k*4)))


def cases():
    """返回可重复遍历的 (类别及序号, 完整题目, 正确选项字母) 列表。"""
    r = random.Random(SEED)
    seen, result, counts = set(), [], Counter()
    for _ in range(200):
        for label, stem, choices in _examples(r):
            if counts[label] >= COUNT or stem in seen or len(set(choices)) != 4:
                continue
            seen.add(stem)
            counts[label] += 1
            expected = choices[0]
            r.shuffle(choices)
            options = [f"{letter}. {v}" for letter, v in zip("ABCD", choices)]
            query = "\n".join(["【单选】" + stem, *options])
            result.append((f"{label}-{counts[label]:02}", query, "ABCD"[choices.index(expected)]))
        if len(counts) == 12 and min(counts.values()) == COUNT:
            return result
    raise RuntimeError(f"未能生成足够的不重复样本：{counts}")


if __name__ == "__main__":
    trials = cases()
    assert trials == cases()
    assert len({q for _, q, _ in trials}) == len(trials)
    assert all(len(q.splitlines()) == 5 and a in "ABCD" for _, q, a in trials)
    print(len(trials), Counter(name.rsplit("-", 1)[0] for name, _, _ in trials))
