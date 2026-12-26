"""图片校对只对照题文。允许保留变参题，禁止访问答案或送交推理。"""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from assess_banks import cases
from ocr.compare import check
import engine
import question_bank

class ScanBank(unittest.TestCase):
    def setUp(self):
        self.db=self.enterContext(closing(engine.database()))
        open_bank=question_bank.database
        def guard(action,table,field,db,source):
            if action==sqlite3.SQLITE_READ and (table=='solutions' or field in ('answer','explanation','basis')):
                raise AssertionError('不应读取答案或讲评')
            return sqlite3.SQLITE_OK
        self.db.set_authorizer(guard)
        def guarded():
            db=open_bank()
            db.set_authorizer(guard)
            return db
        self.enterContext(patch.object(question_bank,'database',guarded))
        self.enterContext(patch.object(question_bank,'match',side_effect=AssertionError))
        self.enterContext(patch('http.client.HTTPConnection',side_effect=AssertionError))

    def test_compare_edited_number(self):
        original=question_bank.get('CA01')['query']
        seen=original.replace('FP16','FP32').replace('单选','多选')
        result=check(self.db,seen)
        self.assertIn('refs',result)
        self.assertEqual([r['id'] for r in result['refs']],['CA01'])
        self.assertIn('CANN',result['refs'][0]['name'])
        self.assertTrue(result['kind_changed'])
        self.assertEqual(result['count'],1)
        diff=result['differences'][0]
        self.assertEqual((diff['seen'],diff['historical']),('32','16'))
        self.assertEqual(seen[diff['start']:diff['end']],'32')
        self.assertNotRegex(json.dumps(result),r'"(?:answer|explanation|basis|solution)"')

    def test_ocr_whitespace_not_an_answer(self):
        q=question_bank.get('NV01')['query']
        result=check(self.db,q.replace('thrust::','thrust  ：：').replace('CPU','C P U'))
        self.assertEqual(result['refs'][0]['id'],'NV01')
        self.assertFalse(result['kind_changed'])
        self.assertFalse(result['differences'])
        self.assertFalse(result['missing_context'])

    def test_missing_extension(self):
        q=question_bank.get('NV01')['query']
        with patch.object(question_bank,'FILE',Path(__file__).with_suffix('.not-built')):
            self.assertNotIn('refs',check(self.db,q))
            self.assertNotIn('refs',check(self.db,'CUDA'))

    def test_all_choices_and_practice(self):
        with closing(question_bank.database()) as db:
            items=db.execute('SELECT id,query FROM prompts ORDER BY id').fetchall()
        self.assertEqual(len(items),120)
        for k,q in items:
            result=check(self.db,q)
            self.assertIn(k,[r['id'] for r in result.get('refs',[])],k)
            self.assertEqual(result['count'],0,k)
        for suite in ('practice','validation'):
            for row in cases(suite):
                result=check(self.db,row['query'])
                self.assertFalse(any(question_bank.ID.fullmatch(r['id']) for r in result.get('refs',[])),row['id'])

if __name__=='__main__':unittest.main()
