"""用新参数和选项置换回归程序校验分支，不需要模型或题库。"""
from pathlib import Path
import sys
import unittest
from itertools import permutations

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify_options import verify

def item(stem, choices):
    return stem+'\n'+'\n'.join(f'{label}. {choice}' for label,choice in zip('ABCD',choices))

class Verify(unittest.TestCase):
    def test_new_banks(self):
        for n in (2,4,8,16):
            for r in range(4,8):
                s=f'单选 bank=(寄存器编号+warp 编号) mod {n}。warp 7 读取 R{r}，哪个请求落在同一个 bank？'
                for a in (1,2,3,4):
                    good=f'warp {a} 读取 R{r+7-a}'
                    bad=f'warp {a} 读取 R{r+8-a}'
                    for choices in permutations([bad,good]):
                        self.assertTrue(verify(item(s,choices)).endswith('AB'[choices.index(good)]))

    def test_bytes(self):
        for step in (1,2,4):
            for start in (0,5,16):
                s=f'全部各读取一个 4 字节整数，基址按 64 字节对齐，数组元素 {step}*i+{start}，i 从 0 到 15。32 字节区段共几个？'
                n=len({(4*(step*i+start))//32 for i in range(16)})
                self.assertTrue(verify(item(s,[n+1,n,n+2,n+3])).endswith('B'))
                self.assertIsNone(verify(item(s.replace('64 字节对齐','16 字节对齐'),[n+1,n])))

    def test_memcpy(self):
        s='多选：主机的输入为M个double，位于h_in，输出为M个double，结果回到h_out。设备d_in和d_out，哪些方向正确？'
        opts=['cudaMemcpy(h_out,d_out,M*sizeof(double),cudaMemcpyDeviceToHost)',
              'cudaMemcpy(d_in,h_in,M*sizeof(double),cudaMemcpyDeviceToHost)',
              'cudaMemcpy(d_in,h_in,M*sizeof(double),cudaMemcpyHostToDevice)']
        for choices in permutations(opts):
            self.assertTrue(verify(item(s,choices)).endswith(''.join(k for k,o in zip('ABC',choices) if o!=opts[1])))
        self.assertIsNone(verify(item(s.replace('正确','不正确'),opts)))
        self.assertIsNone(verify(item(s.replace('M个double','M个int'),opts)))

    def test_refuse_to_force(self):
        self.assertIsNone(verify(item('缺参数，请问占用率？',['a','b'])))
        self.assertIsNone(verify(item('同一bank，4个bank，warp 1 读取 R1。',['warp 2 读取 R0','warp 0 读取 R3'])))
        self.assertIsNone(verify('相邻的线程发生银行冲突吗？'))

if __name__=='__main__':unittest.main(verbosity=2)
