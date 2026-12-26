"""变参、换序、无唯一数值结果和异常语法回归。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vector_math import solve


class CheckVectorMath(unittest.TestCase):
    def test_transform(self):
        q = 'a={1,2,3}，b=[5,4,3]，thrust::transform(b.begin(),b.end(),a.begin(),z.begin(),(_1-2.5f*_2)*2)，求 z'
        self.assertEqual(solve(q, {'[4,6,8]':'A','[5,-2,-9]':'B'})[0], 'B')
        self.assertIsNone(solve(q.replace('2.5f','foo()'), {'[4,6,8]':'A','[5,-2,-9]':'B'}))
        self.assertIsNone(solve(q.replace('2.5f','_1/0'), {'[4,6,8]':'A','[5,-2,-9]':'B'}))

    def test_mean(self):
        q='图像 [[1,2,3],[4,5,6],[7,8,9]]，3×3 均值滤波窗口，右下角越界补零'
        self.assertEqual(solve(q, {'3.111111':'A','7':'B'})[0], 'A')
        self.assertEqual(solve(q.replace('越界补零','只计有效像素'), {'3.111111':'A','7':'B'})[0], 'B')
        self.assertIsNone(solve(q.replace('补零','镜像'), {'3.111111':'A','7':'B'}))

    def test_layer(self):
        q='层归一化 x=[-1,1]，epsilon=3，gamma=4，beta=2'
        self.assertEqual(solve(q, {'[-2,2]':'A','[0,4]':'C'})[0], 'C')
        self.assertIsNone(solve(q, {'[0.0,4.00]':'A','[0,4]':'C'}))
        self.assertIsNone(solve(q.replace('-1','1').replace('epsilon=3','epsilon=0'), {'[0,0]':'A','[2,2]':'B'}))


if __name__ == '__main__':
    unittest.main()
