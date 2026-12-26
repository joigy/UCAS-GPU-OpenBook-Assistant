// node tests/calculator.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname,'../web/calculator.html'),'utf8');
const scripts = Array.from(html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g),m=>m[1]);
assert.equal(scripts.length,2);
new vm.Script(scripts.join('\n'));
const {gridCalc,occupancyCalc,memoryCalc} = vm.runInNewContext(scripts[0]+'\n({gridCalc,occupancyCalc,memoryCalc})');

// 独立枚举实际发射线程。按块与 warp 编号分组后再统计谓词真假。
function brute(nx,ny,bx,by) {
  let warps=0, tail=0, partial=0, edge=0, divergent=0, empty=0, full=0;
  for (let y=0;y<ny;y+=by) for (let x=0;x<nx;x+=bx) {
    const groups = [];
    for (let j=0;j<by;j++) for (let i=0;i<bx;i++) {
      (groups[(j*bx+i)>>5] ??= []).push(x+i<nx && y+j<ny);
    }
    for (const lanes of groups) {
      warps++;
      if (lanes.length<32) tail++;
      if (lanes.includes(true) && lanes.includes(false)) divergent++;
      if (!lanes.includes(true)) empty++;
      else if (lanes.filter(Boolean).length===32) full++;
      else { partial++; if(x+bx>nx || y+by>ny) edge++; }
    }
  }
  return {warps,tail,partial,edge,divergent,empty,full};
}
let cases = 0;
for (const nx of [1,17,32,47,100]) for (const ny of [1,3,17,32]) {
  for (const bx of [3,8,16,20,32,64]) for (const by of [1,2,13,16]) {
    const result = gridCalc({nx,ny,bx,by});
    for (const [key,v] of Object.entries(brute(nx,ny,bx,by))) assert.equal(result[key],BigInt(v));
    assert.equal(result.useful,BigInt(nx*ny));
    cases++;
  }
}
const large = gridCalc({nx:2147483647*1024,ny:65535,bx:1024,by:1});
assert.equal(large.launched,2147483647n*1024n*65535n);
assert.throws(()=>gridCalc({nx:123,ny:1,bx:64,by:32}),/1024/);
assert.throws(()=>gridCalc({nx:1,ny:65536,bx:1,by:1}),/网格/);
const sm = {threads:256,registers:40,shared:16384,smShared:65536,smThreads:2048,smWarps:64,smBlocks:32,smRegisters:65536,regUnit:0,memUnit:0};
assert.equal(occupancyCalc(sm).percent,50);
assert.equal(occupancyCalc({...sm,shared:0,registers:0}).percent,100);
assert.equal(occupancyCalc({...sm,shared:65537}).blocks,0);
assert.equal(occupancyCalc({...sm,shared:0,smBlocks:2}).blocks,2);
assert.equal(occupancyCalc({...sm,shared:0,smThreads:512}).blocks,2);
assert.equal(occupancyCalc({...sm,shared:0,smWarps:16}).blocks,2);
assert.equal(occupancyCalc({...sm,registers:64}).bottlenecks.join(','),'寄存器,共享内存');
const round = occupancyCalc({...sm,threads:33,regUnit:256,registers:9,shared:257,memUnit:256});
assert.equal(round.regs,1024);
assert.equal(round.bytes,512);
assert.throws(()=>occupancyCalc({...sm,smWarps:0}),/warp/);
for (const [lanes,stride,offset,sectors,degree] of [
  [32,1,0,4,1],[32,1,4,5,1],[32,0,4,1,1],[32,2,0,8,2],[32,32,0,32,32],
  [32,33,0,32,1],[8,4,0,4,1],[17,2,0,5,2],[4,1,28,2,1]
]) {
  const v = memoryCalc({lanes,stride,offset});
  assert.equal(v.sectors,sectors);
  assert.equal(v.degree,degree);
}
for (const value of ['',-1,0.5,NaN,Infinity,'1e4']) assert.throws(()=>memoryCalc({lanes:32,stride:value,offset:0}),/步长/);
assert.throws(()=>memoryCalc({lanes:32,stride:1,offset:2}),/对齐/);
console.log('PASS',cases,'组网格穷举对照，大整数、资源上限、访存与错参检查通过。');
