'use strict';
// Keep unsent work on this origin. Only one tab dispatches each lane.
const queueKey='atlas.queue.v1';
const uid=()=>crypto.randomUUID().replaceAll('-','');
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const queueItems=()=>JSON.parse(atlasStorage.getItem(queueKey)||'[]');
const draftKey=()=> 'atlas.draft.'+(activeChat?.id||(state.folder?'project.'+state.folder:'new'));
function restoreDraft(){
  $('question').value=atlasStorage.getItem(draftKey())||'';
  resizeQuestion();
}
$('question').addEventListener('input',()=>atlasStorage.setItem(draftKey(),$('question').value));
function action(label,fn,title=label){
  const b=el('button',label); b.type='button'; b.title=title;b.setAttribute('aria-label',title);
  b.onclick=()=>Promise.resolve().then(fn).catch(e=>notice(e.message));
  return b;
}
async function changeQueue(fn){
  await navigator.locks.request('atlas-change',async()=>{
    const items=queueItems();
    const imageKeys=items.map(x=>x.body.imageKey).filter(Boolean);
    fn(items);
    atlasStorage.setItem(queueKey,JSON.stringify(items));
    await vaultFlush();
    for(const key of imageKeys)if(!items.some(x=>x.body.imageKey===key))visionStore('delete',key).catch(historyError);
    drawQueue();
  });
}
function enqueue(body){
  if(vaultLocked())return notice('Unlock ATLAS first.');
  if(body.task==='general' && !body.project && !body.imageKey){
    const depth=$('depth').value;
    if(depth==='web'){
      if($('offline-only').checked)return notice('Offline-only mode is enabled. Change Preferences to use Web research.');
      Object.assign(body,{task:'web',offline_only:false,mode:'single'});
    }else if(depth==='research'){
      if(!body.document_ids?.length)return notice('Select a PDF for Research.');
      if(body.model==='atlas-personal')return notice('Select an Ollama model for PDF research.');
      Object.assign(body,{task:'qa',verify:true,retrieval:'adaptive',mode:'single',research:true});
    }else{
      if(['thinking','agents','adaptive'].includes(depth)&&(body.model==='atlas-personal'||body.mode==='compare'))
        return notice('Thinking and Agents require ATLAS Auto or a single Ollama model.');
      body.depth=depth;
      if(depth==='agents')body.agent_role=$('agent-role').value;
      body.scope=scopeForChat(activeChat?.folder||state.folder||'');
    }
  }
  if(['math','dictionary'].includes(body.task))body.scope=scopeForChat(activeChat?.folder||state.folder||'');
  if(body.task==='web'&&$('offline-only').checked)return notice('Offline-only mode is enabled.');
  const from=draftKey();
  const chat=activeChat||{id:uid(),folder:state.folder||'',title:body.question.slice(0,65),entries:[],docs:body.document_ids,task:body.task};
  activeChat=chat;
  updateProjectLabel();
  if(chat.folder&&body.task==='general'&&!body.project&&!body.imageKey)body.instructions=projectRules(chat.folder);
  const item={chat:chat.id,folder:chat.folder||'',title:chat.title,body,id:uid(),queuedAt:Date.now(),quick:['dictionary','math'].includes(body.task)};
  return changeQueue(items=>{
    if(items.length>=20)throw Error('Queue full. Wait for an answer or cancel a request.');
    if(items.some(x=>x.chat===chat.id&&JSON.stringify(x.body)===JSON.stringify(body)))throw Error('This message is already queued.');
    item.priority=$('priority').value;
    const rank=x=>({high:2,low:0}[x.priority]??1);
    // A follow-up cannot overtake an earlier turn from its own chat.
    const after=items.reduce((i,x,j)=>x.started||x.chat===item.chat?j+1:i,0);
    const before=items.findIndex((x,i)=>i>=after&&rank(x)<rank(item));
    items.splice(before<0?items.length:before,0,item);
  }).then(()=>{
    if(activeChat===chat&&$('question').value.trim()===body.question){
      $('question').value='';resizeQuestion();atlasStorage.removeItem(from);atlasStorage.removeItem(draftKey());
    }
    notice();pump();return true;
  }).catch(e=>{if(handsSession)stopVoice();notice(e.message);});
}
function timingKey(item){return 'atlas.seconds.'+item.body.task+'.'+item.body.model;}
function recordTime(item){
  const key=timingKey(item);
  const elapsed=Math.round((Date.now()-item.started)/1000);
  if(elapsed>0&&elapsed<600){
    const old=Number(atlasStorage.getItem(key))||elapsed;
    atlasStorage.setItem(key,String(Math.round((old*2+elapsed)/3)));
  }
}
function drawQueue(){
  const items=queueItems(),box=$('queue');
  box.hidden=!items.length;box.replaceChildren();
  const active=items.find(x=>x.started&&!x.error&&!x.quick);
  $('stop-generation').hidden=!active;
  $('stop-generation').onclick=()=>active&&cancelItem(active.id);
  let position=0,wait=0;
  for(const item of items){
    const row=el('div',undefined,'queued-item');
    const status=item.error?'Paused':item.cancel?'Stopping':item.started?'Running':'#'+(++position);
    const title=action(item.body.question,()=>visit(item));
    if(!item.quick&&!item.error){
      if(!item.started&&wait>0&&Number.isFinite(wait)){
        title.title+=' · Estimated wait '+wait+'s';
        row.append(el('small','~'+wait+'s'));
      }
      const seconds=Number(atlasStorage.getItem(timingKey(item)));
      const elapsed=item.started?Math.round((Date.now()-item.started)/1000):0;
      wait+=seconds?Math.max(1,seconds-elapsed):Infinity;
    }
    title.className='queue-question';
    row.append(el('span',status+(item.priority==='high'?' ↑':item.priority==='low'?' ↓':'')),title);
    if(item.error){
      row.append(el('span',item.error,'queue-error'),action('Retry',async()=>{
        await changeQueue(list=>{
          const x=list.find(v=>v.id===item.id);
          if(x){x.started=0;x.error='';x.id=uid();x.attempt=0;}
        });pump();
      }));
    }else if(!item.started){
      row.draggable=true;
      if(position>1)row.append(action('⇈',async()=>{
        await changeQueue(list=>{
          const i=list.findIndex(x=>x.id===item.id);
          const first=list.findIndex(x=>!x.started);
          if(first>=0&&i>first&&!list[i].started)list.splice(first,0,list.splice(i,1)[0]);
        });
        pump();
      },'Run next'));
      row.ondragstart=e=>e.dataTransfer.setData('text/plain',item.id);
      row.ondragover=e=>e.preventDefault();
      row.ondrop=e=>{
        e.preventDefault();
        const id=e.dataTransfer.getData('text/plain');
        changeQueue(list=>{
          const i=list.findIndex(x=>x.id===id),j=list.findIndex(x=>x.id===item.id);
          if(i>=0&&j>=0&&!list[i].started&&!list[j].started)list.splice(j,0,list.splice(i,1)[0]);
        }).then(pump).catch(e=>notice(e.message));
      };
      for(const [symbol,direction] of [['↑',-1],['↓',1]]){
        const b=action(symbol,()=>changeQueue(list=>{
          const i=list.findIndex(x=>x.id===item.id),j=i+direction;
          if(list[j]&&list[i]&&!list[j].started&&!list[i].started)[list[j],list[i]]=[list[i],list[j]];
        }),direction<0?'Move earlier':'Move later');
        const neighbor=items[items.indexOf(item)+direction];
        b.disabled=!neighbor||!!neighbor.started;row.append(b);
      }
    }
    row.append(action('×',()=>cancelItem(item.id),'Cancel request'));box.append(row);
  }
}
async function visit(item){
  const chat=await historyStore('get',item.chat);
  openChat(chat||{id:item.chat,folder:item.folder||'',title:item.title,entries:[],docs:item.body.document_ids,task:item.body.task});
}
async function cancelItem(id){
  await changeQueue(list=>{
    const i=list.findIndex(x=>x.id===id);
    if(i<0)return;
    if(list[i].started&&!list[i].error)list[i].cancel=true;
    else list.splice(i,1);
  });
  if(queueItems().some(x=>x.id===id&&x.cancel)){
    try{await jsonPost('/api/cancel',{id});}catch{notice('Waiting to reconnect and stop.');}
  }
  pump();
}
const previews=new Map();
function showActive(){
  for(const x of queueItems())if(x.started&&!x.error)showPreview(x,previews.get(x.id)||'');
}
function showPreview(x,text){
  previews.set(x.id,text);
  if(!x.chat||activeChat?.id!==x.chat)return;
  const pane=$('conversation');
  let msg=$('run-'+x.id);
  const follow=pane.scrollHeight-pane.scrollTop-pane.clientHeight<100;
  if(!msg){
    $('welcome')?.remove();
    msg=el('article',undefined,'message');msg.id='run-'+x.id;
    msg.append(el('div',x.body.question,'question'),el('div',undefined,'answer streaming'));pane.append(msg);
  }
  const stream=msg.lastChild;
  stream.textContent=text||'Working locally…';
  if(follow)pane.scrollTop=pane.scrollHeight;
}
function subscribe(item){
  return new Promise((resolve,reject)=>{
    const events=new EventSource('/api/events/'+item.id);
    let timer;
    function close(){events.close();clearTimeout(timer);}
    function lost(){close();reject(Error('Stream disconnected'));}
    events.onerror=lost;
    events.onmessage=e=>{
      clearTimeout(timer);timer=setTimeout(lost,20000);
      const job=JSON.parse(e.data);
      if(['running','queued'].includes(job.status))showPreview(item,job.preview||'');
      else {close();resolve(job);}
    };
    timer=setTimeout(lost,20000);
  });
}
function recent(chat,scope){
  const history=[];let size=0;
  for(const entry of [...(chat?.entries||[])].reverse()){
    if(entry.result.task_type!=='general'||entry.request?.projectRequired||(scope!==undefined&&(entry.request?.scope||'')!==scope))continue;
    if(history.length===6)break;
    const remaining=5000-size-entry.question.length;
    if(remaining<180)break;
    const answer=entry.result.answer.length>remaining
      ? entry.result.answer.slice(0,Math.floor((remaining-22)/2))+'\n[Excerpt shortened]\n'+entry.result.answer.slice(-Math.floor((remaining-22)/2))
      : entry.result.answer;
    size+=entry.question.length+answer.length;
    history.unshift([entry.question,answer]);
  }
  return history;
}
async function deliver(item,result){
  const {question,task,document_ids}=item.body;
  const chat=await historyStore('get',item.chat)||{id:item.chat,folder:item.folder||'',title:item.title,entries:[]};
  if(chat.entries.some(e=>e.id===item.id))return;
  const {project,imageKey,...request}=item.body;
  if(project||imageKey)request.projectRequired=true;
  chat.entries.push({id:item.id,question,result,request});
  Object.assign(chat,{updated:Date.now(),docs:document_ids,task});
  if(!result.app_plan&&!result.computer_plan)await historyStore('put',chat);
  if(activeChat?.id===item.chat){
    activeChat=chat;window.trackWorkspaceChat?.(chat);
    const msg=$('run-'+item.id)||el('article',undefined,'message');
    msg.removeAttribute('id');msg.replaceChildren(el('div',question,'question'));
    const pane=$('conversation'),follow=pane.scrollHeight-pane.scrollTop-pane.clientHeight<120;
    renderAnswer(msg,result);messageActions(msg,chat,chat.entries.length-1);pane.append(msg);
    if(follow)pane.scrollTop=pane.scrollHeight;
    if(!capture&&!document.hidden&&(!item.body.voiceSession||item.body.voiceSession===handsSession)){
      $('mini-text').textContent=result.answer.slice(0,600);
      speakReply(result.answer);
    }
  }
  await showChats();
  if(result.task_type!=='general')refreshArtifacts().catch(e=>notice(e.message));
}
async function execute(item){
  const known=await historyStore('get',item.chat);
  if(known?.entries.some(e=>e.id===item.id))return;
  const body={...item.body,request_id:item.id,priority:item.priority||"normal",history:item.body.task==='general'?recent(known,item.body.scope):[]};
  if(body.imageKey){
    body.history=[];
    body.images=await visionStore('get',body.imageKey);
    if(!body.images)throw Error('Queued images unavailable. Cancel and reattach the images.');
  }else if(body.task==='general'){
    await assetsReady;
    if(item.folder&&!body.project&&body.instructions===undefined)body.instructions=projectRules(item.folder);
    if(!body.project&&atlasStorage.getItem('atlas.memory.on')==='true'){
      body.memory=recallNotes(body.scope||'',body.question);
      const bank=activeNoteText(body.scope||'');
      if(bank.length>1600)body.note_bank=bank;
    }
    if(!body.project&&atlasStorage.getItem('atlas.recap')!=='false')body.recap=olderContext(known,body.question,body.scope);
    if(!body.project&&atlasStorage.getItem('atlas.memory.on')==='true'&&atlasStorage.getItem('atlas.memory.cross')==='true'){
      const cross=await crossContext(item.chat,body.question,body.scope||'');
      body.recap=[body.recap?.slice(0,900),cross?.slice(0,899)].filter(Boolean).join('\n');
    }
    if(body.project)body.history=[];
  }
  if(body.task==='web')body.offline_only=$('offline-only').checked||body.offline_only===true;
  const unsafe=!['general','dictionary','web','math'].includes(body.task);
  showPreview(item,'');
  let submit=!item.started;
  item.started=item.started||Date.now();
  await changeQueue(list=>{
    const x=list.find(v=>v.id===item.id);
    if(x)x.started=x.started||Date.now();
  });
  for(let attempt=0;attempt<4;attempt++){
    try{
      const current=queueItems().find(x=>x.id===item.id);
      if(!current)return;
      if(current.cancel){
        await jsonPost('/api/cancel',{id:item.id});notice('Generation stopped.');return;
      }
      if(submit){
        await jsonPost(body.imageKey?'/api/vision':'/api/tasks',body);
        submit=false;
        if(queueItems().find(x=>x.id===item.id)?.cancel)continue;
      }
      const job=await subscribe(item);
      if(job.status==='missing'){
        if(unsafe)throw Object.assign(Error('Check saved revisions before retrying.'),{permanent:true});
        submit=true;continue;
      }
      if(job.status==='cancelled'){notice('Generation stopped.');return;}
      if(job.status==='error'){
        if(!unsafe&&body.task==='general'&&attempt<1&&/Local chat failed|Ollama is unavailable/.test(job.error)){
          const next=uid();
          await changeQueue(list=>{const x=list.find(v=>v.id===item.id);if(x)x.id=next;});
          $('run-'+item.id)?.remove();previews.delete(item.id);
          item.id=body.request_id=next;submit=true;await delay(900);continue;
        }
        throw Object.assign(Error(job.error),{permanent:true});
      }
      await deliver(item,job.result);recordTime(item);return;
    }catch(e){
      if(e.permanent||attempt===3||(e.status&&e.status<500&&e.status!==429))throw e;
      if(unsafe&&submit&&!e.status)submit=false;
      showPreview(item,'Reconnecting…');await delay(600*2**attempt);
    }
  }
  throw Error('Connection interrupted. Retry when ATLAS is available.');
}
async function worker(quick){
  while(true){
    const items=queueItems();
    const eligible=items.filter((x,i)=>x.quick===quick&&!x.error&&!items.slice(0,i).some(v=>v.chat===x.chat));
    const aged=eligible.filter(x=>x.queuedAt&&Date.now()-x.queuedAt>=60000).sort((a,b)=>a.queuedAt-b.queuedAt);
    const item=items.find(x=>x.quick===quick&&x.started&&!x.error)||aged[0]||eligible[0];
    if(!item)return;
    let error;
    try{await execute(item);}catch(e){error=e.message;notice(error);}
    $('run-'+item.id)?.remove();previews.delete(item.id);
    await changeQueue(list=>{
      const i=list.findIndex(x=>x.id===item.id);
      if(i<0)return;
      if(error&&!list[i].cancel)list[i].error=error;
      else list.splice(i,1);
    });
    if(error||item.cancel){
      if(handsSession){stopVoice();voiceStatus(error||'Request stopped.');}
    }
    resumeHands();pump();
  }
}
function pump(){
  if(vaultLocked())return;
  for(const quick of [false,true]){
    navigator.locks.request('atlas-worker-'+quick,{ifAvailable:true},lock=>lock&&worker(quick)).catch(e=>notice(e.message));
  }
}
window.addEventListener('storage',e=>{
  if(e.key===queueKey){
    drawQueue();showChats().catch(historyError);pump();
    const completed=JSON.parse(e.oldValue||'[]').filter(old=>!queueItems().some(x=>x.id===old.id));
    if(activeChat&&completed.some(x=>x.chat===activeChat.id)){
      historyStore('get',activeChat.id).then(chat=>{
        if(chat&&activeChat?.id===chat.id&&chat.entries.length>activeChat.entries.length)openChat(chat);
      }).catch(historyError);
    }
  }
});

