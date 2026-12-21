'use strict';

const sections=['memory','studio','monitor','learning'];
function memoryIndicator(){
  $('open-tools').textContent=(localStorage.getItem('atlas.memory.on')==='true'?'Memory on':'Memory')+' · Diagnostics';
}
memoryIndicator();
let monitorTimer,lastReport,monitorBusy=false;
function toolPage(id){
  clearInterval(monitorTimer);
  for(const key of sections)$(key).hidden=key!==id;
  for(const b of document.querySelectorAll('[data-tool]'))b.setAttribute('aria-pressed',String(b.dataset.tool===id));
  if(!$('tools').open)$('tools').showModal();
  if(id==='studio'){$('studio-model').textContent=modelLabel($('model').value);requestAnimationFrame(alignPaint);}
  if(id==='learning')loadLearning();
  if(id==='monitor'){updateMonitor();monitorTimer=setInterval(updateMonitor,3000);}
  if(id==='memory')$('recap').textContent=olderContext(activeChat,$('question').value)||'Recent chat fits the current history window.';
}
$('tools').onclose=()=>clearInterval(monitorTimer);
$('close-tools').onclick=()=>$('tools').close();
for(const b of document.querySelectorAll('[data-tool]'))b.onclick=()=>toolPage(b.dataset.tool);
$('open-tools').onclick=()=>openMemory();

function olderContext(chat,question,scope=localStorage.getItem('atlas.scope')||''){
  const entries=(chat?.entries||[]).filter(e=>e.result.task_type==='general'&&!e.request?.projectRequired&&(e.request?.scope||'')===scope);
  const old=entries.slice(0,Math.max(0,entries.length-recent({entries}).length)).slice(-100);
  const keywords=new Set(question.toLowerCase().match(/[a-z0-9]{4,}/g)||[]);
  const scored=old.map((e,i)=>{
    const line=e.question.slice(0,200)+' → '+e.result.answer.slice(0,210);
    let score=0;
    for(const word of keywords)if(line.toLowerCase().includes(word))score++;
    return {line,score,i};
  });
  return scored.sort((a,b)=>b.score-a.score||b.i-a.i).slice(0,4).sort((a,b)=>a.i-b.i).map(e=>e.line).join('\n').slice(0,1800);
}
function openMemory(add=''){
  stopVoice();
  $('remember-me').checked=localStorage.getItem('atlas.memory.on')==='true';
  loadScopes();
  $('recall').checked=localStorage.getItem('atlas.recap')!=='false';
  $('note-status').textContent='';
  if(add){
    const combined=[$('notes').value,add].filter(Boolean).join('\n');
    if(combined.length<=12000)$('notes').value=combined;
    $('note-status').textContent=combined.length>12000?'Make space before adding this note.':'Review this note, then enable memory and save.';
  }
  listNotes();toolPage('memory');
}
$('save-notes').onclick=()=>{
  localStorage.setItem(noteKey($('scope').value),$('notes').value);
  listNotes();
  localStorage.setItem('atlas.memory.on',String($('remember-me').checked));
  memoryIndicator();
  $('note-status').textContent=$('remember-me').checked?'Saved · memory on':'Saved · memory off';
};
$('recall').onchange=()=>localStorage.setItem('atlas.recap',String($('recall').checked));
$('forget').onclick=()=>{
  if(!confirm('Delete notes in the selected scope? Previous chats stay in history.'))return;
  const id=$('scope').value;
  localStorage.removeItem(noteKey(id));
  if(id){
    localStorage.setItem('atlas.scopes',JSON.stringify(scopes().filter(x=>x.id!==id)));
    localStorage.removeItem('atlas.scope');
  }else localStorage.removeItem('atlas.memory.on');
  memoryIndicator();openMemory();$('note-status').textContent='Memory erased.';
};

