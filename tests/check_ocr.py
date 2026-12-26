"""不需要摄像头、Ollama 或监听端口。对照片输入边界、布局与回退做回归。"""
from email.message import Message
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import paper_ocr as ocr
from server import Handler, PORT
from ocr.compare import check
from contextlib import closing
import engine


def line(text,y=.05,x=.04,w=.9,h=.06,tilt=0):
    return dict(text=text,box=[x,y,w,h],confidence=1,tilt=tilt)


def sheet(*texts):
    return dict(width=1080,height=800,zh=[line(t,.04+.09*i) for i,t in enumerate(texts)])


class PaperText(unittest.TestCase):
    def test_options_and_numbers(self):
        d=sheet('3.【多选】当 x = 2³，a[3] <= 0x1f 时？','A. 32   B. 0.45  C. -8   D. 3×10⁻²')
        parsed=ocr.format_result(d)
        self.assertEqual(parsed["text"],'【多选】当 x = 2³，a[3] <= 0x1f 时？\nA. 32\nB. 0.45\nC. -8\nD. 3×10⁻²')
        self.assertTrue(parsed["raw"].startswith("3."))
        self.assertEqual(parsed["labels"],"ABCD")

    def test_order_and_missing(self):
        for text,labels in [('（Ａ）对 （Ｃ）错','AC'),('A. 32 C. 31 B. 30 D. 29','ACBD'),('A. 0','A')]:
            result=ocr.format_result(sheet('【单选】线程数是多少？',text))
            self.assertEqual(result["labels"],labels)
            self.assertIn("顺序异常",result["warnings"][0])
        missing=ocr.format_result(sheet("【单选】线程数是多少？"))
        self.assertTrue(missing["warnings"])
        self.assertNotIn('A.',missing['text'])

    def test_layout(self):
        d=sheet()
        d["zh"]=[line("A. 25%",.32,.03,.15),line("C. 75%",.352,.48,.15),
                 line("题目？",.01,.02,.85,.15,.075),line("D. 100%",.37,.71,.18),line("B. 50%",.336,.25,.15)]
        self.assertEqual(ocr.format_result(d)["text"],'题目？\nA. 25%\nB. 50%\nC. 75%\nD. 100%')

    def test_no_duplicate_overlay(self):
        d=sheet('一个 block 有 256 个线程，求 warp 数？','A. 7','B. 8')
        d['en']=[line('block 256',.041,.25,.3),line('A. 7',.131),line('B. 8',.221)]
        t=ocr.format_result(d)
        self.assertEqual(t["text"].count("256"),1)
        self.assertEqual(t["labels"],"AB")

    def test_matrix_names_not_choices(self):
        text="主机提供输入矩阵 A、B，循环覆盖 C。"
        t=ocr.format_result(sheet(text,"A. x","B. y"))
        self.assertEqual(t["labels"],"AB")
        self.assertTrue(t["text"].startswith(text))

    def test_confirmed_label(self):
        d=sheet("题目？","A. a","B. b","G. 第三个选项","D. d")
        second=sheet("题目？","A. a","B. b","C. 第三个选顶","D. d")
        t=ocr.format_result(d,second=second)
        self.assertEqual(t["labels"],"ABCD")
        self.assertIn('C. 第三个选项',t['text'])
        self.assertIn('G. 第三个选项',t['raw'])
        self.assertIn("G. 第三个选项",t['review'][0]['alternatives'])
        self.assertEqual(ocr.format_result(d)['labels'],"ABGD")
        self.assertEqual(ocr.format_result(sheet("A. 1","B2","C. 3"))["labels"],"ABC")

    def test_disputed_numbers_preserved(self):
        d=sheet("i<15 且 x=32","A. 5","B. 6")
        alt=sheet("i<16 且 x=32","A. 3","B. 8")
        t=ocr.format_result(d,second=alt)
        self.assertEqual(t["text"],"i<15 且 x=32\nA. 5\nB. 6")
        self.assertIn('i<16 且 x=32',t['review'][0]['alternatives'])

    def test_reading_direction(self):
        import math
        d=sheet()
        d["zh"]=[line(t,y,.12+.16*i,.11,.93-y,-math.pi/2)
                 for i,(t,y) in enumerate([('题目？',.35),('A. a',.68),('B. bb',.43),('C. ccc',.13)])]
        r=ocr.format_result(d)
        self.assertEqual((r["turns"],r["labels"]),(1,"ABC"))
        self.assertEqual(ocr.format_result(d,auto_rotate=False)["turns"],0)

    def test_review_preserves_neighbours(self):
        d=sheet()
        d["zh"]=[line("A. O",.4,.11,.15),line("B. 1",.4,.38,.15)]
        d["en"]=[line("A. 0",.4,.11,.15),line("B. 1",.4,.38,.15)]
        r=ocr.format_result(d)
        self.assertEqual(r["labels"],"AB")
        self.assertIn("B. 1",r["review"][0]["alternatives"][0])

    def test_no_unasked_correction(self):
        d=sheet("0.75 的补码表示是什么？","A. O","B. 0")
        result=ocr.format_result(d)
        self.assertEqual(result["text"],"0.75 的补码表示是什么？\nA. O\nB. 0")
        self.assertTrue(result["review"])
        self.assertEqual(ocr.format_result(sheet("3.14 × 2","i % 2 != 0"))["text"],"3.14 × 2\ni % 2 != 0")

    def test_language_disagreement(self):
        d=sheet('【单选】下面程序输出什么？','if （1 >= 16） ｛','A. -1 B. 0')
        d["en"]=[line('[*] @@#',.04),line('if (i >= 16) {',.13)]
        result=ocr.format_result(d)
        self.assertTrue(result['text'].startswith("【单选】"))
        self.assertIn("if (i >= 16) {",result['text'])
        self.assertIn('1 >= 16',result['raw'])
        self.assertTrue(result['review'][0]['alternatives'])
        self.assertIn('括号未配对',result['warnings'][0])
        self.assertNotIn('}',result['text'])

    def test_two_questions(self):
        d=sheet("1. 【单选】甲？","A. 0","B. 1","2. 【多选】乙？","A. 3","B. 5")
        result=ocr.format_result(d)
        self.assertTrue(result["multi"])
        self.assertEqual(result["blocks"],["【单选】甲？\nA. 0\nB. 1","【多选】乙？\nA. 3\nB. 5"])

    def test_empty_and_unsafe(self):
        with self.assertRaises(ocr.ScanError):
            ocr.format_result(sheet())
        for data in [b"",b"<svg/>",b"https://example.org/photo",b"/tmp/image.png"]:
            with self.assertRaises(ocr.ScanError),patch("subprocess.run",side_effect=AssertionError):
                ocr.observe(data)
        with self.assertRaises(ocr.ScanError):
            ocr.observe(ocr.PNG, "en,custom")

    def test_short_vision_interruption(self):
        fail=subprocess.CompletedProcess([],4,b'',b'Vision error 9')
        success=subprocess.CompletedProcess([],0,b'{"zh":[],"en":[]}',b'')
        with patch("paper_ocr._executable",return_value=ocr.BINARY),patch("subprocess.run",side_effect=[fail,success]) as call:
            self.assertEqual(ocr.observe(ocr.PNG),dict(zh=[],en=[]))
            self.assertEqual(call.call_count,2)
            self.assertEqual(call.call_args_list[0].kwargs['input'],call.call_args_list[1].kwargs['input'])
            self.assertLess(call.call_args_list[1].kwargs['timeout'],50)
        with patch("paper_ocr._executable",return_value=ocr.BINARY),patch("subprocess.run",return_value=fail) as call:
            with self.assertRaises(ocr.ScanError) as error:
                ocr.observe(ocr.PNG)
            self.assertEqual(error.exception.status,503)
            self.assertEqual(call.call_count,2)

    def test_invalid_image_not_retried(self):
        failed=subprocess.CompletedProcess([],2,b'',b'')
        with patch("paper_ocr._executable",return_value=ocr.BINARY),patch("subprocess.run",return_value=failed) as call:
            with self.assertRaises(ocr.ScanError) as error:
                ocr.observe(ocr.PNG)
            self.assertEqual(error.exception.status,422)
            self.assertEqual(call.call_count,1)

    def test_timeout_and_failure(self):
        for output,code in [(subprocess.TimeoutExpired('test',1),504),(PermissionError(),503)]:
            with patch("paper_ocr._executable",return_value=ocr.BINARY),patch("subprocess.run",side_effect=output),self.assertRaises(ocr.ScanError) as raised:
                ocr.preview(ocr.PNG)
            self.assertEqual(raised.exception.status,code)

    @unittest.skipUnless(sys.platform=="darwin" and importlib.util.find_spec("PIL"),"需要 macOS、Xcode 命令行工具和 Pillow")
    def test_imageio(self):
        from PIL import Image
        image=Image.new("RGB",(92,140),"white")
        exif=image.getexif()
        exif[274]=6
        exif[270]="private-note"
        buff=BytesIO()
        image.save(buff,format="JPEG",exif=exif)
        data,mime=ocr.preview(buff.getvalue())
        self.assertEqual(mime,"image/png")
        with Image.open(BytesIO(data)) as back:
            self.assertEqual(back.size,(140,92))
            self.assertFalse(back.getexif().get(274))
            self.assertNotIn(b"private-note",data)
        with self.assertRaises(ocr.ScanError):
            ocr.preview(ocr.PNG+b"invalid")


