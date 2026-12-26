"""网页作答入口。在题库回查和已有公式之后，生成前，核对可直接求解的数组和通信题。"""
from contextlib import closing

import array_checks
import assistant

def ask(q,mode='auto',stats=None):
    # 沿用初版的输入验证、来源和题库隔离。首个事件先于生成器推理。
    with closing(assistant.ask(q,mode,stats=stats)) as stream:
        source=next(stream)
        if (mode in ('study','auto') and source['type']=='sources'
                and source['route'].startswith('课件')):
            checked=array_checks.solve(q.strip())
            if checked:
                yield dict(source,route='本机公式核对')
                yield dict(type='delta',text=checked)
                yield dict(type='done')
                return
        yield source
        yield from stream
