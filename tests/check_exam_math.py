"""校验新计算逻辑。构造随机参数和反例，不读原题和答案表。"""
from itertools import permutations
from pathlib import Path
import random
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from exam_math import check,rectangle
from option_math import number,formula
import simt_trace
from evaluate import choice

def question(stem,options,multi=False):
    return ('【多选】' if multi else '【单选】')+stem+'\n'+'\n'.join(l+'. '+str(x) for l,x in zip('ABCDE',options))

class MoreMath(unittest.TestCase):
    def test_guard(self):
        for val in ('1**8','2^4','1//2','1/0','1/0.0','100000000000000','+2'*35,'(lambda:5)()',
                    '1,00','1+1j','i+1','4+len(123)','2.0.real','x[3]','2%1','1+True','4<<1'):
            with self.assertRaises((ValueError,ZeroDivisionError)):number(val)
        self.assertEqual(number('1,024 − (3 × 8) / 2'),1012)
        self.assertEqual(number('0.1+0.2'),number('0.3'))
        self.assertEqual(number('2x(5 + 3)'),16)

    def test_polynomials(self):
        opts={'(m-1)*(2n + m - 1)':'A','n x n':'B','n*n*m*m':'C','m-1':'D'}
        self.assertEqual(formula('(n+m-1)*(n+m-1)-n*n',opts,'')[0],'A')
        self.assertIsNone(formula('m-1',dict(opts,**{'m + 1 - 2':'E'}),''))

    def test_rectangles_vs_full_grid(self):
        rnd=random.Random(7704)
        for _ in range(360):
            w,h,bx,by,warp=(rnd.randint(1,n) for n in [75,63,19,18,32])
            x,y,warps,divergence=rectangle(w,h,bx,by,warp)
            hits=total=0
            for r in range(0,h,by):
                for c in range(0,w,bx):
                    flags=[[i+c<w and j+r<h for i in range(bx)] for j in range(by)]
                    flags=sum(flags,[])
                    for i in range(0,bx*by,warp):
                        total+=1
                        hits+=len(set(flags[i:i+warp]))==2
            self.assertEqual((warps,divergence),(total,hits))
        for inp in [(1,1,32,33),(0,1,1,1),(100,99,0,10),(2,2,2,2,0)]:
            with self.assertRaises(ValueError):rectangle(*inp)

    def test_array_boundary(self):
        for n in [1,31,32,33,64,65,109,257,1024,9983]:
            for b in (32,48,96,128,512):
                text=f'For a vector addition, the vector length is {n}, each thread calculates one output element, and the thread block size is {b} threads. How many warps have divergence due to the boundary check on vector length?'
                v=int(n%b!=0 and n%b%32!=0)
                for opts in permutations([0,1,2]):
                    self.assertEqual(choice(check(question(text,opts)) or ''),'ABC'[opts.index(v)])
                self.assertIsNone(check(question(text.replace('one output','two output'),[1,0,2])))
                self.assertIsNone(check(question(text,[1,0,2],True)))
                self.assertIsNone(check(question(text.replace('warps','warps without a stride'),[1,0,2])))
                self.assertIsNone(check(question(text,[0,1,'1+0','1−1'])))

    def test_convolution(self):
        rnd=random.Random(7264)
        for _ in range(90):
            n=rnd.randrange(5,20)
            m=rnd.choice([1,3,5])
            a=[rnd.randint(-9,9) for v in range(n)]
            b=[rnd.randint(-9,9) for v in range(m)]
            index=rnd.randrange(n)
            pad=[0]*(m//2)
            values=pad+a+pad
            expected=sum(v*u for u,v in zip(values[index:index+m],b))
            s='Consider performing a 1D convolution on array N = {'+','.join(map(str,a))+'} with mask M = {'+','.join(map(str,b))+'}. What is the resulting P['+str(index)+']?'
            opts=[expected+i for i in range(-2,2)]
            rnd.shuffle(opts)
            self.assertEqual(choice(check(question(s,opts)) or ''),'ABCD'[opts.index(expected)])
            self.assertIsNone(check(question(s.replace('1D','valid 1D'),opts)))
            self.assertIsNone(check(question(s.replace('1D','stride 2 1D'),opts)))
            self.assertIsNone(check(question(s.replace('1D','flipped 1D'),opts)))

    def test_resource_tie(self):
        t='The SM can take up to 1024 threads and up to 8 thread blocks. Which gives the largest number of threads?'
        self.assertIsNone(check(question(t,['128 threads per block','256 threads per block'])))
        self.assertEqual(choice(check(question(t,['64 threads per block','256 threads per block']))),'B')
        self.assertIsNone(check(question(t+' Consider shared memory.',['64 threads per block','256 threads per block'])))

    def test_simt(self):
        code="""Warp size = 4.
int K = 3;
void example() {
int i = threadIdx.x; // A
if (i < K) { // PC B
    if (i % 2 == 0) { // PC C
    } else { // PC D
    } // PC E
} else { // PC F
}
__syncthreads(); // PC G
}
"""
        def ask(t,opts,prefix=code,multi=False):
            return choice(simt_trace.check(question(prefix+t,opts,multi)) or '')
        self.assertEqual(ask('执行 PC = D 时活跃掩码是什么？',['0010','0100']),'B')
        self.assertEqual(ask('若 K = 1，执行 PC = F 时活跃掩码是什么？',['0111','0100']),'A')
        self.assertEqual(ask('How many instructions lead to divergence?',[0,1,2]),'C')
        self.assertEqual(ask('Which instructions are Reconvergence PC?',list('ABEG'),multi=True),'CD')
        self.assertFalse(ask('执行 PC = D 时活跃掩码是什么？',['0010','0100'],code.replace('// PC C','// PC C\nreturn;')))
        self.assertFalse(ask('从右到左写出执行 PC = D 时的活跃掩码。',['0010','0100']))
        self.assertFalse(ask('执行 PC = D 时活跃掩码是什么？',['0010','0100'],code.replace('i % 2','i % 0')))
        self.assertFalse(ask('执行 PC = D 时活跃掩码是什么？',['0010','0100'],code.replace('if (i < K)','while (i < K)')))
        self.assertFalse(ask('执行 PC = D 时活跃掩码是什么？',['0010','0100'],code.replace('K = 3','K = 4').replace('i < K','i++ < K')))

if __name__=='__main__':unittest.main(verbosity=2)
