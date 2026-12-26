"""使用合成新参数检验辅助算式，运行不需要模型。"""
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from calculations import numeric_hints

def calc(q):
    return ' '.join(numeric_hints(q))

class Numeric(unittest.TestCase):
    def test_offsets(self):
        rng=random.Random(826)
        for _ in range(72):
            a,b=rng.randint(1,16),rng.randint(1,16)
            i,j,u,v=rng.randint(0,20),rng.randint(0,20),rng.randrange(a),rng.randrange(b)
            width=512
            query=f'线程块大小为 ({a},{b})，blockIdx=({i},{j})，threadIdx=({u},{v})，行主序宽{width}'
            want=width*(j*b+v)+i*a+u
            self.assertIn(f'={want}。',calc(query))

    def test_banks(self):
        for n in [8,16,32]:
            for stride in [1,2,3,4,5,6,8,16,31,32]:
                query=f'{n}个bank，32 个 lane 读字地址 {stride}*i+7'
                ids=[(stride*i+7)%n for i in range(32)]
                self.assertIn(f'需{max(ids.count(j) for j in set(ids))}轮',calc(query))

    def test_coverage(self):
        for skip in range(32):
            q=f'各读取一个4字节数据，数组元素i+{skip}，i从0到31，统计32字节区段'
            self.assertIn(f'覆盖{len({i//8 for i in range(skip,skip+32)})}个段',calc(q))

    def test_stencil_and_fft(self):
        self.assertIn('=130个不同输入',calc('卷积核宽3、高5，输出块宽11、高6'))
        self.assertIn('=257 个复数',calc('512 real samples, R2C'))
        self.assertIn('=17 个复数',calc('33 real samples, R2C'))

    def test_no_execution(self):
        for query in ['代码含有 foo()，只读', 'lane i read all.', 'B. 512\nA. arange(0,8) offsets < 33',
                      'double x = 1e2000;', 'arange(0,0) offsets<100', '32个bank，32个lane读字地址0*i+1']:
            self.assertFalse(calc(query))

    def test_sm_and_tiles(self):
        self.assertIn('最后一块有效13个',calc('offsets < 205, tl.arange(0,64)'))
        self.assertIn('沿K迭代5轮',calc('A[35,33] B[33,13] 8x8 tiles'))
        self.assertIn('=5块',calc('32 threads/warp,65536 registers/SM,Maxnreg=48,num_warps=8'))

    def test_control(self):
        self.assertIn('最近的严格后支配点是 Z',calc('CFG immediate post-dominator: A→X, A→Y, X→Z, Y→Z, Z→Exit'))
        self.assertEqual(calc('CFG 后支配 A→X, A→Y'),'')
        for n in range(1,8):
            s=calc(f'''warp size of 8
int N={n};
int t=threadIdx.x; // A
if (t<N) {{ // B
}} else {{ // C
}}
__syncthreads(); // D
active mask''')
            self.assertIn('C='+'0'*n+'1'*(8-n),s)
            self.assertIn('D=11111111',s)

if __name__=='__main__':unittest.main(verbosity=2)
