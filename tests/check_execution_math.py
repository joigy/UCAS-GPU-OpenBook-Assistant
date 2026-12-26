"""以独立构造题核对公式、换序和拒答。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from execution_math import solve


class TestExecution(unittest.TestCase):
    def test_occupancy(self):
        stem = 'SM 支持 2048 个线程、32 个线程块、64 KiB 共享内存和 65536 个寄存器。每块 128 个线程，使用 8 KiB 共享内存，每线程用 32 个寄存器，忽略资源分配粒度。占用率？'
        options = {'25%':'C','50%':'A','100%':'D'}
        self.assertEqual(solve(stem,options)[0],'A')
        self.assertEqual(solve(stem.replace('8 KiB','16 KiB'),options)[0],'C')
        self.assertIsNone(solve(stem.replace('128','0'),options))

    def test_grid(self):
        stem='A CUDA grid launches 7 blocks of 33 threads. How many total warps?'
        self.assertEqual(solve(stem,{'14':'B','8':'D'})[0],'B')
        self.assertIsNone(solve(stem.replace('33','0'),{'0':'C','1':'D'}))
        self.assertEqual(solve('图像 35×33，线程块 16×16，边界判断发生分歧的 warp 数？',{'24':'D','19':'A'})[0],'A')

    def test_convolution(self):
        stem='一维卷积，卷积核宽度为 7，步长 2。连续 5 个输出的读取次数比？'
        self.assertEqual(solve(stem,{'7/3':'A','5/2':'C'})[0],'A')
        self.assertEqual(solve(stem.replace('步长 2','步长 9'),{'1':'B','2':'C'})[0],'B')
        self.assertIsNone(solve(stem.replace('步长 2','步长 0'),{'0':'A','5':'C'}))

    def test_pipeline(self):
        stem='Three chunks in an empty pipeline. Stages take 5, 2 and 3 ms. They may overlap perfectly.'
        self.assertEqual(solve(stem,{'15 ms':'B','20 ms':'C'})[0],'C')
        self.assertIsNone(solve(stem.replace('5, 2','5, 0'),{'12 ms':'B','18 ms':'A'}))
        self.assertIsNone(solve(stem,{'20 ms':'B','0.02 s':'C'}))


if __name__=='__main__':
    unittest.main()
