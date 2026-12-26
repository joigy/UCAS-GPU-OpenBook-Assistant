"""仅用新参数和随机顺序测试数组核对。避免试题编号、题库答案或选项顺序参与求解。"""
from fractions import Fraction as F
from itertools import permutations
from pathlib import Path
import random
import statistics
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from array_checks import solve
import choice_assistant
import engine
from evaluate import choice

def query(stem,options,multi=False):
    return ('【多选】' if multi else '【单选】')+stem+'\n'+'\n'.join(x+'. '+str(y) for x,y in zip('ABCDE',options))

class Arrays(unittest.TestCase):
    def setUp(self):
        self.rand=random.Random(8241)

    def expect(self,stem,yes,no):
        nums=[*yes,*no]
        self.assertEqual(len(nums),len(set(nums)))
        self.rand.shuffle(nums)
        letters=''.join(k for k,v in zip('ABCDE',nums) if v in yes)
        text=query(stem,nums,len(yes)>1)
        self.assertEqual(choice(solve(text) or ''),letters,text)
        return text

    def test_population(self):
        for _ in range(40):
            v=[self.rand.randrange(-40,80) for _ in range(self.rand.randrange(3,13))]
            var=F(statistics.pvariance(list(map(F,v))))
            s=f'求输入 {v} 的总体方差是多少？'
            q=self.expect(s,[var],[var-1,var+1,var+2])
            self.assertIsNone(solve(q.replace('总体方差','样本方差')))
            self.assertIsNone(solve(q.replace('输入','加权输入')))
            self.assertIsNone(solve(q.replace('总体方差','总体方差的两倍')))
            base=f'数据 {v}，归约结果与总体方差分别是多少？'
            fmt=lambda a,b:f'{a} 和 {b}'
            a=var*len(v)
            if var>0:
                self.expect(base,[fmt(a,var)],[fmt(a,a),fmt(var,var),fmt(a,var+1)])

    def test_median_iterations(self):
        for n in [3,5,7,9]:
            for delta in [-9,0,7,11]:
                xs=[self.rand.randrange(-40,40) for i in range(n)]
                v=F(statistics.median(xs))
                a=(v+delta)/2
                b=(a+delta)/2
                stem=f'初值 {xs}，每步执行 x ← x + 0.5×({delta}−x)。更新后求中位数，前两步结果？'
                self.expect(stem,[f'{a} 和 {b}'],[f'{a} 和 {b-1}',f'{a+2} 和 {b}',f'{a} 和 {b+2}'])

    def test_adjacent_equal(self):
        for n in range(2,42):
            keys=[self.rand.randrange(4) for _ in range(n)]
            vals=[self.rand.randint(-7,9) for _ in range(n)]
            starts=[0]+[i for i in range(1,n) if keys[i]!=keys[i-1]]+[n]
            out=[sum(vals[i:j]) for i,j in zip(starts,starts[1:])]
            stem=f'reduce_by_key 用加法，键 {keys}、值 {vals}。输出值序列？'
            q=self.expect(stem,[str(out)],[str([out[0]+1]+out[1:]),str(out+[7]),str(out+[1])])
            self.assertIsNone(solve(q.replace('用加法','先排序后用加法')))
            self.assertIsNone(solve(q.replace('加法','乘法')))

    def test_histogram(self):
        for _ in range(50):
            t=self.rand.choice([32,64,96,128,512])
            k=self.rand.randint(2,9)
            bins=self.rand.randint(3,39)
            s=f'一维 cub::BlockHistogram<int,{t},{k},{bins}> 有哪些正确陈述？'
            good=[f'每块处理 {t*k} 个样本',f'有效桶号为0到{bins-1}']
            bad=[f'每个线程贡献{k+1}个样本',f'输出包含{bins+1}个桶的计数']
            q=self.expect(s,good,bad)
            self.assertIsNone(solve(q.replace('一维','二维')))
            self.assertIsNone(solve(q.replace('正确','不正确')))
            self.assertIsNone(solve(q.replace(bad[1],'该算法是最快的')))
            s=f'直方图每块统计 {t*k} 个样本，共 {bins} 个桶。每块对每个全局桶只更新一次（含零值）。相对逐样本更新，合并后全局原子加次数为原来的多少？'
            ratio=F(bins,t*k)
            q=self.expect(s,[str(ratio)],[str(1/ratio),str(ratio*2),str(ratio/2)])
            self.assertIsNone(solve(q.replace('含零值','跳过零值')))

    def test_transfer_sizes(self):
        for dtype,size in [('half',2),('FP32',4),('float64',8),('uint8',1)]:
            for k in range(3,10):
                dims=[k,256,4]
                s=f'输入 a、b 和输出 c 均为形状 {dims} 的 {dtype} 张量。a、b 各读一次，c 写一次。有效流量是多少 KiB？'
                v=k*size
                q=self.expect(s,[f'{v*3} KiB'],[f'{v} KiB',f'{v*2} KiB',f'{v*4} KiB'])
                self.assertIsNone(solve(q.replace('各读一次','各读两次')))
                self.assertIsNone(solve(q.replace('KiB','KB')))
                self.assertIsNone(solve(q.replace('有效流量','有广播的有效流量')))
                cap=1024*k*size
                n=17*k
                for src,dst in [('Host','Device'),('Device','Host')]:
                    s=f'{src} 的 {n} 个 {dtype} 元素全部复制到容量为 {cap} 字节 {dst} 缓冲。按完整目标容量传参，aclrtMemcpy 的 destMax、count 和 kind 依次应为何值？'
                    direction=f'ACL_MEMCPY_{src.upper()}_TO_{dst.upper()}'
                    x=n*size
                    q=self.expect(s,[f'{cap}、{x}、{direction}'],[f'{x}、{cap}、{direction}',f'{cap}、{x}、ACL_MEMCPY_DEVICE_TO_DEVICE'])
                    self.assertIsNone(solve(q.replace('全部复制','仅复制一半')))

    def test_mdspan_and_mirror(self):
        for sym in ('j','idx','linear'):
            s=f'用 mdspan x(ptr,h,w) 连续行主序存储，线性下标 {sym} 的 (row, col) 如何计算？'
            choices=[f'row={sym}{a}x.extent({v}), col={sym}{b}x.extent({v})' for v in [0,1] for a,b in [('%','/'),('/','%')]]
            for arr in permutations(choices):
                q=query(s,arr)
                self.assertEqual(choice(solve(q) or ''),'ABCD'[arr.index(choices[-1])])
                self.assertIsNone(solve(q.replace('行主序','列主序')))
        s='按零基编号，一共 H 行，行 r 和同一列中哪个行号上下镜像？'
        self.expect(s,['H − (r + 1)'],['H-r+1','H/2','r+1'])
        self.assertIsNone(solve(query(s,['H-1-r','H-r-1','2*r'])))
        for w in [3,7,18,74,301]:
            text=f'行主序展平，每行宽 {w}。reduce_by_key 由非负下标 i 产生逐行相同的键。'
            self.expect(text,[f'i/{w}'],[f'i%{w}',f'(i+1)/{w}',f'i*{w}'])

    def test_tiles(self):
        for size,kind in [(4,'float'),(2,'half'),(1,'int8')]:
            for n in [32,48,320,496]:
                length=n*15
                s=f'每核 blockLength={length},tileNum=5,BUFFER_NUM=3。每轮处理 blockLength/tileNum/BUFFER_NUM 个 {kind}。哪些计算成立？'
                good=[f'每轮 {n} 个元素',f'每个输入队列的单个缓冲块至少容纳 {n*size} 字节的有效数据']
                q=self.expect(s,good,['共 5 轮',f'两个输入队列每个都分配三个块，只需合计{n*size*2}字节有效容量'])
                self.assertIsNone(solve(q.replace(str(length),str(length-1),1)))
                q=self.expect(s+'每轮元素数和轮数？',[f'{n}个元素，15轮'],[f'{n}个元素，5轮',f'{n+2}个元素，15轮'])

    def test_api(self):
        for mul in range(1,21):
            n=32*mul
            off=64*mul
            text=f'Ascend C 连续元素拷贝将 {n} 个 float 从 bufG 的元素偏移 {off} 搬到 tmpA，哪种调用正确？'
            q=self.expect(text,[f'DataCopy(tmpA,bufG[{off}],{n})'],[f'DataCopy(bufG[{off}],tmpA,{n})',f'DataCopy(tmpA,bufG[{off}],{n*4})'])
            self.assertIsNone(solve(q.replace('元素偏移','字节偏移')))
            self.assertIsNone(solve(q.replace('tmpA，','TmpA，')))
        for a,b,u,v in [('aclrtMalloc','aclrtMallocHost','aclrtFree','aclrtFreeHost'),
                         ('cudaMallocHost','cudaMalloc','cudaFreeHost','cudaFree')]:
            self.expect(f'分别调用 {a}、{b} 分配，依次用什么函数释放？',[f'{u}、{v}'],[f'{v}、{u}',f'{v}、{v}'])

    def test_reject(self):
        for s in ('总体方差为多少?','总体方差为多少 [1,2] [3,4]?','总体方差为多少 [1,2e3]?',
                  '总体方差为多少 [1,2²]?','总体方差的平方根是多少 [1,2,3]?',
                  '总体方差为多少 ['+'5,'*70+'1]?'):
            self.assertIsNone(solve(query(s,[1,2,3,4])))
        self.assertIsNone(solve(query('总体方差为多少 [1,3]？',[1,'1.0',2])))
        self.assertIsNone(solve(query('总体方差为多少 [1,3]？',[1,'1/0',2])))
        self.assertIsNone(solve(query('总体方差为多少 [1,3]？',[1,'(1).__class__',2])))

    def test_frontend_routes(self):
        with patch.object(engine,'local_models',return_value={}):
            q=query('输入 [1,3,5,7] 的总体方差是多少？',[3,4,5,6])
            for m in ('auto','study'):
                events=list(choice_assistant.ask(q,m))
                self.assertEqual(events[0]['route'],'本机公式核对')
                self.assertEqual(choice(events[1]['text']),'C')
                self.assertEqual(events[2]['type'],'done')
            self.assertEqual([e['type'] for e in choice_assistant.ask(q,'search')],['sources','done'])
            self.assertEqual(next(choice_assistant.ask('CA01','auto'))['route'],'扩展题匹配')
            with self.assertRaises(ValueError):list(choice_assistant.ask('','auto'))

if __name__=='__main__':unittest.main(verbosity=2)
