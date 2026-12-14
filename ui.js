'use strict';
const $=id=>document.getElementById(id);
const key=location.hash.slice(1);
let rid=0, current={}, section='videos', dead=false, timer, prev='', lastRuns='', version=0, busy=false;
const sites=[...document.querySelectorAll('[name=site]')];
function alertMsg(text){$('notice').textContent=text;$('notice').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('notice').hidden=true,5500)}
function values(){
  const data={platforms:sites.filter(e=>e.checked).map(e=>e.value),keywords:$('keywords').value,
   match:$('match').checked,detail:$('detail').checked,browser:$('browser').value};
  for(const k of ['delay','comments','limit','scrolls'])data[k]=Number($(k).value);
  if($('manual').checked){data.links=$('links').value;data.limit=20;data.scrolls=12;data.match=false;data.keywords='';}
  if(!$('replies').checked)data.comments=0;
  return data;
}
function update(){
  const manual=$('manual').checked;
  $('searchbox').hidden=$('matchbox').hidden=manual;
  $('linkbox').hidden=!manual;
  $('links').required=manual;
  for(const id of ['keywords','limit','scrolls'])$(id).disabled=manual;
  $('commentopts').hidden=!$('replies').checked;
  $('comments').disabled=!$('replies').checked;
  if($('replies').checked)$('detail').checked=true;
  $('detail').disabled=$('replies').checked;
  const a=values(), n=new Set(a.keywords.split(/[\n,，;；、]+/).map(x=>x.trim()).filter(Boolean)).size*a.platforms.length;
  $('estimate').textContent='共 '+n+' 次搜索，最多匹配 '+(n*a.limit)+' 条视频。重复作品合并，实际条数以页面为准。';
  if(manual)$('estimate').textContent='按网址识别平台，跳过搜索，逐条读取详情。导入链接也会保留在表中，请核对详情状态。';
}
$('config').oninput=update;
$('copy').onclick=()=>{
  const c=current.config;
  if(!c)return;
  for(const e of sites)e.checked=c.platforms.includes(e.value);
  $('manual').checked=!!c.manual;
  if(!c.manual)$('keywords').value=c.keywords.join('\n');
  for(const k of ['limit','scrolls','delay','browser'])$(k).value=c[k];
  $('replies').checked=!!c.comments;
  $('comments').value=c.comments||10;
  $('match').checked=c.match;
  $('detail').checked=c.detail;
  update();alertMsg('已填入设置，开始采集会新建任务。');
};
async function request(path,body){
  const res=await fetch('/'+path,{method:body?'POST':'GET',headers:{'X-Local-Key':key,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  if(!res.ok)throw Error((await res.json()).error||'操作失败');
  return res;
}
function node(tag,text,cls){
  const n=document.createElement(tag);
  if(text!==undefined)n.textContent=text;
  if(cls)n.className=cls;
  return n;
}
function paint(){
  const box=$('results'),d=current;
  const signature=JSON.stringify([section,d[section],d.id,d.label]);
  if(signature===prev)return;
  prev=signature;
  const scroll=box.scrollTop,x=box.scrollLeft;
  box.replaceChildren();
  const isV=section==='videos';
  $('foot').textContent=isV?'预览最近入库的 60 条，导出包含当前任务全部视频与评论。':section==='jobs'?'同一视频可匹配多个关键词，此处按检索项分别统计。':'只展示本次程序运行的最近 30 条消息。';
  const rows=d[section]||[];
  if(!rows.length){
    const e=node('div',undefined,'empty');
    e.append(node('h3',isV?'等待视频入库':section==='jobs'?'还没有检索记录':'还没有运行日志'));
    e.append(node('p',d.active?'正在处理，请留意采集窗口和上方提示。':'选择平台并填写关键词，点击“开始采集”。'));
    box.append(e);return;
  }
  if(section==='logs'){
    for(const s of rows)box.append(node('div',s,'logline'));
  }else{
    const table=node('table'),head=table.createTHead().insertRow(),tb=table.createTBody();
    for(const k of isV?['平台','视频标题或文案','发布者','已采评论','详情状态']:['平台','关键词','匹配数','进度','备注'])head.append(node('th',k));
    for(const v of rows){
      const tr=tb.insertRow();
      const items=isV?[v.platform,v.title||v.vid,v.author||'—',v.nc,v.stage]:[v.platform,v.keyword,v.n,{done:'完成',pending:'未完成',skip:'跳过'}[v.state],v.note||'—'];
      items.forEach((y,i)=>{
        const td=tr.insertCell();
        if(i===1)td.className='wide';
        if(isV&&i===1){
          const a=node('a',y.length>76?y.slice(0,76)+'…':y);
          a.href=v.url;a.target='_blank';a.rel='noopener noreferrer';a.title=y;
          td.append(a,node('div',v.relevance,'muted'));
        }else td.textContent=y;
      });
    }
    box.append(table);
  }
  box.scrollTop=scroll;box.scrollLeft=x;
}
async function sync(){
  if(dead)return;
  const v=++version;
  try{
    const d=await (await request('status?run='+rid)).json();
    if(version!==v||dead)return;
    current=d;rid=d.id;
    const selecting=JSON.stringify(d.runs);
    if(lastRuns!==selecting && d.runs.length){
      $('history').replaceChildren(...d.runs.map(r=>new Option('#'+r.run+'  '+r.created.slice(0,16).replace('T',' ')+'  '+r.state,r.run)));
      lastRuns=selecting;
    }
    if(d.runs.length)$('history').value=rid;
    $('history').disabled=d.active||!d.runs.length;
    const total=d.jobs.length,finished=d.jobs.filter(j=>j.state!=='pending').length;
    $('progress').replaceChildren(document.createTextNode(finished+' '),node('span','/ '+total));
    $('fill').style.width=(total?100*finished/total:0)+'%';
    $('count').textContent=d.count;$('nc').textContent=d.nc;
    $('coverage').textContent=d.covered?'涉及 '+d.covered+' 条视频':'';
    $('status').textContent=d.stopping?'正在停止，等待当前页面返回…':d.active?(d.paused?'已暂停　':'')+d.label:d.state||'等待开始';
    $('hint').hidden=!d.paused;$('hint').textContent=d.reason;
    $('start').disabled=busy||d.active;
    $('pause').textContent=d.paused?'继续采集':'暂停';
    $('pause').classList.toggle('primary',d.paused);
    $('skipSite').hidden=!d.paused;
    for(const id of ['pause','skip','skipSite','stop'])$(id).disabled=!d.active||d.stopping;
    for(const id of ['copy','xlsx','zip'])$(id).disabled=!rid;
    $('restore').disabled=d.active||!rid||d.state==='已完成';
    $('exit').disabled=d.active;
    paint();
  }catch(e){
    if(!dead)$('status').textContent=e.message.includes('fetch')?'本机程序未连接，请检查启动窗口。':e.message;
  }
}
async function act(cmd,args={}){
  if(busy)return;
  busy=true;
  $('start').disabled=true;
  try{
    const res=await(await request('action',{...args,cmd,run:rid})).json();
    if(cmd==='exit'){
      dead=true;
      $('status').textContent='程序已退出，可以关闭本页。';
      document.querySelectorAll('button').forEach(b=>b.disabled=true);
      return;
    }
    rid=res.id;
  }catch(e){alertMsg(e.message)}
  finally{busy=false;await sync()}
}
$('config').onsubmit=e=>{e.preventDefault();act('start',values())};
$('history').onchange=e=>{rid=Number(e.target.value);sync()};
for(const k of ['skip','skipSite','pause','stop','restore','exit'])$(k).onclick=()=>act(k==='pause'&&current.paused?'resume':k);
for(const el of document.querySelectorAll('[data-view]'))el.onclick=()=>{
  section=el.dataset.view;
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('selected',b===el));
  $('results').scrollTop=0;paint()
};
for(const kind of ['zip','xlsx'])$(kind).onclick=async()=>{
  try{
    const n=rid;
    const blob=await(await request(kind+'?run='+n)).blob();
    const url=URL.createObjectURL(blob),a=node('a');
    a.href=url;a.download='文明实践采集_任务'+n+'.'+kind;a.click();
    setTimeout(()=>URL.revokeObjectURL(url),60000);
  }catch(e){alertMsg(e.message)}
};
update();sync();setInterval(sync,1600);
