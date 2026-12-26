"""离线测试真实 Python 评分入口与网页解析函数；Node.js 用于前后端一致性检查。"""
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# 禁止测试时通过 engine 发请求；solve 使用受控事件。
sys.modules['engine'] = types.SimpleNamespace(MODEL='fixture', ask=lambda *a, **k: ())
import evaluate
import assess_banks

CASES = json.loads((ROOT / 'tests' / 'answer_parser.json').read_text(encoding='utf-8'))


class ParserTests(unittest.TestCase):
    def test_python_and_scoring_entries(self):
        for case in CASES:
            with self.subTest(case=case['id']):
                reply, expected = case['reply'], case['expected']
                self.assertEqual(evaluate.parse_reply(reply), expected)
                self.assertEqual(evaluate.choice(reply), expected['prediction'])
                def ask(*args, **kwargs):
                    yield dict(type='sources', items=[], route='课件')
                    yield dict(type='delta', text=reply)
                    yield dict(type='done')
                row = dict(id=case['id'], query='【单选】测试', answer='A')
                evaluate.engine.ask = ask
                for result in (evaluate.solve(row), assess_banks.solve(row, ask)):
                    self.assertEqual(result['reply'], reply)
                    self.assertEqual({k: result[k] for k in expected}, expected)
                    self.assertEqual(result['correct'], expected['prediction'] == 'A')

    def test_browser(self):
        html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        script = html[html.index('function parseReply(text)'):html.index('function resetResults()')]
        script += r"""
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const assert = require('node:assert/strict');
for (const c of cases) {
  assert.deepStrictEqual(parseReply(c.reply), c.expected, c.id);
  assert.equal(replyNotice(c.reply).includes('模型更改了答案'), c.expected.answer_history.length > 1, c.id);
  assert.equal(replyNotice(c.reply).includes('回复被截断'), c.expected.truncated, c.id);
}
"""
        subprocess.run(['node', '-e', script], input=json.dumps(CASES), text=True, check=True)


if __name__ == '__main__':
    unittest.main()
