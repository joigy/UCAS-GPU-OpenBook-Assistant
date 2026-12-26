"""不依赖模型或题库的参数变换与拒答检查。"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from address_math import solve


class AddressChecks(unittest.TestCase):
    def expect(self,q,right,wrong):
        for first,last in [('D','C'),('A','B')]:
            result=solve(q,{right:first,wrong:last})
            self.assertIsNotNone(result,q)
            self.assertEqual(result[0],first)
            self.assertTrue(result[1])

    def test_dense_layout(self):
        self.expect('4×7 矩阵行主序存储，求 A[2][3] 的元素偏移。','17','14')
        self.expect('4x7 column-major matrix, zero-based offset of M(2,3)?','14','17')
        self.expect('4行7列，列优先，主维度为6，A[2,3] 元素偏移?','20','14')
        self.expect('4x7 FP16 row-major, lda=10, byte offset of M[2,3]?','46 bytes','23 bytes')
        for q in ['4x7 row-major lda=6 offset A[2,3]', '4x7 row-major offset A[4,1]',
                  '4x7 row-major with padding, offset A[2,3]', '4×7 列主序 A[1,3] 字节偏移']:
            self.assertIsNone(solve(q,{'17':'A','13':'B'}),q)

    def test_strides(self):
        q='Triton A_ptr + m*stride_am + k*stride_ak, stride_am=21, stride_ak=3, BLOCK_M=5, BLOCK_K=7. '
        self.expect(q+'Advance to next M tile, element increment?', '105','21')
        self.expect(q+'沿 K 方向推进一个块，前移多少元素?', '21','105')
        self.assertIsNone(solve(q+'next X tile increment?',{'21':'A','105':'B'}))
        self.assertIsNone(solve(q.replace('stride_ak=3','stride_ak=-3')+'next K tile increment?',{'21':'A','105':'B'}))

    def test_envelope(self):
        q='Rank 6 calls MPI_Send(src,9,MPI_INT,8,31,world). Which call at rank 8 receives the full message?'
        ok='MPI_Recv(dst,11,MPI_INT,6,31,world,&status);'
        for bad in ('11→8','6→8','31→6','world→other','MPI_INT→MPI_FLOAT'):
            self.expect(q,ok,ok.replace(*bad.split('→')))
        wildcard=ok.replace(',6,31,',',MPI_ANY_SOURCE,MPI_ANY_TAG,')
        self.expect(q,wildcard,ok.replace('11','4'))
        self.assertIsNone(solve(q,{ok:'A',wildcard:'B'}))
        self.assertIsNone(solve(q.replace('at rank 8','at rank 3'),{ok:'A',ok.replace('11','4'):'B'}))


if __name__=='__main__':
    unittest.main(verbosity=2)
