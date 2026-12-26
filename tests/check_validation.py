"""验证独立练习卷的来源、题型、去重和对查询数据库的隔离。"""
from collections import Counter
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch,Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import assess_banks
import choice_assistant
import engine
import evaluate
import export_practice
import question_bank
from server import Handler,FILES

class Validation(unittest.TestCase):
    def test_cancelled_response(self):
        for err in (BrokenPipeError,ConnectionResetError):
            req=Handler.__new__(Handler)
            req.headers_for=Mock()
            req.wfile=Mock()
            req.wfile.write.side_effect=err()
            req.reply(b'{}')
            self.assertTrue(req.close_connection)
        index=FILES['/'].read_text(encoding='utf-8')
        self.assertIn("if (route.startsWith('课件')) message('advice'",index)
        self.assertIn("route.startsWith('课件')) statusCheck()",index)

    def test_paper(self):
        items=export_practice.validation()
        self.assertEqual(items,assess_banks.cases('validation'))
        sections=Counter((r['vendor'],len(r['answer'])>1) for r in items)
        self.assertEqual(sections,{('NVIDIA',False):10,('CANN',False):10,('NVIDIA',True):6,('CANN',True):6})
        self.assertEqual(Counter(r['answer'] for r in items if len(r['answer'])==1),dict.fromkeys('ABCD',5))
        sources=question_bank.load('sources')
        for row in items:
            self.assertTrue(row['sources'] and all(k in sources for k in row['sources']))
            self.assertIsNone(question_bank.match(row['query']))
        all_items=items+question_bank.all_questions()+assess_banks.cases('practice')
        self.assertEqual(len(all_items),224)
        self.assertEqual(len({r['id'] for r in all_items}),len(all_items))
        self.assertEqual(len({question_bank.fingerprint(r['query']) for r in all_items}),len(all_items))
        page=export_practice.TARGET.read_text(encoding='utf-8')
        papers=json.loads(page.split('id="data">',1)[1].split('</script>',1)[0])
        self.assertEqual([len(p) for p in papers],[32,20,20,32])
        self.assertEqual(papers[3],items)
        self.assertIn('CC BY-NC-SA 4.0',page)
        self.assertNotIn('src="https://',page)

    def test_checked_lookup_priority(self):
        with patch.object(engine,'local_models',return_value={}):
            for question in question_bank.all_questions():
                q=question['query']
                reply=list(choice_assistant.ask(q,'auto'))
                self.assertEqual(reply[0]['route'],'扩展题匹配')
                self.assertEqual(reply[0]['items'][0]['id'],question['id'])
                self.assertEqual(evaluate.choice(reply[1]['text']),question['answer'])
                out=list(choice_assistant.ask(q,'search'))
                self.assertEqual([r['type'] for r in out],['sources','done'])
                self.assertNotIn('answer',out[0]['items'][0])

if __name__=='__main__':
    unittest.main()