class PaperHTTP(unittest.TestCase):
    def request(self,path='/api/ocr',data=ocr.PNG,mime="image/png",origin=None,size=None,host=None):
        req=Handler.__new__(Handler)
        req.headers=Message()
        req.headers["Host"]=host or f"127.0.0.1:{PORT}"
        if origin: req.headers["Origin"]=origin
        req.headers["Content-Type"]=mime
        req.headers["Content-Length"]=str(len(data) if size is None else size)
        req.path=path
        req.command="GET" if path.startswith("/scan.") else "POST"
        req.request_version="HTTP/1.1"
        req.requestline="test"
        req.wfile=BytesIO()
        req.rfile=BytesIO(data)
        if req.command=="GET": req.do_GET()
        else: req.do_POST()
        headers,body=req.wfile.getvalue().split(b"\r\n\r\n",1)
        return int(headers.split()[1]),headers,body

    def test_restrict_host_size_type(self):
        with patch("subprocess.run",side_effect=AssertionError):
            for params,expected in [({"host":"site.example"},403),({"origin":"https://example.org"},403),
                                    ({"path":"/api/ocr?file=hi"},404),({"mime":"image/svg+xml"},415),
                                    ({"size":0},413),({"size":ocr.MAX_BYTES+1},413),({"size":"xx"},400),
                                    ({"size":50},400),({"data":b"wrong format"},415)]:
                self.assertEqual(self.request(**params)[0],expected)

    def test_offline_api(self):
        with patch("http.client.HTTPConnection",side_effect=AssertionError),patch("engine.ask",side_effect=AssertionError),patch("paper_ocr.observe",return_value=sheet("x < 100")) as recog:
            for path,mode in [("/api/ocr","auto"),("/api/ocr/code","code")]:
                code,h,b=self.request(path)
                self.assertEqual(code,200)
                self.assertIn(b"no-store",h)
                self.assertEqual(json.loads(b)["text"],"x < 100")
                recog.assert_called_with(ocr.PNG,mode)
        with patch("paper_ocr.preview",return_value=(ocr.PNG,"image/png")):
            code,h,b=self.request("/api/ocr/preview")
            self.assertEqual(code,200)
            self.assertEqual(b,ocr.PNG)
            self.assertIn(b"Content-Type: image/png",h)

    def test_static_assets(self):
        for path,mime in [("/scan.css",b"text/css"),("/scan.js",b"text/javascript")]:
            code,h,b=self.request(path)
            self.assertEqual(code,200)
            self.assertIn(mime,h)
            self.assertIn(b"camera=(self)",h)
            self.assertIn(b"microphone=()",h)
            self.assertNotIn(b"https://",b)


if __name__=="__main__":unittest.main(verbosity=2)