function downloadText(name,value){
  const a=el('a');a.download=name;a.href=URL.createObjectURL(new Blob([value],{type:'text/plain'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
async function updateMonitor(){
  if(monitorBusy)return;
  monitorBusy=true;
  try{
    const d=lastReport=await api('/api/diagnostics');
    $('ram').value=100*(1-d.available_gib/d.total_gib);
    $('ram').title=Math.round($('ram').value)+'% of system RAM in use';
    $('monitor-state').textContent=(d.online?'Ollama connected':'Ollama offline')+' · '+d.models.map(modelLabel).join(' · ');
    const stats=$('stats');stats.replaceChildren();
    for(const [key,value] of Object.entries({
      'CPU usage':d.cpu+'%','Resource policy':d.resources.thermal?'CPU throttled':d.resources.low_ram?'Low RAM':d.resources.low_battery?'Battery saver':'Standard',
      'Available memory':d.available_gib+' / '+d.total_gib+' GiB','Disk free':d.free_disk_gib+' GiB',
      'Python RSS':d.python_mib+' MiB','Ollama RSS':d.ollama_mib+' MiB',
      'Browser queue':queueItems().length,'Server running':d.jobs.running||0,
      'Recent failures':d.jobs.error||0,'Recent cancellations':d.jobs.cancelled||0,...d.checks})){
      const tile=el('div');tile.append(el('small',key),el('strong',typeof value==='boolean'?(value?'Installed':'Missing'):String(value)));stats.append(tile);
    }
    $('metrics').replaceChildren(el('p','Time to first visible text · total time · generation rate · input tokens / context'));
    const peak=Math.max(1,...d.samples.map(s=>s.tokens_per_second||0));
    for(const s of [...d.samples].reverse()){
      if(s.tokens_per_second){
        const speed=el('meter');speed.max=peak;speed.value=s.tokens_per_second;
        speed.setAttribute('aria-label',modelLabel(s.model_name)+' generation speed');
        $('metrics').append(speed);
      }
      const perf=s.performance;
      $('metrics').append(el('p',modelLabel(s.model_name)+' · '+(perf.first_text==null?'—':perf.first_text+'s')+' · '+perf.seconds+'s · '+
        (s.tokens_per_second?s.tokens_per_second+' tok/s':'—')+' · '+(s.context_window?(s.prompt_tokens??'—')+' / '+s.context_window:'—')));
    }
  }catch(e){$('monitor-state').textContent=e.message;}
  finally{monitorBusy=false;}
}
$('report').onclick=()=>{if(lastReport)downloadText('ATLAS-diagnostics.json',JSON.stringify(lastReport,null,2));};

function noteKey(id){return id?'atlas.notes.'+id:'atlas.notes';}
function scopes(){return JSON.parse(localStorage.getItem('atlas.scopes')||'[]');}
function loadScopes(){
  const select=$('scope');
  select.replaceChildren(new Option('Personal',''));
  for(const x of scopes())select.add(new Option(x.name,x.id));
  select.value=localStorage.getItem('atlas.scope')||'';
  $('notes').value=localStorage.getItem(noteKey(select.value))||'';
  listNotes();
}
function listNotes(){
  const lines=$('notes').value.split('\n');
  const box=$('note-list');box.replaceChildren();
  lines.forEach((line,i)=>{
    if(!line.trim())return;
    const row=el('div');
    row.append(el('span',line),action('Remove',()=>{
      lines.splice(i,1);$('notes').value=lines.join('\n');listNotes();
      $('note-status').textContent='Save notes to apply removal.';
    }));
    box.append(row);
  });
}
$('notes').oninput=listNotes;
$('scope').onchange=()=>{
  localStorage.setItem('atlas.scope',$('scope').value);
  openMemory();
};
$('add-scope').onclick=()=>{
  const name=$('scope-name').value.trim();
  if(!name)return;
  const id=uid();
  localStorage.setItem('atlas.scopes',JSON.stringify([...scopes(),{name,id}]));
  localStorage.setItem('atlas.scope',id);
  $('scope-name').value='';openMemory();
};
$('export-notes').onclick=()=>downloadText('ATLAS-notes.txt',$('notes').value);
function recallNotes(id,question){
  const text=localStorage.getItem(noteKey(id))||'';
  const aliases={coding:'code',programming:'code',program:'code',colour:'color',favourite:'favorite',
    prefer:'preference',preferred:'preference',job:'work',occupation:'work',concise:'short',brief:'short'};
  const words=s=>(s.toLowerCase().match(/[\p{L}\p{N}]+/gu)||[]).map(w=>aliases[w]||w)
    .filter(w=>w.length>2&&!['the','for','how','can','what','and','are','with','you','was','that'].includes(w));
  const query=new Set(words(question));
  const ranked=text.split('\n').map(line=>{
    const score=words(line).filter(w=>query.has(w)).length;
    return {line,score:line.startsWith('*')?1000:score};
  }).filter(x=>x.score||text.length<=1600).sort((a,b)=>b.score-a.score);
  return ranked.map(x=>x.line).join('\n').slice(0,1600);
}

let temporaryTurns=[],privateJob=null;
$('temporary').onclick=()=>{stopVoice();$('private-chat').showModal();$('private-question').focus();};
$('end-private').onclick=()=>$('private-chat').close();
$('private-chat').onclose=()=>{
  const id=privateJob;privateJob=null;temporaryTurns=[];
  $('private-log').replaceChildren();$('private-question').value='';$('private-send').disabled=false;
  if(id)jsonPost('/api/discard',{id}).catch(()=>{});
};
$('private-form').onsubmit=async event=>{
  event.preventDefault();
  const question=$('private-question').value.trim();
  if(!question||privateJob)return;
  const id=privateJob=uid(),reply=el('p','Working locally…');
  $('private-send').disabled=true;$('private-question').value='';
  $('private-log').append(el('strong',question),reply);
  try{
    await jsonPost('/api/tasks',{question,task:'general',model:'atlas-auto',request_id:id,history:temporaryTurns});
    while(privateJob===id){
      const job=await api('/api/jobs/'+id);
      if(privateJob!==id)return;
      if(job.status==='done'){
        reply.textContent=job.result.answer;
        temporaryTurns.push([question,reply.textContent]);
        while(temporaryTurns.length>6||temporaryTurns.flat().join('').length>5000)temporaryTurns.shift();
        break;
      }
      if(job.error||job.status==='cancelled')throw Error(job.error||'Cancelled');
      if(job.preview)reply.textContent=job.preview;
      await delay(300);
    }
  }catch(e){reply.textContent=e.message;}
  finally{
    if(privateJob===id){privateJob=null;$('private-send').disabled=false;}
    jsonPost('/api/discard',{id}).catch(()=>{});
  }
};
