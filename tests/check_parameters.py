"""对独立生成的变参题做自动检验，不走生成模型或检索库。"""
from pathlib import Path
import json, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify_options import verify
from evaluate import choice, REPORTS

def main():
    import parameter_trials as generator
    # 将第二个种子留给程序定稿后的补充检查。
    if '--fresh' in sys.argv: generator.SEED=431707
    cases=generator.cases
    data=[]
    REPORTS.mkdir(exist_ok=True)
    for name,query,answer in cases():
        reason=verify(query)
        pred=choice(reason or '')
        data.append(dict(name=name.rsplit("-",1)[0],id=name,query=query,expected=answer,prediction=pred,right=answer==pred,reply=reason))
    for name in sorted({x['name'] for x in data}):
        rows=[r for r in data if r['name']==name]
        print(name,'正确',sum(r['right'] for r in rows),'识别',sum(bool(r['prediction']) for r in rows),'总题数',len(rows))
    print('总计',sum(r['right'] for r in data),'/',len(data))
    file='parameter-fresh.json' if '--fresh' in sys.argv else 'parameter-check.json'
    (REPORTS/file).write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
