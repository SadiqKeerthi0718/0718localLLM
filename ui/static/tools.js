'use strict';

const sections=['memory','studio','monitor','learning','computer','privacy','evaluation'];
function memoryIndicator(){
  $('open-tools').textContent=(atlasStorage.getItem('atlas.memory.on')==='true'?'Memory on':'Memory')+' · Diagnostics';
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
  if(id==='computer')loadComputer();
  if(id==='privacy')loadPrivacy();
  if(id==='evaluation')loadEvaluation();
  if(id==='monitor'){updateMonitor();monitorTimer=setInterval(updateMonitor,3000);}
  if(id==='memory'){
    const scope=$('scope').value;
    $('recap').textContent=olderContext(activeChat,$('question').value,scope)||'No relevant older exchanges in this scope.';
    $('memory-summary').textContent=scopeSummary(activeChat,scope);
  }
}
$('tools').onclose=()=>clearInterval(monitorTimer);
$('close-tools').onclick=()=>$('tools').close();
for(const b of document.querySelectorAll('[data-tool]'))b.onclick=()=>toolPage(b.dataset.tool);
$('open-tools').onclick=()=>openMemory();

function olderContext(chat,question,scope=scopeForChat(chat?.folder||state.folder||'')){
  const entries=scopedEntries(chat,scope);
  const old=entries.slice(0,Math.max(0,entries.length-recent({entries},scope).length)).slice(-100);
  const keywords=memoryWords(question);
  return old.map((entry,index)=>({line:excerpt(entry),score:relevance(keywords,excerpt(entry)),index}))
    .filter(x=>x.score>0).sort((a,b)=>b.score-a.score||b.index-a.index).slice(0,3)
    .sort((a,b)=>a.index-b.index).map(e=>e.line).join('\n').slice(0,1800);
}
function openMemory(add='',preferred=null){
  stopVoice();
  $('remember-me').checked=atlasStorage.getItem('atlas.memory.on')==='true';
  $('project-memory').checked=atlasStorage.getItem('atlas.memory.project')==='true';
  $('cross-memory').checked=atlasStorage.getItem('atlas.memory.cross')==='true';
  loadScopes(preferred??scopeForChat(activeChat?.folder||state.folder||''));
  $('memory-results').replaceChildren();$('memory-search-status').textContent='';
  $('recall').checked=atlasStorage.getItem('atlas.recap')!=='false';
  $('note-status').textContent='';
  if(add){
    const combined=[$('notes').value,add].filter(Boolean).join('\n');
    if(combined.length<=12000)$('notes').value=combined;
    $('note-status').textContent=combined.length>12000?'Make space before adding this note.':'Review this note, then enable memory and save.';
  }
  listNotes();toolPage('memory');
}
$('save-notes').onclick=async()=>{
  $('notes').value=persistNotes($('scope').value,$('notes').value,Number($('note-expiry').value));
  listNotes();
  atlasStorage.setItem('atlas.memory.on',String($('remember-me').checked));
  atlasStorage.setItem('atlas.memory.cross',String($('cross-memory').checked));
  atlasStorage.setItem('atlas.memory.project',String($('project-memory').checked));
  await vaultFlush();memoryIndicator();
  $('note-status').textContent=$('remember-me').checked?'Saved · memory on':'Saved · memory off';
};
$('recall').onchange=()=>atlasStorage.setItem('atlas.recap',String($('recall').checked));
$('forget').onclick=()=>{
  if(!confirm('Delete notes in the selected scope? Previous chats stay in history.'))return;
  const id=$('scope').value;
  atlasStorage.removeItem(noteKey(id));atlasStorage.removeItem(expiryKey(id));
  if(id&&!id.startsWith('project:')){
    atlasStorage.setItem('atlas.scopes',JSON.stringify(scopes().filter(x=>x.id!==id)));
    atlasStorage.removeItem('atlas.scope');
  }else if(!id)atlasStorage.removeItem('atlas.memory.on');
  memoryIndicator();openMemory('',id.startsWith('project:')?id:'');$('note-status').textContent='Memory erased.';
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
      'Browser queue':queueItems().length,'Server running':d.jobs.running||0,'Server waiting':d.jobs.queued||0,
      'Recent failures':d.jobs.error||0,'Recent cancellations':d.jobs.cancelled||0,...d.checks})){
      const tile=el('div');tile.append(el('small',key),el('strong',typeof value==='boolean'?(value?'Installed':'Missing'):String(value)));stats.append(tile);
    }
    const metrics=$('metrics');
    metrics.replaceChildren(el('p','Runtime model statistics · current server session'));
    for(const m of d.loaded_models||[])metrics.append(el('p',modelLabel(m.name)+' loaded · '+m.memory_mib+' MiB · accelerator '+m.accelerator_mib+' MiB'));
    for(const [name,stats] of Object.entries(d.model_observations||{})){
      metrics.append(el('p',modelLabel(name)+' · '+stats.attempts+' attempts · '+stats.failures+' incomplete or failed · '+stats.helpful+'/'+stats.feedback+' helpful votes · '+(stats.median_tokens_per_second??'—')+' tok/s median'));
    }
    metrics.append(el('p','Queue wait · first visible text · total time · rate · prompt tokens / context'));
    const peak=Math.max(1,...d.samples.map(s=>s.tokens_per_second||0));
    for(const s of [...d.samples].reverse()){
      if(s.tokens_per_second){
        const speed=el('meter');speed.max=peak;speed.value=s.tokens_per_second;
        speed.setAttribute('aria-label',modelLabel(s.model_name)+' generation speed');
        $('metrics').append(speed);
      }
      const perf=s.performance;
      $('metrics').append(el('p',modelLabel(s.model_name)+' · '+(perf.queue_seconds??0)+'s · '+(perf.first_text==null?'—':perf.first_text+'s')+' · '+perf.seconds+'s · '+
        (s.tokens_per_second?s.tokens_per_second+' tok/s':'—')+' · '+(s.context_window?(s.prompt_tokens??'—')+' / '+s.context_window:'—')+(s.load_seconds!=null?' · load '+s.load_seconds+'s · prompt '+s.prefill_seconds+'s':'')));
    }
  }catch(e){$('monitor-state').textContent=e.message;}
  finally{monitorBusy=false;}
}
$('report').onclick=()=>{if(lastReport)downloadText('ATLAS-diagnostics.json',JSON.stringify(lastReport,null,2));};

