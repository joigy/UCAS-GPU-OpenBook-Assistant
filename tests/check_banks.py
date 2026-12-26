"""选择题验收。模拟本机模型不可用，检查本地保底、换序和独立答题边界。"""
import json
from contextlib import closing
from itertools import permutations
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import assistant
import engine
import evaluate
import export_bank
import question_bank as b
import technical_refs

class QuestionBank(unittest.TestCase):
    def setUp(self):
        self.rows=b.all_questions()
        self.assertTrue(self.rows)
        self.enterContext(patch.object(engine,'local_models',return_value={}))

    def test_integrity(self):
        with closing(b.database()) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual([r[1] for r in db.execute('PRAGMA table_info(question_fts)')],['id','subject','body'])
            self.assertEqual(db.execute('select count(*) from question_fts').fetchone()[0],len(self.rows))
            self.assertEqual(db.execute('select count(*) from solutions').fetchone()[0],len(self.rows))
            self.assertRaises(sqlite3.OperationalError,db.execute,'delete from prompts')
        self.assertEqual(b.count(),len(self.rows))
        self.assertEqual(len({q['id'] for q in self.rows}),len(self.rows))
        self.assertEqual(len({b.fingerprint(q['query']) for q in self.rows}),len(self.rows))
        self.assertTrue(all(b.parts(q['query'])[0] in ('单选','多选') for q in self.rows))
        self.assertTrue(all(q['vendor'] in ('NVIDIA','CANN') for q in self.rows))

    def test_lookup(self):
        for r in self.rows:
            self.assertEqual(b.get(r['id'].lower()),{'id':r['id'],'query':r['query']})
            for q in (r['id'],r['query'],r['query'][4:]):
                route,source,reply=b.match(q)
                self.assertEqual((route,source['id']),('扩展题匹配',r['id']))
                self.assertEqual(evaluate.choice(reply),r['answer'])
                self.assertIn(r['explanation'],reply)
            route,source,answer=b.match(r['query'],False)
            self.assertEqual(answer,'')
            self.assertEqual(source['text'],r['query'])
            self.assertNotIn('answer',source)
        self.assertIsNone(b.get('..'))
        self.assertIsNone(b.get('NL01'))

    def test_no_leakage(self):
        db=engine.database()
        def authorize(action,table,field,name,source):
            if action==sqlite3.SQLITE_READ and str(table).startswith('exam_'):
                raise AssertionError('读取了题库 '+table)
            return sqlite3.SQLITE_OK
        db.set_authorizer(authorize)
        reply=[]
        def fake(history,limit,stats=None):
            reply.extend(history)
            yield '答案：B'
        with patch.object(engine,'database',return_value=db),patch.object(b,'database',side_effect=AssertionError), \
             patch.object(engine,'local_models',return_value={engine.MODEL:'local'}), \
             patch.object(assistant.generation,'generate',side_effect=fake):
            q=next(r for r in self.rows if r['id']=='NV01')
            events=list(assistant.ask(q['query'],'study'))
        self.assertTrue(reply)
        self.assertEqual(events[-1]['type'],'done')
        self.assertTrue(all(s['kind']=='course' for s in events[0]['items']))
        self.assertNotIn(q['explanation'],reply[-1]['content'])
        self.assertNotIn('参考答案：',reply[-1]['content'])
        self.assertIn(q['query'],reply[-1]['content'])

    def test_permutations(self):
        for row in self.rows:
            kind,stem,opts=b.parts(row['query'])
            correct={opts['ABCD'.index(c)] for c in row['answer']}
            for order in permutations(opts):
                q='【'+kind+'】'+stem+'\n'+'\n'.join(k+'. '+v for k,v in zip('ABCD',order))
                hit=b.match(q)
                self.assertIsNotNone(hit,row['id'])
                expected=''.join(k for k,v in zip('ABCD',order) if v in correct)
                self.assertEqual(evaluate.choice(hit[2]),expected)

    def test_unsafe_variants(self):
        for row in self.rows:
            q=row['query']
            changed=[q.replace('单选','多选',1) if '【单选】' in q else q.replace('多选','单选',1),
                     q.replace('】','】并非',1),q.replace('\nB. ','\nB. −',1),
                     q.replace('\nC. ','\nC. 0',1),q.rpartition('\nD. ')[0]]
            if re.search('[0-9]',q):changed.append(re.sub('[0-9]','9+',q,count=1))
            for v in changed:self.assertIsNone(b.match(v),row['id'])
        self.assertNotEqual(b.fingerprint('x²'),b.fingerprint('x2'))
        self.assertNotEqual(b.fingerprint('x < y'),b.fingerprint('x <= y'))

    def test_separation(self):
        for q in ['NV01','CA20',self.rows[-1]['query']]:
            auto=list(assistant.ask(q,'auto'))
            self.assertEqual(auto[0]['route'],'扩展题匹配')
            search=list(assistant.ask(q,'search'))
            self.assertEqual([x['type'] for x in search],['sources','done'])
        self.assertTrue(b.search('reduce_by_key'))
        self.assertTrue(b.search('Ascend C'))
        self.assertFalse(b.search('   '))
        self.assertFalse(b.search('A. B. C. D.'))
        with closing(engine.database()) as db:
            for r in db.execute('SELECT context,question FROM exam_items'):
                self.assertIsNone(b.match((r[0]+'\n'+r[1]).strip()))

    def test_invalid_build_preserves_old(self):
        row=self.rows[0]
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'local.db'
            b.build([row],file)
            before=file.read_bytes()
            for changed in (dict(answer='X'),dict(query='判断题'),dict(sources=['missing']),dict(suite='labs')):
                with self.assertRaises(ValueError):b.build([dict(row,**changed)],file)
                self.assertEqual(before,file.read_bytes())

    def test_exports_and_provenance(self):
        data=export_bank.data()
        html=export_bank.TARGET.read_text(encoding='utf-8')
        packed=html.split('const DATA=',1)[1].split(';\nconst $=',1)[0]
        self.assertEqual(json.loads(packed),data)
        self.assertNotIn('src="https://',html)
        self.assertTrue(all(r['explanation'].strip() for r in data['items']))
        for row in data['sources'].values():
            self.assertRegex(row['revision'],r'^[0-9a-f]{40}$')
            self.assertTrue(row['url'].startswith('https://github.com/'+row['repo']+'/blob/'))
        wanted={k for k,v in data['sources'].items() if v['repo'].startswith('NVIDIA/')}
        self.assertEqual(len(wanted),19)
        self.assertTrue(wanted<={k for q in self.rows if q['vendor']=='NVIDIA' for k in q['sources']})
        self.assertTrue(all(r['technical'] for r in technical_refs.find('Ascend C TPipe InitBuffer')))
        self.assertIn('K22',[r['id'] for r in technical_refs.find('Ascend C TPipe InitBuffer')])
        self.assertNotIn('K22',[r['id'] for r in technical_refs.find('CUDA warp size')])

if __name__=='__main__':unittest.main(verbosity=2)
