// node tests/bank_browser.cjs http://127.0.0.1:18765 /已存在的截图目录
// 仅允许访问本机测试服务，也可把网址换成 offline，测试静态 HTML。
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const executablePath=process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH||undefined;
const dir=path.resolve(__dirname,'..');
const offline=process.argv[2]==='offline';
const base=offline?null:new URL(process.argv[2]||'http://127.0.0.1:18765/');
if(base)assert(base.protocol==='http:'&&base.hostname==='127.0.0.1');
const url=offline?pathToFileURL(path.join(dir,'扩展题库.html')).href:base.origin+'/bank';
const rows=['nvidia','cann','transfer'].map(n=>path.join(dir,'banks',n+'.json')).filter(f=>fs.existsSync(f)).flatMap(f=>JSON.parse(fs.readFileSync(f,'utf8')));
const errors=[],out=process.argv[3];
(async()=>{
  const browser=await chromium.launch({headless:true,executablePath,args:['--disable-background-networking']});
  try{
    const context=await browser.newContext({viewport:{width:1280,height:900}});
    await context.route('**/*',route=>{
      const dest=new URL(route.request().url());
      if((!offline&&dest.origin===base.origin)||(offline&&dest.protocol==='file:'&&dest.href.split('#')[0]===url))return route.continue();
      errors.push(dest.origin);
      return route.abort();
    });
    const page=await context.newPage();
    const el=s=>page.locator(s);
    page.on('pageerror',e=>errors.push(e.message));
    async function layout(name) {
      for (const width of [375,1280]) {
        await page.setViewportSize({width,height:900});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name+' width '+width);
        if(await el('#wrong').isVisible()){
          const box=await el('#wrong').boundingBox(),label=await el('#wrongLabel').boundingBox();
          assert(box.width<=24 && label.width<125 && label.height<=44,'错题筛选框与标签应紧邻并保持单行');
        }
        if(out)await page.screenshot({path:path.join(out,name+'-'+width+'.png')});
      }
    }
    await page.goto(url);
    assert.equal(await el('#map button').count(),rows.length);
    assert.equal(await el('#opts input').count(),4);
    assert(await el('#check').isDisabled());
    assert.equal(await el('#detail').innerText(),'');
    assert.equal(await el('#transfer').isVisible(),!offline);
    await layout('bank');
    assert(!await el('#coordinates').isVisible());
    await page.goto(url+'#NV10');
    await el('#coordinates').waitFor();
    assert.match(await el('#coordinates').innerText(),/行，列/);
    await layout('bank-coordinates');
    await page.goto(url+'#NV01');
    await el('#code:has-text("NV01")').waitFor();
    assert(!await el('#coordinates').isVisible());
    const first=rows[0],wrong='ABCD'.split('').find(c=>!first.answer.includes(c));
    await page.click('#opts input[value='+wrong+']');
    await page.click('#check');
    assert.match(await el('#verdict').innerText(),/回答有误/);
    assert.equal(await el('#detail').textContent(),first.explanation);
    assert.equal(await el('.opt.good').count(),1);
    assert.equal(await el('.opt.wrong').count(),1);
    await page.check('#wrong');
    assert.equal(await el('#map button').count(),1);
    await page.click('#retry');
    await page.click('#opts input[value='+first.answer+']');
    await page.click('#check');
    assert.match(await el('#verdict').innerText(),/回答正确/);
    await page.click('#reset');
    await page.selectOption('#vendor','CANN');
    await page.selectOption('#type','多选');
    const pool=rows.filter(r=>r.vendor==='CANN'&&r.answer.length>1);
    assert.equal(await el('#map button').count(),pool.length);
    for(const c of pool[0].answer)await page.click('#opts input[value='+c+']');
    await page.click('#check');await layout('bank-multi');
    assert.match(await el('#score').innerText(),/100%/);
    await page.fill('#q','not_in_the_bank_778899');assert(await el('#empty').isVisible());
    await page.click('#reset');
    await page.fill('#q','NV01');assert.equal(await el('#map button').count(),1);
    await page.click('#switch');
    await el('#note').waitFor();
    assert.equal(await el('#map button').count(),30);
    await page.goto(url+'#K22');await el('#code:has-text("K22")').waitFor();
    assert.match(await el('#note').innerText(),/InitBuffer/);
    await layout('bank-notes');
    await page.click('#switch');
    await el('#opts').waitFor();
    await page.goto(url+'#CA01');
    await el('#code:has-text("CA01")').waitFor();
    if(!offline){
      const [study]=await Promise.all([page.waitForEvent('popup'),page.click('#transfer')]);
      await study.waitForFunction(()=>document.querySelector('#query')?.value.startsWith('【单选】'));
      assert.equal(await study.inputValue('#query'),rows.find(x=>x.id==='CA01').query);
      assert(await study.isChecked('[value=study]'));
      assert(!await study.isVisible('#response'));
      await study.close();
      await page.goto(base.origin);
      await page.waitForFunction(()=>document.getElementById('extension').textContent!=='—');
      assert.equal(Number(await el('#extension').innerText()),rows.length);
      await layout('bank-start');
      await page.click('[data-sample=NV01]');
      await page.waitForFunction(()=>document.querySelector('#query').value.startsWith('【单选】'));
      assert.equal(await page.inputValue('#query'),first.query);
      await page.click('#submit');
      await el('#state:not(.busy)').waitFor();
      assert.match(await el('#state').innerText(),/扩展题匹配/);
      assert.match(await el('#answer').innerText(),new RegExp('参考答案：'+first.answer));
      assert.equal(await el('#sources a').first().getAttribute('href'),url+'#NV01');
      await page.click('#clear');
      await page.check('[value=search]');
      await page.fill('#query','CANN TPipe InitBuffer');
      await page.click('#submit');
      await el('#state:not(.busy)').waitFor({timeout:45000});
      assert.equal(await el('#answer').textContent(),'');
      assert(await page.isVisible('a[href$="#K22"]'));
      await layout('bank-search');
      await page.click('#clear');
      await page.check('input[value=study]');
      await page.fill('#query','【单选】输入 [1,3,5,7] 的总体方差是多少？\nA. 3\nB. 4\nC. 5\nD. 6');
      await page.click('#submit');
      await el('#state:not(.busy)').waitFor({timeout:45000});
      assert.match(await el('#state').innerText(),/本机公式核对/);
      assert.match(await el('#answer').innerText(),/^答案：C/);
      assert.equal(await el('.source.exam').count(),0);
      await layout('bank-formula');
      await page.goto(base.origin+'/practice#V01');
      assert.equal(await el('#paper').inputValue(),'3');
      assert.equal(await el('#map button').count(),32);
      assert.match(await el('#number').innerText(),/V01/);
      assert(!await el('#detail').isVisible());
      await page.click('#choices input[value=D]');
      await page.click('#reveal');
      assert.match(await el('#verdict').innerText(),/^正确/);
      assert.equal(await el('#pages a').getAttribute('href'),'/bank#K20');
      await layout('bank-practice');
      await page.goto(base.origin+'/practice#V02');
      await el('#number:has-text("V02")').waitFor();
      assert.equal(await el('#choices input[type=checkbox]').count(),4);
      await page.click('#choices input[value=B]');
      await page.click('#reveal');
      assert.match(await el('#verdict').innerText(),/^错误/);
      await page.selectOption('#paper','0');
      assert(!await el('#credit').isVisible());
      await page.selectOption('#paper','3');
      assert.match(await el('#verdict').innerText(),/^错误/);
    }
    assert.deepEqual(errors,[]);
    console.log('PASS',offline?'offline':'localhost',rows.length,'道选择题，单选、多选、错题、资料、搜索、题号定位与 375/1280 px 布局，无外部请求');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
