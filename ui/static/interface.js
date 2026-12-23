'use strict';
function projectData(){try{const d=JSON.parse(atlasStorage.getItem('atlas.projects')||'{}');return d&&typeof d==='object'&&!Array.isArray(d)?d:{};}catch{return {};}}
function projectRules(name){const d=projectData();return Object.hasOwn(d,name)&&typeof d[name]==='string'?d[name]:'';}
function updateProjectLabel(){const name=activeChat?.folder||state.folder||'';$('project-label').hidden=!name;$('project-label').textContent=name;$('project-label').title='Edit project instructions';}
function decorateMessage(msg,tools,chat,entry){
 const save=action(entry.bookmarked?'Saved':'Save',async()=>{const c=await historyStore('get',chat.id);if(!c)return;const e=(entry.id?c.entries.find(x=>x.id===entry.id):null)||c.entries[chat.entries.indexOf(entry)];if(!e)return;e.bookmarked=!e.bookmarked;entry.bookmarked=e.bookmarked;await historyStore('put',c);save.textContent=e.bookmarked?'Saved':'Save';save.setAttribute('aria-pressed',String(e.bookmarked));});
 save.setAttribute('aria-label','Save reply');save.setAttribute('aria-pressed',String(!!entry.bookmarked));tools.append(save);
 const pin=action(entry.pinned?'Unpin':'Pin',async()=>{const c=await historyStore('get',chat.id);if(!c)return;const e=(entry.id?c.entries.find(x=>x.id===entry.id):null)||c.entries[chat.entries.indexOf(entry)];if(!e)return;e.pinned=!e.pinned;entry.pinned=e.pinned;await historyStore('put',c);pin.textContent=e.pinned?'Unpin':'Pin';msg.classList.toggle('pinned-reply',e.pinned);});
 pin.setAttribute('aria-label','Pin reply');tools.append(pin);msg.classList.toggle('pinned-reply',!!entry.pinned);
 tools.append(action('Preview',()=>openArtifactPreview(entry.result,entry.question),'Preview response'));
 const r=entry.result,info=el('details'),summary=el('summary','Response details');info.append(summary);
 info.append(el('p',[modelLabel(r.model_name),r.review,r.auto_reason,r.tokens_per_second?r.tokens_per_second+' tokens/s':''].filter(Boolean).join(' · ')));
 if(r.reliability){
  const labels={reviewed:'Model or evidence review completed',unchecked:'No factual review',needs_attention:'Review recommended',calculated:'Local arithmetic result'};
  info.append(el('p',labels[r.reliability.status]||'Response checks'));
  for(const flag of r.reliability.flags||[])info.append(el('p',flag));
  if(r.reliability.flags?.length)info.open=true;
  info.append(el('small',r.reliability.basis));
  if(r.reliability.reviewer)info.append(el('p','Reviewer: '+modelLabel(r.reliability.reviewer)));
 }
 if(r.reasoning){
  const plan=r.reasoning,detail=el('details');detail.append(el('summary','Adaptive reasoning · '+plan.effort),el('p',plan.reason),el('p',plan.consensus));
  if(plan.benchmark)detail.append(el('p','Recent suite: '+plan.benchmark.passed+'/'+plan.benchmark.total+' exact matches ('+plan.benchmark.suite+'). This is not confidence in this answer.'));
  if(plan.alternative_answer)detail.append(el('p','Independent answer · '+modelLabel(plan.comparison_model)),formattedReply(plan.alternative_answer));
  msg.append(detail);
 }
 if(r.fact_audit){
  const audit=el('details');audit.append(el('summary','Fact checks · '+r.fact_audit.status.replaceAll('_',' ')),el('small',r.fact_audit.basis));
  for(const check of r.fact_audit.checks||[])audit.append(el('p',check.status+' · '+check.detail));
  if(r.fact_audit.status==='needs_attention')audit.open=true;
  msg.append(audit);
 }
 if(r.model_attempts?.length>1)info.append(el('p','Attempted models: '+r.model_attempts.map(modelLabel).join(' → ')));
 if(r.agent_workflow){
  const workflow=el('details',undefined,'agent-workflow');workflow.open=true;
  workflow.append(el('summary','ATLAS agent workflow'));
  for(const step of r.agent_workflow.steps||[]){
    const row=el('div',undefined,'agent-step');
    row.append(el('strong',step.agent),el('span',step.status),el('p',step.detail));workflow.append(row);
  }
  msg.append(workflow);
 }
 if(r.performance)info.append(el('small','Queue '+(r.performance.queue_seconds??0)+'s · Generation '+r.performance.seconds+'s'));
 msg.append(info);
}
let navigationEpoch=0;
function editProject(name=''){$('project-name').value=name;$('project-name').readOnly=!!name;$('project-rules').value=projectRules(name);$('project-editor').showModal();$('project-name').focus();}
function chooseProject(name){state.folder=name;$('chat-filter').value='';$('clear').click();showChats().catch(historyError);}
async function navigation(mode='commands'){
 if(document.querySelector('dialog[open]'))return;
 stopVoice();const epoch=++navigationEpoch,dialog=$('navigator');$('nav-title').textContent=mode==='saved'?'Saved and pinned replies':mode==='projects'?'Projects':'Commands';
 $('nav-search').value='';$('nav-list').textContent='Loading…';dialog.showModal();$('nav-search').focus();
 const commands=[['New chat',()=>$('clear').click()],['Code Studio',()=>$('open-studio').click()],['Voice assistant',()=>miniVoice(true)],['Documents',()=>panel('library')],['Preferences',()=>$('preferences').click()],['New project',()=>editProject()],['All conversations',()=>chooseProject('')],['Split conversation',()=>openSplitPicker()],['Preview latest reply',()=>previewLatest()],['Privacy and recovery',()=>toolPage('privacy')],['Model evaluation',()=>toolPage('evaluation')]];
 let rows=mode==='saved'?[]:mode==='projects'?[commands[5],commands[6]]:[...commands];
 function draw(){const term=$('nav-search').value.toLowerCase();$('nav-list').replaceChildren();for(const [label,fn]of rows.filter(x=>x[0].toLowerCase().includes(term)).slice(0,100)){
 const button=action(label,()=>{
  const moved=mode==='projects'&&window.consumeProjectMove?.();
  dialog.close();
  if(moved&&!['New project','All conversations'].includes(label))return moveWorkspaceChat(moved,label);
  fn();
 });
 if(mode==='projects'&&!['New project','All conversations'].includes(label)){
  button.ondragover=e=>{if(e.dataTransfer.types.includes('application/x-atlas-chat'))e.preventDefault();};
  button.ondrop=async e=>{e.preventDefault();const id=e.dataTransfer.getData('application/x-atlas-chat');if(!id)return;
    dialog.close();await moveWorkspaceChat(id,label);};
 }
 $('nav-list').append(button);
}if(!$('nav-list').children.length)$('nav-list').append(el('p','No matches.'));}
 $('nav-search').oninput=draw;draw();
 try{
 const chats=await historyStore('getAll');if(epoch!==navigationEpoch||!dialog.open)return;
 const entries=mode==='projects'?[...new Set([...Object.keys(projectData()),...chats.map(c=>c.folder).filter(Boolean)])].map(name=>[name,()=>chooseProject(name)]):mode==='saved'?chats.flatMap(c=>c.entries.filter(e=>e.bookmarked||e.pinned).sort((a,b)=>Number(!!b.pinned)-Number(!!a.pinned)).map(e=>[(e.pinned?'Pinned · ':'')+e.question,()=>{openChat(c);$('conversation').children[c.entries.indexOf(e)]?.scrollIntoView({block:'center'}); }])):chats.map(c=>[c.title,()=>openChat(c)]);
 rows=mode==='saved'?entries:[...rows,...entries];draw();
 }catch{$('nav-list').textContent='Unable to read local chats. Check browser storage.';}
}
$('commands').onclick=()=>navigation();$('projects').onclick=()=>navigation('projects');$('saved-answers').onclick=()=>navigation('saved');
$('nav-close').onclick=()=>{window.consumeProjectMove?.();$('navigator').close();};
$('navigator').addEventListener('cancel',()=>window.consumeProjectMove?.());
$('navigator').addEventListener('keydown',e=>{const buttons=[...$('nav-list').querySelectorAll('button')];if(['ArrowDown','ArrowUp'].includes(e.key)&&buttons.length){e.preventDefault();const i=buttons.indexOf(document.activeElement),next=e.key==='ArrowDown'?(i+1)%buttons.length:(i-1+buttons.length)%buttons.length;buttons[next].focus();}else if(e.key==='Enter'&&document.activeElement===$('nav-search')){e.preventDefault();buttons[0]?.click();}});
$('project-close').onclick=()=>$('project-editor').close();$('project-label').onclick=()=>editProject(activeChat?.folder||state.folder);
$('project-form').onsubmit=async e=>{e.preventDefault();const name=$('project-name').value.trim();if(!name)return;try{const data=projectData();Object.defineProperty(data,name,{value:$('project-rules').value,enumerable:true,configurable:true,writable:true});atlasStorage.setItem('atlas.projects',JSON.stringify(data));await vaultFlush();$('project-editor').close();chooseProject(name);}catch{notice('Project could not be saved. Check browser storage.');}};
$('toggle-filter').onclick=()=>{$('chat-filters').hidden=!$('chat-filters').hidden;$('toggle-filter').setAttribute('aria-expanded',String(!$('chat-filters').hidden));if(!$('chat-filters').hidden)$('chat-search').focus();};
document.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(!document.querySelector('dialog[open]'))navigation();}});
let reading=null,readerVersion=0,zoom=100;
async function openReader(id,page=1){window.closeWorkbench?.();const doc=state.docs.find(d=>d.id===id);if(!doc)return notice('This PDF is no longer indexed.');reading={doc,page:Math.max(1,Math.min(doc.pages,Math.floor(page)||1))};$('reader').hidden=false;document.body.classList.add('reading');$('reader-title').textContent=doc.name;$('page-number').max=doc.pages;if(mobile.matches)sidebar(false);displayPage();}
function displayPage(){
 const version=++readerVersion,{doc,page}=reading;$('page-number').value=page;$('page-total').textContent='/ '+doc.pages;$('page-image').hidden=true;$('reader-status').textContent='Loading page…';$('prev-page').disabled=page===1;$('next-page').disabled=page===doc.pages;
 const img=new Image();img.onload=()=>{if(version!==readerVersion)return;$('page-image').src=img.src;$('page-image').alt=doc.name+' · page '+page;$('page-image').hidden=false;$('reader-status').textContent='';};img.onerror=()=>{if(version===readerVersion)$('reader-status').textContent='Unable to display this page.';};img.src='/api/page/'+doc.id+'/'+page;
}
function closeReader(){readerVersion++;reading=null;$('reader').hidden=true;document.body.classList.remove('reading');$('page-image').removeAttribute('src');}
function resetMissingPDF(){if(reading&&!state.docs.some(d=>d.id===reading.doc.id))closeReader();}
$('close-reader').onclick=closeReader;
function turnPage(n){if(reading){reading.page=Math.max(1,Math.min(reading.doc.pages,Math.floor(n)||1));displayPage();}}
$('prev-page').onclick=()=>turnPage(reading.page-1);$('next-page').onclick=()=>turnPage(reading.page+1);$('page-number').onchange=()=>turnPage(Number($('page-number').value));
for(const [id,delta]of [['zoom-in',20],['zoom-out',-20]])$(id).onclick=()=>{zoom=Math.max(60,Math.min(200,zoom+delta));$('page-image').style.width=zoom+'%';};
$('ask-page').onclick=()=>{state.selected=new Set([reading.doc.id]);$('task').value='qa';renderDocuments();sync();$('question').focus();};
updateProjectLabel();
const wikipediaTaskOption=document.createElement('option');wikipediaTaskOption.value='wikipedia';wikipediaTaskOption.textContent='Wikipedia · offline';$('task').append(wikipediaTaskOption);
const networkMode=document.createElement('button');networkMode.id='network-mode';networkMode.type='button';networkMode.className='network-pill';networkMode.setAttribute('aria-pressed','false');document.querySelector('main>header').insertBefore(networkMode,$('preferences'));
const downloadCard=document.createElement('section');downloadCard.id='wiki-download-card';downloadCard.innerHTML='<strong>Wikipedia download</strong><span id="wiki-download-status">Checking…</span><progress id="wiki-download-progress" max="100" value="0"></progress><small id="wiki-download-detail"></small>';document.querySelector('#sidebar').insertBefore(downloadCard,document.querySelector('#sidebar footer'));
function formatBytes(value){if(value<1024**3)return (value/1024**2).toFixed(0)+' MB';return (value/1024**3).toFixed(1)+' GB';}
async function updateWikiDownload(){try{const data=await api('/api/knowledge'),d=data.download||{},card=$('wiki-download-card');if(d.complete){card.hidden=true;return;}if(!d.bytes){card.hidden=true;return;}card.hidden=false;const pct=Math.min(100,d.bytes/d.total*100);$('wiki-download-progress').value=pct;$('wiki-download-status').textContent=pct.toFixed(1)+'%';$('wiki-download-detail').textContent=formatBytes(d.bytes)+' of '+formatBytes(d.total)+' · download continues in background';}catch{}}
updateWikiDownload();setInterval(updateWikiDownload,5000);
function syncNetworkMode(){const offline=$('offline-only').checked||!navigator.onLine;networkMode.textContent=offline?'Offline mode':'Connected mode';networkMode.classList.toggle('connected',!offline);networkMode.setAttribute('aria-pressed',String(!offline));networkMode.title=offline?'Local models and indexed knowledge only':'Online research is available for current information';}
networkMode.onclick=()=>{if(!navigator.onLine){$('offline-only').checked=true;return syncNetworkMode();}$('offline-only').checked=!$('offline-only').checked;$('offline-only').dispatchEvent(new Event('change'));syncNetworkMode();};window.addEventListener('online',syncNetworkMode);window.addEventListener('offline',syncNetworkMode);syncNetworkMode();