const md=window.markdownit({html:false,linkify:false,breaks:true}).disable(['image','link','autolink']);
function markdownBlock(text){
  const block=el('div',undefined,'reply-prose markdown');
  // Render only parser-generated markup. No HTML, links or remote images from responses.
  const math=[];
  const protectedText=text.replace(/\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$\$[\s\S]*?\$\$|\$[^$\n]+?\$/g,value=>{
    math.push(value);return '\uE000'+(math.length-1)+'\uE001';
  });
  block.innerHTML=md.render(protectedText);
  const walker=document.createTreeWalker(block,NodeFilter.SHOW_TEXT);
  while(walker.nextNode()){
    const node=walker.currentNode;
    node.data=node.data.replace(/\uE000(\d+)\uE001/g,(s,i)=>math[i]||s);
  }
  renderMathInElement(block,{output:'mathml',trust:false,maxExpand:200,maxSize:10,throwOnError:false,
    delimiters:[{left:'$$',right:'$$',display:true},{left:'\\[',right:'\\]',display:true},
      {left:'\\(',right:'\\)',display:false},{left:'$',right:'$',display:false}]});
  for(const p of block.querySelectorAll('p')){
    if(p.textContent.length>90&&!p.textContent.includes('Wiktionary contributors via Kaikki')){
      const b=copyControl(p.innerText,'Copy paragraph');b.classList.add('copy-paragraph');p.after(b);
    }
  }
  return block;
}
function decorateCode(pre,bar,value,lang,kind){
  const code=el('code',value);
  if(kind!=='output'&&value.length<60000&&hljs.getLanguage(lang)){
    code.innerHTML=hljs.highlight(value,{language:lang,ignoreIllegals:true}).value;
  }
  if(kind==='code'){
    const nums=el('span',value.split('\n').map((_,i)=>i+1).join('\n'),'line-numbers');
    nums.setAttribute('aria-hidden','true');pre.append(nums);
    const ext=({python:'py',javascript:'js',typescript:'ts',ruby:'rb',rust:'rs'})[lang]||lang.replace(/[^a-z0-9]/g,'')||'txt';
    bar.append(action('Open in Code',()=>openSnippet('snippet.'+ext,value)));
    bar.append(action('Download',()=>{
      const a=el('a');a.download='atlas.'+ext;a.href=URL.createObjectURL(new Blob([value],{type:'text/plain'}));
      a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
    }));
  }
  pre.append(code);
}
function messageActions(msg,chat,index){
  const entry=chat.entries[index],r=entry.result;
  if(r.app_plan)return;
  const tools=el('div',undefined,'message-tools');
  decorateMessage(msg,tools,chat,entry);
  async function branch(mode){
    if(state.busy)return;
    const next={...chat,id:uid(),updated:Date.now(),pinned:false,archived:false,
      title:'Branch · '+entry.question.slice(0,48),entries:chat.entries.slice(0,index+(mode==='Branch'?1:0))};
    const req=entry.request||{task:'general',question:entry.question,document_ids:chat.docs};
    next.task=req.task;next.docs=req.document_ids;
    if(next.entries.length)await historyStore('put',next);
    openChat(next);showChats().catch(historyError);
    if(mode==='Branch')return;
    $('question').value=entry.question;resizeQuestion();$('question').focus();
    if(mode==='Regenerate')enqueue({...req,model:$('model').value});
    else atlasStorage.setItem(draftKey(),entry.question);
  }
  if(!entry.request?.projectRequired&&entry.request?.task!=='edit'&&(entry.request||r.task_type==='general')){
    for(const label of ['Edit','Regenerate'])tools.append(action(label,()=>branch(label),label+' in a new branch'));
  }
  tools.append(action('Branch',()=>branch('Branch')));
  for(const [symbol,score] of [['👍',1],['👎',-1]]){
    const b=action(symbol,async()=>{
      const saved=await historyStore('get',chat.id);
      if(!saved)return;
      const value=saved.entries[index].feedback===score?0:score;
      saved.entries[index].feedback=value;
      await historyStore('put',saved);
      if(r.task_type==='general'&&typeof r.model_name==='string'&&r.model_name.includes(':')&&entry.id&&!chat.temporary){
        jsonPost('/api/model-feedback',{id:entry.id,model:r.model_name,vote:value}).catch(()=>{});
      }
      for(const btn of tools.querySelectorAll('[data-score]'))btn.setAttribute('aria-pressed',String(Number(btn.dataset.score)===value));
      await showChats();
    },score>0?'Helpful':'Unhelpful');
    b.dataset.score=score;b.setAttribute('aria-pressed',String(entry.feedback===score));tools.append(b);
  }

  if(r.task_type==='general'&&!['English dictionary','Local calculator','Offline availability check','ATLAS Math'].includes(r.model_name)){

    tools.append(action('Find PDF evidence',()=>{
      if(!state.selected.size){
        $('task').value='sources';sync();panel('library');notice('Select PDFs and click Find PDF evidence again.');return;
      }
      enqueue({task:'sources',question:entry.question,model:'',document_ids:[...state.selected]});
    }));
  }
  if(r.answer)tools.append(action('Teach',()=>teach(entry)));
  tools.append(action('Remember',()=>openMemory(entry.question)));
  const more=el('details',undefined,'reply-more'),summary=el('summary','More');
  more.append(summary);
  for(const b of [...tools.children])if(['Teach','Remember','Find PDF evidence','Branch','👍','👎'].includes(b.textContent))more.append(b);
  tools.append(more);msg.append(tools);
}
const pane=$('conversation');
pane.addEventListener('scroll',()=>{$('bottom').hidden=pane.scrollHeight-pane.scrollTop-pane.clientHeight<200;});
$('bottom').onclick=()=>pane.scrollTo({top:pane.scrollHeight,behavior:document.documentElement.classList.contains('reduce')?'auto':'smooth'});
let matchIndex=0;
function findMessage(){
  const term=$('find-text').value.trim().toLowerCase();
  const messages=[...pane.querySelectorAll('.message')];
  messages.forEach(m=>m.classList.remove('matched'));
  const matches=messages.filter(m=>term&&m.textContent.toLowerCase().includes(term));
  const hit=matches[matchIndex%matches.length];
  $('next-match').textContent=matches.length?'Next · '+(matchIndex%matches.length+1)+'/'+matches.length:'No matches';
  if(hit){hit.classList.add('matched');hit.scrollIntoView({block:'center'});}
}
$('find-chat').onclick=()=>{$('find-bar').hidden=false;$('find-text').focus();};
$('next-match').onclick=()=>{matchIndex++;findMessage();};
$('find-text').oninput=()=>{matchIndex=0;findMessage();};
$('close-find').onclick=()=>{$('find-bar').hidden=true;$('find-text').value='';findMessage();};
document.addEventListener('keydown',e=>{
  if(e.key==='Escape')$('close-find').click();
  if(document.querySelector('dialog[open]'))return;
  if((e.metaKey||e.ctrlKey)&&e.key==='f'){e.preventDefault();$('find-chat').click();}
  if((e.metaKey||e.ctrlKey)&&e.shiftKey&&e.key.toLowerCase()==='o'){e.preventDefault();$('clear').click();}
});
function theme(name){
  document.documentElement.dataset.theme=name;
  $('theme').textContent=name[0].toUpperCase()+name.slice(1);
  $('theme').setAttribute('aria-label','Change theme · '+name);
  $('theme').title='Change theme';
}
theme(atlasStorage.getItem('atlas.theme')||'dark');
$('theme').onclick=()=>{
  const next=({dark:'light',light:'oled',oled:'dark'})[document.documentElement.dataset.theme];
  theme(next);atlasStorage.setItem('atlas.theme',next);
};
const assetsReady=new Promise(resolve=>document.addEventListener('DOMContentLoaded',resolve,{once:true}));
Promise.all([initialRefresh,assetsReady]).then(async()=>{
  restoreDraft();drawQueue();
  const pending=queueItems()[0];
  if(pending&&!activeChat&&!$('question').value)await visit(pending);
  pump();
}).catch(e=>notice(e.message));

