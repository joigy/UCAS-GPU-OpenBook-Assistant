"""不需要模型或端口。用临时目录检查公开发行版的数据准备、输入隔离和 HTTP 白名单。"""
from contextlib import closing
from email.message import Message
from io import BytesIO
import json
import sqlite3
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import prepare
import server
import ingest_course
import ingest_exams
from course_search import search_course

class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(TemporaryDirectory())
        self.dir=Path(self.tmp)

    def test_demo(self):
        data,raw=prepare.read_custom(prepare.ROOT/'examples'/'questions.json')
        db=self.dir/'course.db'
        ingest_exams.insert_rows(db,data,'demo',raw)
        with closing(sqlite3.connect(db)) as con:
            self.assertEqual(con.execute('select count(*) from exam_items').fetchone()[0],3)
            self.assertEqual(con.execute("select answer from exam_items where id='demo-2'").fetchone()[0],'AC')

    def test_bad_inputs(self):
        item=json.loads((prepare.ROOT/'examples'/'questions.json').read_text())[0]
        path=self.dir/'questions.json'
        for value in [None,[],[item,item],[dict(item,id='TR04')],[dict(item,answer='CAB')],
                      [dict(item,answer='AB')],[dict(item,id='../bad')],[dict(item,query='缺选项')]]:
            path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):prepare.read_custom(path)

    def test_notes(self):
        (self.dir/'local.md').write_text('# 测试材料\n检查令牌 LocalCorpusXYZ。')
        db=self.dir/'notes.db'
        pages=prepare.local_pages(self.dir)
        ingest_course.insert_pages(db,pages)
        with closing(sqlite3.connect(db)) as con:
            con.row_factory=sqlite3.Row
            result=search_course(con,'LocalCorpusXYZ')
            self.assertIn('local.md',result[0]['label'])
            self.assertEqual(result[0]['url'],'')

class WebTest(unittest.TestCase):
    def request(self,path,body=None,host=None,origin=None):
        req=server.Handler.__new__(server.Handler)
        req.headers=Message()
        req.headers['Host']=host or f'127.0.0.1:{server.PORT}'
        if origin:req.headers['Origin']=origin
        req.path=path
        req.wfile=BytesIO()
        req.request_version='HTTP/1.0'
        req.requestline='local test'
        req.command='GET' if body is None else 'POST'
        with patch('http.client.HTTPConnection',side_effect=ConnectionRefusedError()):
            if body is None:req.do_GET()
            else:
                data=json.dumps(body).encode()
                req.headers['Content-Length']=str(len(data))
                req.headers['Content-Type']='application/json'
                req.rfile=BytesIO(data)
                req.do_POST()
        meta,content=req.wfile.getvalue().split(b'\r\n\r\n',1)
        return int(meta.split()[1]),content

    def test_readonly(self):
        for path in ('/','/api/health','/api/status','/bank','/practice','/calculator','/exams','/scan.js','/scan.css'):
            self.assertEqual(self.request(path)[0],200,path)
        raw=self.request('/api/question/NV01')[1]
        self.assertEqual(set(json.loads(raw)),{'id','query'})
        for path in ('/knowledge/documents.db','/materials/questions.json','/api/question/../README.md','/api/question/NL01','/banks/cann.json','/reports/'):
            self.assertEqual(self.request(path)[0],404,path)
        self.assertEqual(self.request('/',host='elsewhere.example')[0],403)
        self.assertEqual(self.request('/api/ask',dict(query='CA01',mode='auto'),origin='https://example.org')[0],403)
        self.assertFalse(json.loads(self.request('/api/status')[1])['ready'])

    def test_modes(self):
        def events(q,mode):
            return [json.loads(line) for line in self.request('/api/ask',dict(query=q,mode=mode))[1].splitlines()]
        self.assertIn('参考答案',events('CA01','auto')[1]['text'])
        self.assertEqual(events('CA01','study')[-1]['type'],'error')
        self.assertEqual([x['type'] for x in events('TPipe InitBuffer','search')],['sources','done'])
        q='【单选】A CUDA grid launches 13 blocks of 33 threads. How many total warps?\nA. 13\nB. 26'
        self.assertTrue(events(q,'study')[1]['text'].endswith('B'))

if __name__=='__main__':unittest.main(verbosity=2)
