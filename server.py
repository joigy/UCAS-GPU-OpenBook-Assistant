"""仅监听本机，静态资源和数据访问采用白名单。"""
from contextlib import closing
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json
import re
import subprocess
import sys
import argparse
import engine
import assistant
import choice_assistant
import question_bank
import paper_ocr
from ocr.compare import check as compare_paper
from course_search import course_image

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = engine.PORT
URL = f"http://{HOST}:{PORT}"
ALLOWED = {f"{HOST}:{PORT}", f"localhost:{PORT}"}
FILES = {"/practice":ROOT/"自编题练习.html", "/calculator":ROOT/"web/calculator.html", "/":ROOT/"web/index.html", "/exams":ROOT/"历年真题检索.html"}
FILES["/bank"]=ROOT/"扩展题库.html"
ASSETS = {"/scan.js":"text/javascript", "/scan.css":"text/css"}
SCANS = {"/api/ocr/preview":"preview", "/api/ocr":"auto", "/api/ocr/code":"code"}

def encode(data):
    return json.dumps(data, ensure_ascii=False).encode()

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def allowed(self):
        host = self.headers.get("Host","")
        return host in ALLOWED and self.headers.get("Origin", "http://"+host) == "http://"+host

    def headers_for(self, code, mime, size=None):
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("Permissions-Policy","camera=(self), microphone=(), geolocation=()")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Connection","close")
        if size is not None: self.send_header("Content-Length",str(size))
        self.end_headers()
        self.close_connection=True

    def reply(self, body, mime="application/json; charset=utf-8", code=200):
        try:
            self.headers_for(code,mime,len(body))
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):
            # 导航到另一页或关闭预览会中断尚未发完的状态、图片等请求。
            self.close_connection=True

    def do_GET(self):
        if not self.allowed(): return self.send_error(403)
        path = self.path.partition('?')[0]
        if path in FILES and FILES[path].is_file():
            return self.reply(FILES[path].read_bytes(),"text/html; charset=utf-8")
        if path in ASSETS:
            return self.reply((ROOT/'web'/path[1:]).read_bytes(),ASSETS[path]+"; charset=utf-8")
        if path == '/api/health':
            return self.reply(b'{"service":"gpu-exam-rag"}')
        if path == '/api/status':
            return self.reply(encode(dict(assistant.status(),hasOCR=sys.platform=='darwin')))
        match=re.fullmatch(r"/api/question/([A-Z]{2}[0-9]{2})",path)
        if match:
            item=question_bank.get(match[1])
            if not item:return self.send_error(404)
            return self.reply(encode(item))
        match=re.fullmatch(r"/page/([1-9][0-9]{0,6})",path)
        if match:
            with closing(engine.database()) as db:
                row=db.execute("SELECT filename,page FROM course_pages WHERE id=?", (int(match[1]),)).fetchone()
            if row:
                try:
                    png=course_image(row[0],row[1])
                except (ValueError,RuntimeError,subprocess.SubprocessError,OSError):
                    return self.reply(f"请打开课件目录中的 {row[0]} 第 {row[1]} 页，检查 PDF 路径和 pdftoppm。".encode(),"text/plain; charset=utf-8",503)
                return self.reply(png,"image/png")
        self.send_error(404)

    def event(self, obj):
        self.wfile.write(encode(obj)+b'\n')
        self.wfile.flush()

    def scan(self, mode):
        def fail(text,status):
            return self.reply(encode(dict(error=text)),code=status)
        if self.headers.get_content_type() not in paper_ocr.ACCEPTED:
            return fail("请使用 JPEG、PNG、HEIC 或 WebP 图片。",415)
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1:
            return fail("图片长度无效。",400)
        try:
            size=int(self.headers['Content-Length'])
        except ValueError:
            return fail("图片长度无效。",400)
        if not 0<size<=paper_ocr.MAX_BYTES:
            return fail("请使用 32 MB 以内的图片。",413)
        if not paper_ocr.SLOTS.acquire(timeout=6):
            return fail("本机还在处理上一张图片，请稍后重试。",429)
        try:
            if hasattr(self,'connection'):
                self.connection.settimeout(20)
            data=self.rfile.read(size)
            if len(data)!=size:
                return fail("图片传输不完整，请重试。",400)
            if mode=='preview':
                return self.reply(*paper_ocr.preview(data))
            auto=self.headers.get('X-Scan-Orientation')!='manual'
            return self.reply(encode(paper_ocr.recognize(data,mode,auto_rotate=auto)))
        except paper_ocr.ScanError as exc:
            return fail(str(exc),exc.status)
        except TimeoutError:
            return fail("读取图片超时，请重试。",408)
        finally:
            paper_ocr.SLOTS.release()

    def do_POST(self):
        if not self.allowed(): return self.send_error(403)
        if self.path in SCANS:
            try:
                return self.scan(SCANS[self.path])
            except (BrokenPipeError,ConnectionResetError):
                return
        if self.path not in ('/api/ask','/api/ocr/compare'): return self.send_error(404)
        if self.headers.get_content_type()!='application/json': return self.send_error(415)
        try:
            size=int(self.headers['Content-Length'])
            if not 0<size<=65536: return self.send_error(413)
            data=json.loads(self.rfile.read(size))
            query,mode=data['query'],data['mode']
            if not isinstance(query,str) or mode not in ('auto','study','search'): raise ValueError()
            query.encode()
        except (ValueError,KeyError,TypeError,RecursionError):
            return self.send_error(400)
        if self.path=='/api/ocr/compare':
            if mode!='auto' or not 0<len(query)<=6000: return self.send_error(400)
            try:
                with closing(engine.database()) as db:
                    return self.reply(encode(compare_paper(db,query)))
            except (BrokenPipeError,ConnectionResetError):
                return
        try:
            self.headers_for(200,'application/x-ndjson; charset=utf-8')
            with closing(choice_assistant.ask(query,mode)) as stream:
                try:
                    for item in stream: self.event(item)
                except (BrokenPipeError,ConnectionResetError):
                    return
                except (ValueError,RuntimeError) as exc:
                    self.event(dict(type='error',text=str(exc)))
                except Exception as exc:
                    print("请求失败",type(exc).__name__,file=sys.stderr)
                    self.event(dict(type='error',text="未能完成请求。请确认本机 Ollama 可用，或改用仅查资料。"))
        except (BrokenPipeError,ConnectionResetError):
            pass

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--open',action='store_true')
    parser.add_argument('--port',type=int,default=engine.PORT)
    opts=parser.parse_args()
    if not 1024<=opts.port<65536:parser.error('端口须在 1024–65535 之间')
    PORT=opts.port
    URL=f'http://{HOST}:{PORT}'
    ALLOWED={f'{HOST}:{PORT}',f'localhost:{PORT}'}
    if not engine.DB.exists() or not question_bank.FILE.exists() or not all(p.is_file() for p in FILES.values()):
        from prepare import prepare
        prepare()
    with ThreadingHTTPServer((HOST,PORT),Handler) as server:
        print("GPU 架构与编程 | 本机服务已启动",URL,"  按 Ctrl+C 结束。",flush=True)
        if opts.open:
            import webbrowser
            webbrowser.open(URL)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
