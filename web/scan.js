'use strict';
// 只接收本机文件或摄像头帧。图片不进存储、模型和资料库。
(() => {
  const canvas = $('scanCanvas'), camera = $('camera'), zoom = $('enlarged');
  const mobile = matchMedia('(max-width: 740px)');
  let job = null, drag = null, area = null, source = null, current = null;
  let manualRotation = false;
  let automatic = null, undo = null, draft = '', lastText = '', edits = 0;
  let stream = null, cameraToken = 0;
  let comparing = null, comparedText = '';
  let fromImage = false, tokenText = '';

  function dock() {
    (mobile.matches ? $('scanMobile') : $('scanDesktop')).append($('scanner'));
  }
  mobile.addEventListener('change', dock);
  dock();
  if (!/Mac|iPhone|iPad/.test(navigator.platform)) $('pasteKey').textContent = 'Ctrl V';

  function notice(text, error=false) {
    $('scanMessage').textContent = text;
    $('scanNotice').dataset.error = String(error);
    $('scanNotice').hidden = !text;
    $('scanUndo').hidden = !undo || !!job || undo.after !== query.value;
  }
  function refresh() {
    form.dataset.scanning = String(!!job || !!drag);
    $('scanCancel').hidden = !job;
    $('scanWhole').disabled = !area;
    $('scanAgain').disabled = !!job;
    $('scanExample').disabled = !!job;
    $('codeMode').disabled = !!job;
    $('scanRotate').disabled = !!job && !source;
    controls();
  }
  function finish() {
    if (!job) return;
    clearTimeout(job.timeout);
    clearTimeout(job.reminder);
    job = null;
    refresh();
  }
  function cancel() {
    if (!job) return;
    job.controller.abort();
    finish();
    notice('已取消识别，题目文字已保留。');
  }
  function begin(message, same) {
    cancel();
    const task = job = {
      controller:new AbortController(), edits, value:query.value, zoomed:zoom.open,
      replace:!query.value.trim() || (same && automatic !== null && query.value === automatic)
    };
    task.timeout = setTimeout(() => {
      if (job !== task) return;
      cancel();
      notice('本机识别超时，请缩小框选范围后重试。', true);
    }, 92000);
    task.reminder = setTimeout(() => {
      if (job === task) notice('正在本机识别，首次加载可能需要十几秒…');
    }, 3000);
    refresh();
    notice(message);
    return task;
  }
  function failure(task, error) {
    if (task !== job) return;
    finish();
    if (zoom.open) unzoom();
    notice(error instanceof TypeError ? '请检查本机服务是否启动，然后重新导入。' : error.message, true);
  }
  async function request(path, blob, task) {
    const res = await fetch('/api/ocr'+path, {
      method:'POST', body:blob, signal:task.controller.signal, cache:'no-store',
      headers:{'Content-Type':blob.type || 'application/octet-stream','X-Scan-Orientation':manualRotation?'manual':'auto'}
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error || '未能识别，请重新启动本机助手后再试。');
    }
    return path === '/preview' ? res.blob() : res.json();
  }
  function jpeg(frame, quality=.96) {
    return new Promise((resolve,reject) => {
      const type = frame.width*frame.height < 1800000 ? 'image/png' : 'image/jpeg';
      frame.toBlob(blob => blob ? resolve(blob) : reject(new Error('无法读取图片，请重试。')),type,quality);
    });
  }
  function frameAt(rect, limit=Infinity) {
    const frame = document.createElement('canvas');
    const scale = Math.min(1, limit/rect.w, limit/rect.h);
    frame.width = Math.max(1,Math.round(rect.w*scale));
    frame.height = Math.max(1,Math.round(rect.h*scale));
    frame.getContext('2d').drawImage(canvas,rect.x,rect.y,rect.w,rect.h,0,0,frame.width,frame.height);
    return frame;
  }
  function showArea(r) {
    const box = $('scanBox');
    box.hidden = !r;
    if (r) {
      box.style.left = r.x/canvas.width*100+'%';
      box.style.top = r.y/canvas.height*100+'%';
      box.style.width = r.w/canvas.width*100+'%';
      box.style.height = r.h/canvas.height*100+'%';
    }
  }
  function hideResult() {
    resetComparison();
    current = null;
    draft = '';
    $('scanResult').hidden = true;
    $('scanReview').open = $('scanOriginal').open = false;
    $('scanReview').ontoggle = null;
    $('scanDraft').textContent = $('scanRaw').textContent = '';
    $('scanLines').replaceChildren();
    $('scanBlocks').replaceChildren();
  }
  function unzoom() {
    if (zoom.open) zoom.close();
    $('scanDock').append($('scanViewer'));
    $('scanLarge').textContent = '放大';
  }
  function removePhoto() {
    cancel();
    unzoom();
    hideResult();
    drag = area = source = automatic = undo = null;
    manualRotation = false;
    fromImage = false;
    lastText = '';
    showArea(null);
    canvas.width = canvas.height = 1;
    $('scanner').hidden = true;
    $('imageFile').value = '';
    refresh();
    notice('');
  }
  function write(value, action, replaceable) {
    if (value.length > 6000) {
      notice('总长度超过 6000 字，请缩小选区或分题输入。',true);
      return;
    }
    undo = value !== query.value ? {before:query.value,after:value,fromImage} : null;
    fromImage = true;
    query.value = value;
    automatic = replaceable ? value : null;
    lastText = value;
    $('scanPending').hidden = true;
    query.scrollTop = 0;
    if (!mobile.matches && !zoom.open) query.focus({preventScroll:true});
    controls();
    notice(action+'，请核对数字、符号和选项。');
  }
  function offer(text, canFill, action='已填入题目') {
    draft = text;
    if (canFill && text.length <= 6000) {
      write(text, action, true);
    } else {
      $('scanDraft').textContent = text;
      $('scanPending').hidden = false;
      $('scanReplace').textContent = query.value.trim() ? '替换题目' : '填入题目';
      $('scanAppend').hidden = !query.value.trim();
      notice(text.length>6000 ? '文字超过 6000 字，请拖框选一道题。' : '识别完成。请在原图下方选择替换或追加。');
    }
    syncComparison();
  }
  // 仅在「题库优先」点击按钮时查题文。对照结果只能定位，不替换卷面内容。
  function resetComparison() {
    comparing?.abort();
    comparing = null;
    comparedText = '';
    $('comparison').replaceChildren();
    $('comparison').hidden = true;
    $('compareButton').setAttribute('aria-expanded','false');
    $('compareButton').textContent = '对照相似题目';
  }
  function syncComparison() {
    const allow = form.elements.mode.value==='auto' && current && query.value.trim() && !job && $('scanPending').hidden;
    $('scanCompare').hidden = !allow;
    if (comparedText && (!allow || comparedText!==query.value)) resetComparison();
  }
  form.addEventListener('exam-input',syncComparison);
  // 只读索引使用题框原文的 UTF-16 偏移。相同的数字也按出现位置逐个定位。
  function syncTokens() {
    const panel = $('scanTokens');
    const value = fromImage && current && !job ? query.value : '';
    if (tokenText === value) return;
    tokenText = value;
    panel.replaceChildren();
    panel.hidden = true;
    if (!value || value.length > 6000) return;
    const narrow = value.replace(/[！-～]/g,c=>String.fromCharCode(c.charCodeAt(0)-65248));
    const pattern = /(?:block|thread)[l1]dx|\bLl\b|\b[OoIl]\b|◎|L[12]|(?:B?FP|TF|U?INT)\d+|[-+−]?(?:0[xX][\da-fA-F]+|0[bB][01]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:[ \t]*(?:[kKMGT]?i?[Bb](?:\/s)?\b|[kKMGT]?Hz\b|%|‰)|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)?/g;
    for (const m of narrow.matchAll(pattern)) {
      if (panel.hidden) {
        panel.hidden = false;
        node('small',panel,'点击定位核对');
      }
      const start=m.index, end=start+m[0].length;
      const label=value.slice(start,end);
      const ambiguous=/^(?:[OoIl]|◎|Ll|(?:block|thread)[l1]dx)$/.test(m[0]);
      const b=node('button',panel,label,ambiguous?'uncertain':'');
      b.type='button';
      b.title=(ambiguous?'易混字符，':'')+'点击定位「'+label+'」';
      b.onclick=()=>{
        if (query.value!==value) return;
        query.focus();
        query.setSelectionRange(start,end);
      };
    }
    panel.scrollTop=0;
  }
  form.addEventListener('exam-input',syncTokens);
  $('compareButton').onclick = async () => {
    if (comparedText) return resetComparison();
    if (form.elements.mode.value!=='auto' || !query.value.trim() || !current) return;
    const task = comparing = new AbortController();
    const input = comparedText = query.value;
    const panel = $('comparison');
    $('compareButton').textContent = '收起对照';
    $('compareButton').setAttribute('aria-expanded','true');
    panel.hidden = false;
    panel.textContent = '正在对照本机题库…';
    try {
      const res = await fetch('/api/ocr/compare',{
        method:'POST',body:JSON.stringify({mode:'auto',query:input}),
        headers:{'Content-Type':'application/json'},signal:task.signal
      });
      if (!res.ok) throw new Error();
      const data = await res.json();
      if (task!==comparing || query.value!==input) return;
      if (data.message) {
        panel.textContent = data.message;
        return;
      }
      panel.replaceChildren();
      const label = data.refs[0].name+(data.refs.length>1?' 等 '+data.refs.length+' 道题':'');
      node('b',panel,label);
      const key = data.refs[0].id;
      if (/^(?:NV|CA|TR)\d{2}$/.test(key)) {
        const link = node('a',panel,'查看题库原题 ↗');
        link.href = '/bank#'+key;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
      }
      node('p',panel,data.count?'题文有 '+data.count+' 处差异。可能是变题，请以纸面为准。':'题文一致，已忽略空白和全半角差异。仍需核对题型、单位和代码空格。');
      if (data.kind_changed) node('p',panel,'单选或多选标注与题库不同。','risk');
      if (data.multiple) node('p',panel,'多道相似题中只列出最接近的一道。','risk');
      if (data.missing_context) node('p',panel,'此题有共用材料，请确认已拍全。','risk');
      for (const diff of data.differences) {
        const group = node('div',panel);
        const show = (label,text) => {
          const line = node('p',group);
          node('small',line,label);
          line.append(diff.before);
          node('mark',line,text || '〔空〕');
          line.append(diff.after);
        };
        show('输入',diff.seen);
        show('题库',diff.historical);
        const jump = node('button',group,'在题框定位');
        jump.type='button';
        jump.onclick = () => {
          if (query.value!==input) return;
          const offset = n => Array.from(input).slice(0,n).join('').length;
          query.focus();
          query.setSelectionRange(offset(diff.start),offset(diff.end));
        };
      }
      if (data.count>data.differences.length) node('p',panel,'仅列出前 '+data.differences.length+' 处差异。');
    } catch {
      if (task===comparing) panel.textContent = '无法对照，请检查本机服务。';
    }
  };
  // 这些只是常见字形的校对建议。题目本身可能在考错误写法，不自动改动。
  function suggestions(text) {
    const values = new Map();
    const rules = [
      [/\b(?:block|thread)[l1]dx\b/g, t=>t.slice(0,-3)+'Idx'],
      [/(?:—|_+)syncthr[ec]ads(?:[O0]|[（(][）)])/g, ()=>'__syncthreads()'],
      [/(?:cudaDeviceSynchronize|cudaGetLastError|omp_get_thread_num)[O0](?![\w])/g, t=>t.slice(0,-1)+'()'],
      [/\bMPL_?(?:Send|Recv|FLOAT)\b/g, t=>t.replace(/^MPL_?/,'MPI_')],
      [/(?:\blane|\bwarp|线程|块)\s*[O◎](?![a-zA-Z])/gi, t=>t.slice(0,-1)+'0'],
      [/(?:^[A-H]\.\s*|[\[［])O(?=$|[:：\]］])/gm, t=>t.slice(0,-1)+'0'],
      [/\bLl(?=\s+cache\b)/gi, ()=>'L1']
    ];
    for (const [pattern,change] of rules) {
      for (const m of text.matchAll(pattern)) {
        const target = change(m[0]);
        if (target!==m[0] && !values.has(m[0])) values.set(m[0],target);
      }
    }
    return values;
  }
  function locateLine(text) {
    const q = text.trim(), at = query.value.indexOf(q);
    if (!q || at < 0 || query.value.indexOf(q,at+1)>=0) {
      notice('该行已改动、尚未填入或重复出现，请在题框中手动核对。',true);
      return;
    }
    query.focus();
    query.setSelectionRange(at,at+q.length);
    return {at,q};
  }
  function changeLine(text,replacement) {
    const pos = locateLine(text);
    if (!pos) return;
    const {at,q} = pos;
    const changed = query.value.slice(0,at)+replacement+query.value.slice(at+q.length);
    write(changed,'已按你的选择修改这一行',false);
    if (query.value===changed) {
      query.focus();
      query.setSelectionRange(at,at+replacement.length);
    }
  }
  function renderReview(rows, rect) {
    $('scanLines').replaceChildren();
    $('scanReview').hidden = !rows.length;
    $('reviewTitle').textContent = '校对数字与易错行（'+rows.length+'）';
    const build = () => {
      if (!$('scanReview').open || $('scanLines').childElementCount) return;
      for (const r of rows.slice(0,40)) {
        const article = node('article',$('scanLines'));
        const [x,y,w,h] = r.box;
        const x0 = Math.max(0,x-.012), y0 = Math.max(0,y-.08*h);
        const img = frameAt({x:rect.x+x0*rect.w,y:rect.y+y0*rect.h,
          w:Math.min(1-x0,w+.024)*rect.w,h:Math.min(1-y0,h*1.16)*rect.h},1000);
        img.setAttribute('aria-label','对应原图');
        article.append(img);
        node('small',article,r.flags.join(' · '));
        const p = node('p',article);
        // 差异标记仅用于目视核对，绝不据此替换题面。
        const flat = s => s.replace(/\s/g,'').replace(/[！-～]/g,c=>String.fromCharCode(c.charCodeAt(0)-65248));
        const value = flat(r.text), other = r.alternatives.map(flat);
        const parts = r.text.split(/(\b[0-9]+(?:\.[0-9]+)?\b|[<>=!&|%+\-*/\[\]_]+|\b[OiIl]\b)/g);
        for (const [index,part] of parts.entries()) {
          if (index%2 && (!other.length || other.some(s=>s.split(part).length !== value.split(part).length))) node('mark',p,part);
          else p.append(part);
        }
        const action = (label,fn) => {
          const button = node('button',article,label);
          button.type = 'button';
          button.onclick = fn;
        };
        action('在题框定位',()=>locateLine(r.text));
        for (const alt of r.alternatives) {
          node('p',article,'另一读法  '+alt,'alt');
          action('采用此行',()=>changeLine(r.text,alt.trim()));
        }
        for (const [old,value] of suggestions(r.text)) {
          action('核对后将 '+old+' 改为 '+value,()=>{
            changeLine(r.text,r.text.trim().replaceAll(old,value));
          });
        }
      }
    };
    $('scanReview').ontoggle = build;
    if ($('scanReview').open) build();
  }
  function present(data, rect, task) {
    current = data;
    $('scanResult').hidden = false;
    $('scanRaw').textContent = data.raw;
    $('scanWarning').hidden = !data.warnings.length;
    $('scanWarning').textContent = data.warnings.join('\n');
    $('scanBlocks').hidden = !data.blocks.length;
    $('scanPending').hidden = true;
    renderReview(data.review,rect);
    const able = task.replace && task.value === query.value && task.edits === edits;
    // 多题中重复的选项也要用各自的原图，按识别行在整页中的顺序定位。
    let offset=0;
    const positions=data.review.map(row=>{
      const at=data.text.indexOf(row.text.trim(),offset);
      if (at!==-1) offset=at+row.text.trim().length;
      return at;
    });
    let start=0;
    data.blocks.forEach((text,i) => {
      const first=start, end=first+text.length;
      start=end+1;
      const localRows=data.review.filter((_,j)=>positions[j]>=first && positions[j]<end);
      const b = node('button',$('scanBlocks'));
      b.type = 'button';
      node('b',b,String(i+1).padStart(2,'0'));
      node('span',b,text.split('\n')[0]);
      b.title = text;
      b.setAttribute('aria-pressed','false');
      b.onclick = () => {
        for (const other of $('scanBlocks').children) other.setAttribute('aria-pressed',String(b===other));
        renderReview(localRows,rect);
        offer(text,!query.value.trim() || query.value === automatic,'已填入第 '+(i+1)+' 组');
      };
    });
    if (data.multi) {
      notice(data.blocks.length ? '检测到多道题，点选题目或拖框识别。' : '检测到多道题，请在原图上拖框选一道。');
    } else if (data.labels && (data.labels.length<2 || data.labels!=='ABCDEFGH'.slice(0,data.labels.length))) {
      offer(data.text,false);
      notice('选项可能缺失或顺序异常。请检查方向和选区，确认预览后再填入。',true);
    } else {
      offer(data.text,able, (data.turns?'已转正并识别':'已识别')+(data.labels ? ' '+data.labels.length+' 个选项' : '')+
        ' · '+(data.elapsed_ms/1000).toFixed(1)+' 秒');
    }
    if (zoom.open && task.zoomed) unzoom();
  }
  async function recognize(task = begin('正在本机识别…', true)) {
    hideResult();
    try {
      const data = !area && source instanceof Blob ? source : await jpeg(area ? frameAt(area) : canvas);
      if (job !== task) return;
      const result = await request($('codeMode').checked ? '/code' : '', data,task);
      if (job !== task) return;
      if (result.turns) rotate(result.turns);
      const rect = area || {x:0,y:0,w:canvas.width,h:canvas.height};
      finish();
      present(result,rect,task);
    } catch(e) { failure(task,e); }
  }
  async function load(blob) {
    if (!blob) return;
    if (blob.size > 32*1024*1024 || !blob.size) {
      notice('请使用 32 MB 以内的有效图片。',true);
      return;
    }
    closeCamera();
    removePhoto();
    const task = begin('正在本机读取图片…',false);
    let url;
    try {
      const file = await request('/preview',blob,task);
      if (task !== job) return;
      const image = new Image();
      image.src = url = URL.createObjectURL(file);
      await image.decode();
      if (task !== job) return;
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      canvas.getContext('2d').drawImage(image,0,0);
      source = file;
      $('scanner').hidden = false;
      refresh();
      notice('正在本机识别，可直接在图上框选…');
      await recognize(task);
    } catch (e) { failure(task,e); }
    finally { if (url) URL.revokeObjectURL(url); }
  }
  function position(e) {
    const b = canvas.getBoundingClientRect();
    const at = (f,total) => Math.round(Math.min(1,Math.max(0,f))*total);
    return {x:at((e.clientX-b.left)/b.width,canvas.width), y:at((e.clientY-b.top)/b.height,canvas.height)};
  }
  function selection(e) {
    const p = position(e);
    return {x:Math.min(p.x,drag.x),y:Math.min(p.y,drag.y),w:Math.abs(p.x-drag.x),h:Math.abs(p.y-drag.y)};
  }
  canvas.onpointerdown = e => {
    if (!source || e.button !== 0 || !e.isPrimary || drag) return;
    canvas.setPointerCapture(e.pointerId);
    drag = {...position(e),id:e.pointerId};
    refresh();
  };
  canvas.onpointermove = e => {
    if (drag && e.pointerId === drag.id) showArea(selection(e));
  };
  canvas.onpointerup = e => {
    if (!drag || e.pointerId !== drag.id) return;
    const r = selection(e);
    drag = null;
    if (r.w<24 || r.h<24) {
      showArea(area);
      refresh();
      if (!job) notice('请拖出覆盖题干和全部选项的矩形。');
      return;
    }
    area = r;
    showArea(area);
    recognize();
  };
  canvas.onlostpointercapture = canvas.onpointercancel = () => {
    if (!drag) return;
    drag = null;
    showArea(area);
    refresh();
  };
  function rotate(turns) {
    const copy = frameAt({x:0,y:0,w:canvas.width,h:canvas.height});
    let w = copy.width, h = copy.height;
    for (let i=0;i<turns;i++) {
      if (area) area = {x:h-area.y-area.h,y:area.x,w:area.h,h:area.w};
      [w,h] = [h,w];
    }
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.translate(w/2,h/2);
    ctx.rotate(turns*Math.PI/2);
    ctx.drawImage(copy,-copy.width/2,-copy.height/2);
    ctx.restore();
    copy.width = copy.height = 1;
    source = true;
    showArea(area);
  }
  $('scanRotate').onclick = () => {
    manualRotation = true;
    rotate(1);
    recognize();
  };
  $('scanWhole').onclick = () => {area = null; showArea(null); recognize();};
  $('scanLarge').onclick = () => {
    if (zoom.open) return unzoom();
    zoom.append($('scanViewer'));
    $('scanLarge').textContent = '收起';
    zoom.showModal();
  };
  zoom.oncancel = e => {e.preventDefault(); unzoom();};
  $('scanAgain').onclick = $('codeMode').onchange = () => recognize();
  $('scanClose').onclick = removePhoto;
  $('scanCancel').onclick = cancel;
  $('scanReplace').onclick = () => write(draft,'已填入题目',true);
  $('scanAppend').onclick = () => write(query.value.trimEnd()+'\n'+draft,'已追加识别文字',false);
  $('scanUseRaw').onclick = () => {
    offer(current.raw,!query.value.trim() || query.value===automatic,'已选用原文');
    if (!$('scanPending').hidden) $('scanPending').scrollIntoView({block:'nearest'});
  };
  $('scanUndo').onclick = () => {
    if (!undo || query.value !== undo.after) return;
    query.value = undo.before;
    fromImage = undo.fromImage;
    undo = automatic = null;
    controls();
    notice('已撤销上次填入。');
    if (draft && draft!==query.value) {
      $('scanDraft').textContent = draft;
      $('scanPending').hidden = false;
      $('scanReplace').textContent = query.value.trim() ? '替换题目' : '填入题目';
      $('scanAppend').hidden = !query.value.trim();
    }
    syncComparison();
  };
  query.addEventListener('input',() => {
    edits++;
    if (!query.value) fromImage = false;
    automatic = undo = null;
    $('scanUndo').hidden = true;
    if (!job && lastText && query.value !== lastText) {
      notice('可对照图片修改，确认后再提交。');
      lastText = '';
    }
    $('scanAppend').hidden = !query.value.trim();
    $('scanReplace').textContent = query.value.trim() ? '替换题目' : '填入题目';
  });
  form.addEventListener('clearinput',() => {
    cancel();
    fromImage = false;
    automatic = undo = null;
    lastText = '';
    $('scanPending').hidden = true;
    for (const b of $('scanBlocks').children) b.setAttribute('aria-pressed','false');
    notice('');
  });
  document.addEventListener('keydown',e => {
    if (e.key === 'Escape' && !e.isComposing && job && !zoom.open && !camera.open) {
      e.preventDefault();
      cancel();
    }
  },true);
  $('imageOpen').onclick = () => $('imageFile').click();
  $('scanExample').onclick = async () => {
    const sample = document.createElement('canvas');
    sample.width = 1260;
    sample.height = 390;
    const ctx = sample.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0,0,1260,390);
    ctx.fillStyle = '#171819';
    ctx.font = '36px "PingFang SC", sans-serif';
    const lines = [
    "2. 【多选】两个互相独立的非默认 CUDA 流分别为 s 和 t。下列说法哪些成立？",
    "A. 同一流中顺序提交的普通内核按序执行",
    "B. 创建两条流后两个内核必然同时执行",
    "C. 仅等待 s 不能保证无关的 t 已完成",
    "D. 同一事件只能用于同一流内部的依赖"
];
    lines.forEach((s,i)=>ctx.fillText(s,45,76+62*i));
    try { load(await jpeg(sample)); }
    catch { notice('无法生成样题，请直接导入图片。',true); }
  };
  $('imageFile').onchange = e => {
    const file = e.target.files[0];
    e.target.value = '';
    load(file);
  };
  document.addEventListener('paste',e => {
    const image = Array.from(e.clipboardData?.items||[]).find(i=>i.kind==='file' && i.type.startsWith('image/'));
    const file = image?.getAsFile();
    if (file) { e.preventDefault(); load(file); }
  });
  document.addEventListener('dragover',e => {
    if (!Array.from(e.dataTransfer.types).includes('Files')) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
    $('imageDrop').hidden = false;
  });
  document.addEventListener('dragleave',e => { if (!e.relatedTarget) $('imageDrop').hidden = true; });
  document.addEventListener('drop',e => {
    $('imageDrop').hidden = true;
    if (!e.dataTransfer.files.length) return;
    e.preventDefault();
    if (e.dataTransfer.files.length !== 1) return notice('请一次拖入一张图片，多张可依次追加。',true);
    load(e.dataTransfer.files[0]);
  });


  // 仅用户点击拍照时申请视频权限，离开取景器就停掉所有轨道。
  const video = $('cameraFeed'), choice = $('cameraChoice'), shutter = $('shutter');
  function stopCamera() {
    cameraToken++;
    if (stream) stream.getTracks().forEach(t=>t.stop());
    video.srcObject = stream = null;
    shutter.disabled = true;
    $('cameraView').hidden = choice.hidden = true;
  }
  function closeCamera() {
    stopCamera();
    if (camera.open) camera.close();
  }
  async function startCamera(deviceId) {
    stopCamera();
    const token = cameraToken;
    $('cameraHint').textContent = '正在连接摄像头，请允许此本机页面访问相机。';
    if (!navigator.mediaDevices?.getUserMedia) {
      $('cameraHint').textContent = '浏览器未提供摄像头，请使用导入图片或粘贴截图。';
      return;
    }
    try {
      const selected = deviceId ? {deviceId:{exact:deviceId}} : {facingMode:{ideal:'environment'}};
      const next = await navigator.mediaDevices.getUserMedia({video:{
        ...selected,width:{ideal:3840},height:{ideal:2160}
      },audio:false});
      if (cameraToken !== token || !camera.open) {
        next.getTracks().forEach(t=>t.stop());
        return;
      }
      video.srcObject = stream = next;
      $('cameraView').hidden = false;
      await video.play();
      if (cameraToken !== token) return;
      const track = next.getVideoTracks()[0];
      track.onended = () => {
        if (cameraToken !== token) return;
        stopCamera();
        $('cameraHint').textContent = '摄像头已断开，可关闭后重试或导入图片。';
      };
      $('cameraHint').textContent = '让题目正对镜头，尽量占满画面。文字清晰后按空格拍照。';
      shutter.disabled = false;
      shutter.focus();
      const devices = await navigator.mediaDevices.enumerateDevices().catch(()=>[]);
      if (cameraToken !== token) return;
      choice.replaceChildren();
      devices.filter(d=>d.kind==='videoinput' && d.deviceId).forEach((d,i)=>{
        const opt = node('option',choice,d.label || '相机 '+(i+1));
        opt.value = d.deviceId;
        opt.selected = d.deviceId===track.getSettings().deviceId;
      });
      choice.hidden = choice.children.length<2;
    } catch(e) {
      if (token !== cameraToken) return;
      stopCamera();
      const errors = {
        NotAllowedError:'相机权限未开启。可在浏览器及系统隐私设置中允许摄像头，或改用图片。',
        NotFoundError:'没有检测到摄像头，请连接相机或改用图片。',
        NotReadableError:'摄像头可能正被其他应用占用，请关闭后重试或改用图片。'
      };
      $('cameraHint').textContent = errors[e.name] || '无法启动摄像头，请重试或改用图片。';
    }
  }
  $('cameraOpen').onclick = () => {
    cancel();
    camera.showModal();
    startCamera();
  };
  $('cameraClose').onclick = closeCamera;
  camera.oncancel = e => { e.preventDefault(); closeCamera(); };
  choice.onchange = () => startCamera(choice.value);
  shutter.onclick = async () => {
    if (!stream || shutter.disabled || !video.videoWidth) return;
    const token = cameraToken;
    shutter.disabled = true;
    const frame = document.createElement('canvas');
    frame.width = video.videoWidth;
    frame.height = video.videoHeight;
    frame.getContext('2d').drawImage(video,0,0);
    try {
      const file = await jpeg(frame);
      if (token === cameraToken) load(file);
    } catch {
      if (token === cameraToken) {
        closeCamera();
        notice('拍照失败，请重试或导入图片。',true);
      }
    } finally { frame.width = frame.height = 1; }
  };
  camera.addEventListener('keydown',e => {
    if (e.code==='Space' && !e.repeat && e.target!==choice && e.target!==$('cameraClose') && e.target!==$('cameraFile')) {
      e.preventDefault();
      shutter.click();
    }
  });
  $('cameraFile').onclick = () => {closeCamera(); $('imageFile').click();};
  document.addEventListener('visibilitychange',() => { if (document.hidden && camera.open) closeCamera(); });
  window.addEventListener('pagehide',() => {closeCamera(); removePhoto();});
})();