const preferences=['typeface','compact','reduce','accent','font-size','economy','priority','offline-only'];
function applySettings(){
  const root=document.documentElement;
  root.style.setProperty('--reading-font',$('typeface').value);
  root.style.setProperty('--accent',$('accent').value);
  root.style.setProperty('--chat-size',$('font-size').value+'px');
  for(const id of ['compact','reduce'])root.classList.toggle(id,$(id).checked);
}
for(const id of preferences){
  const input=$(id),key='atlas.pref.'+id;
  const attr=input.type==='checkbox'?'checked':'value';
  if(atlasStorage.getItem(key)!==null)input[attr]=JSON.parse(atlasStorage.getItem(key));
  input.onchange=()=>{atlasStorage.setItem(key,JSON.stringify(input[attr]));applySettings();};
}
applySettings();
$('preferences').onclick=async()=>{
  $('prefs').showModal();
  const chats=await historyStore('getAll');
  $('storage-info').textContent=chats.length+' chats · '+(new Blob([JSON.stringify(chats)]).size/1048576).toFixed(2)+' MB of chat data on this browser';
};
$('preload').onclick=async()=>{
  const status=$('preload-status');
  $('preload').disabled=true;status.textContent=' Loading…';
  try{
    const task=await jsonPost('/api/preload',{model:$('model').value});
    const job=await subscribe({id:task.job_id});previews.delete(task.job_id);
    status.textContent=job.result?' Ready · '+modelLabel(job.result.model):' '+(job.error||'Loading interrupted.');
  }catch(e){status.textContent=' '+e.message;}
  finally{$('preload').disabled=false;}
};
// Keep other tabs able to take over after a worker tab is closed.
setInterval(()=>{
  if(!document.hidden&&queueItems().length)pump();
},4000);
setInterval(async()=>{
  if(document.hidden||state.busy)return;
  try{
    const health=await api('/api/health');
    if(state.online!==health.ollama)await refresh();
    else $('health').textContent=health.ollama?'Ollama connected · local':'Ollama is offline';
    $('health-dot').classList.toggle('ready',health.ollama);
  }catch{
    $('health').textContent='Reconnecting to ATLAS…';
    $('health-dot').classList.remove('ready');
  }
},30000);
