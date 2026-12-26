"""只用合成变参算式检查解题模块，不使用题库和模型。"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from numerics import solve


class NumericCases(unittest.TestCase):
    def check(self, question, right, distractor):
        for label,other in [('A','B'), ('B','A')]:
            result=solve(question,{right:label,distractor:other})
            self.assertIsNotNone(result,question)
            self.assertEqual(result[0],label)
            self.assertTrue(result[1])

    def test_bit_fields(self):
        self.check('共24位,指数与双精度相同,符号、指数和尾数为?', '1, 11, 12','1,8,15')
        self.check('IEEE binary16 sign, exponent and explicit fraction?', '(1,5,10)','(1,8,7)')
        self.assertIsNone(solve('8 bits, same exponent as binary64, fraction?',{'1,11,0':'A','1,11,1':'B'}))

    def test_float_add(self):
        self.check('FP32 nearest even x=2^25,y=2,z=-2^25. (x+z)+y and (x+y)+z?', '2 and 0','0 and 2')
        self.check('单精度最近偶数舍入 a=33554432,b=3,c=-33554432。a+(b+c) 与 (a+b)+c','4 与 4','3 与 4')
        self.assertIsNone(solve('fp32 向零舍入 x=1,y=2,z=3,(x+y)+z',{'6':'A','5':'B'}))

    def test_matmul(self):
        self.check('GEMM arithmetic intensity. Only read A 12x4 and B 4x6 once, FP16, 2 FLOPs per FMA.',
                   '4 FLOP/B','8 FLOP/B')
        self.check('16×16 分块矩阵乘,仅计读取两输入子块,每元素8字节,每次乘加1 FLOP,算术强度?', '1','2')
        self.assertIsNone(solve('算术强度 16×16, FP32, 2 FLOP, 计入写回',{'2':'A','4':'B'}))

    def test_bandwidth(self):
        self.check('4条通道,每条 10 Gbit/s, 64b/66b 编码,单向速率 GB/s?', '4.84848485','9.69')
        self.check('two lanes, 25 Gbps per lane, 8b/10b coding, both directions combined GB/s?', '10','5')
        self.assertIsNone(solve('two lanes at 20 Gbps per lane,8b/10b encoding',{'4':'A','8':'B'}))
        self.assertIsNone(solve('three lanes, 10 Gbps per lane,8b/10b encoding, one-way GB/s',{'3':'A','3.0':'B'}))


if __name__=='__main__':
    unittest.main(verbosity=2)