function noteKey(id){return id?'atlas.notes.'+id:'atlas.notes';}
function scopes(){return JSON.parse(atlasStorage.getItem('atlas.scopes')||'[]');}
function loadScopes(preferred=atlasStorage.getItem('atlas.scope')||''){
  const select=$('scope');
  select.replaceChildren(new Option('Personal',''));
  for(const x of scopes())select.add(new Option(x.name,x.id));
  const projects=new Set([...Object.keys(projectData()),activeChat?.folder,state.folder].filter(Boolean));
  if(preferred.startsWith('project:'))projects.add(preferred.slice(8));
  for(const name of projects)select.add(new Option('Project · '+name,projectScope(name)));
  select.value=[...select.options].some(o=>o.value===preferred)?preferred:'';
  $('notes').value=loadExpirations(select.value);
  listNotes();
}
function listNotes(){
  const lines=$('notes').value.split('\n');
  const box=$('note-list');box.replaceChildren();
  lines.forEach((line,i)=>{
    if(!line.trim())return;
    const row=el('div');
    row.append(el('span',line),expirationSelect(line),action('Remove',()=>{
      lines.splice(i,1);$('notes').value=lines.join('\n');if(!lines.includes(line))editingExpiry.delete(line);listNotes();
      $('note-status').textContent='Save notes to apply removal.';
    }));
    box.append(row);
  });
}
$('notes').oninput=listNotes;
$('scope').onchange=()=>{
  atlasStorage.setItem('atlas.scope',$('scope').value);
  openMemory('',$('scope').value);
};
$('add-scope').onclick=()=>{
  const name=$('scope-name').value.trim();
  if(!name)return;
  const id=uid();
  atlasStorage.setItem('atlas.scopes',JSON.stringify([...scopes(),{name,id}]));
  atlasStorage.setItem('atlas.scope',id);
  $('scope-name').value='';openMemory('',id);
};
$('memory-search').onclick=searchMemories;
$('export-notes').onclick=()=>downloadText('ATLAS-notes.txt',$('notes').value);
function recallNotes(id,question){
  const text=activeNoteText(id);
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
