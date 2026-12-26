// 不启动模型或服务器，给网页传入实际格式的流事件，检查提示和状态刷新。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html=fs.readFileSync(path.join(__dirname,'../web/index.html'),'utf8');
const get=(start,end)=>{
  const a=html.indexOf(start),b=html.indexOf(end,a+1);
  assert(a>=0&&b>a);
  return html.slice(a,b);
};
const progress=get('function progress(text)', 'function resetResults()');
const receive=get('function receive(line)', '  try {\n    const response = await fetch');
function run(name,mode='study'){
  const state={},notes={};
  let refresh=0;
  const receiveEvent=vm.runInNewContext('let route="", answer="已作答", done=false, items=[];\n'+progress+receive+'\nreceive',{
    mode,modes:{auto:['优先'],study:['独立'],search:['查找']},$:()=>state,
    message:(id,val)=>notes[id]=val,showSources:()=>{},statusCheck:()=>refresh++
  });
  for(const event of [{type:'sources',route:name,items:[]},{type:'done'}])receiveEvent(JSON.stringify(event));
  return {state:state.textContent,advice:notes.advice||'',refresh};
}
for(const kind of ['课件全文检索','课件混合检索 · 技术资料']){
  const result=run(kind);
  assert.match(result.advice,/漏选/);
  assert.equal(result.refresh,1);
  assert.match(result.state,/课程(全文|混合)检索/);
  assert.equal(run(kind,'search').refresh,0);
  assert.equal(run(kind,'search').advice,'');
}
assert.match(run('本机公式核对').advice,/程序计算/);
assert.match(run('原卷匹配','auto').state,/本机题库匹配/);
assert.equal(run('扩展题匹配','auto').refresh,0);
console.log('PASS 课程检索与技术资料提示、模型状态刷新、公式和题库显示');
