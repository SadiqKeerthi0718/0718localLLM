'use strict';

const sections=['memory','studio','monitor','learning'];
function memoryIndicator(){
  $('open-tools').textContent=(localStorage.getItem('atlas.memory.on')==='true'?'Memory on':'Memory')+' · Code · Diagnostics';
}
memoryIndicator();
let monitorTimer,lastReport,monitorBusy=false;
function toolPage(id){
  clearInterval(monitorTimer);
  for(const key of sections)$(key).hidden=key!==id;
  for(const b of document.querySelectorAll('[data-tool]'))b.setAttribute('aria-pressed',String(b.dataset.tool===id));
  if(!$('tools').open)$('tools').showModal();
  if(id==='learning')loadLearning();
  if(id==='monitor'){updateMonitor();monitorTimer=setInterval(updateMonitor,3000);}
  if(id==='memory')$('recap').textContent=olderContext(activeChat,$('question').value)||'Recent chat fits the current history window.';
}
$('tools').onclose=()=>clearInterval(monitorTimer);
$('close-tools').onclick=()=>$('tools').close();
for(const b of document.querySelectorAll('[data-tool]'))b.onclick=()=>toolPage(b.dataset.tool);
$('open-tools').onclick=()=>openMemory();

function olderContext(chat,question){
  const entries=(chat?.entries||[]).filter(e=>e.result.task_type==='general'&&!e.request?.projectRequired);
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
  $('notes').value=localStorage.getItem('atlas.notes')||'';
  $('recall').checked=localStorage.getItem('atlas.recap')!=='false';
  $('note-status').textContent='';
  if(add){
    const combined=[$('notes').value,add].filter(Boolean).join('\n');
    if(combined.length<=1600)$('notes').value=combined;
    $('note-status').textContent=combined.length>1600?'Make space before adding this note.':'Review this note, then enable memory and save.';
  }
  toolPage('memory');
}
$('save-notes').onclick=()=>{
  localStorage.setItem('atlas.notes',$('notes').value);
  localStorage.setItem('atlas.memory.on',String($('remember-me').checked));
  memoryIndicator();
  $('note-status').textContent=$('remember-me').checked?'Saved · memory on':'Saved · memory off';
};
$('recall').onchange=()=>localStorage.setItem('atlas.recap',String($('recall').checked));
$('forget').onclick=()=>{
  if(!confirm('Delete all saved memory notes? Previous chats stay in history.'))return;
  localStorage.removeItem('atlas.notes');localStorage.removeItem('atlas.memory.on');
  memoryIndicator();openMemory();$('note-status').textContent='Memory erased.';
};

let handsSession=null,listenTimer;
function endHands(){
  clearTimeout(listenTimer);handsSession=null;
  $('hands').textContent='Start hands-free';$('hands').setAttribute('aria-pressed','false');
}
function resumeHands(){
  clearTimeout(listenTimer);
  if(!handsSession||capture||document.hidden)return;
  listenTimer=setTimeout(()=>{
    if(!handsSession||capture||document.hidden)return;
    if(!general()||$('question').value.trim()){stopVoice();return;}
    if(state.busy||queueItems().length||window.speechSynthesis?.speaking){resumeHands();return;}
    $('mic').click();
  },500);
}
$('hands').onclick=()=>{
  if(handsSession){stopVoice();return;}
  if(!general()||!state.online||state.busy||queueItems().length||$('question').value.trim()){
    voiceStatus('Start in General chat with an empty draft and queue.');return;
  }
  stopVoice();handsSession=uid();
  $('hands').textContent='End hands-free';$('hands').setAttribute('aria-pressed','true');
  $('mic').click();
};
function handleSpeech(session,text){
  if(session!==handsSession||document.hidden)return;
  const match=text.trim().match(/^hey[,\s]+atlas\b[,.:!?\s-]*(.+)$/i);
  if(!match||!/[a-z0-9]/i.test(match[1])){voiceStatus('Wake phrase not detected.');resumeHands();return;}
  if(/^stop listening[.!?]*$/i.test(match[1])){stopVoice();return;}
  if(!general()||$('question').value.trim()||!state.online||match[1].length>2000){
    stopVoice();voiceStatus('Hands-free paused. Check the model and your draft.');return;
  }
  voiceStatus('Sent · '+match[1]);
  enqueue({task:'general',model:$('model').value,question:match[1],document_ids:[],mode:'single',economy:$('economy').checked});
}
$('task').addEventListener('change',()=>{if(handsSession)stopVoice();});
document.querySelector('.voice-settings').addEventListener('toggle',e=>{if(!e.target.open&&handsSession)stopVoice();});

function downloadText(name,value){
  const a=el('a');a.download=name;a.href=URL.createObjectURL(new Blob([value],{type:'text/plain'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
const files=[];
let selectedFile;
function addFile(name,text,checked=true){
  const lang=({py:'python',js:'javascript',mjs:'javascript',html:'html',htm:'html'})[name.split('.').pop()]||'text';
  const file={name,lang,text,original:text,checked};
  files.push(file);return file;
}
function resetOutput(){
  $('actual').textContent='';$('preview').hidden=true;$('preview').removeAttribute('srcdoc');
}
function selectFile(file){
  selectedFile=file;$('filename').value=file.name;$('language').value=file.lang;
  $('code-input').value=file.text;$('expected').value=file.expected||'';resetOutput();drawFiles();
}
function drawFiles(){
  const tree=$('project-tree');tree.replaceChildren();
  const term=$('file-search').value.toLowerCase();
  for(const file of files){
    if(term&&!(file.name+' '+file.text).toLowerCase().includes(term))continue;
    const row=el('div'),check=el('input');check.type='checkbox';check.checked=file.checked;
    check.setAttribute('aria-label','Include '+file.name);check.onchange=()=>file.checked=check.checked;
    const b=action(file.name+(file.original!==file.text?' •':''),()=>selectFile(file));
    b.setAttribute('aria-pressed',String(selectedFile===file));row.append(check,b);tree.append(row);
  }
}
function openSnippet(name,text){
  stopVoice();toolPage('studio');files.forEach(f=>f.checked=false);
  $('file-search').value='';selectFile(addFile(name,text));
}
$('new-code').onclick=()=>openSnippet('untitled.py','');
$('empty-project').onclick=()=>{if(confirm('Clear the files in this tab, including unsaved edits?')){files.length=0;$('new-code').click();}};
$('code-input').oninput=()=>{selectedFile.text=$('code-input').value;resetOutput();drawFiles();};
$('language').onchange=()=>{selectedFile.lang=$('language').value;resetOutput();};
$('filename').oninput=()=>{selectedFile.name=$('filename').value;drawFiles();};
$('expected').oninput=()=>selectedFile.expected=$('expected').value;
$('file-search').oninput=drawFiles;
$('download-file').onclick=()=>downloadText(selectedFile.name.split('/').pop()||'snippet.txt',selectedFile.text);
for(const id of ['pick-files','pick-dir'])$(id).onchange=async e=>{
  const selected=Array.from(e.target.files);e.target.value='';
  let first,count=0;
  for(const file of selected){
    const path=file.webkitRelativePath||file.name;
    if(files.length>=101||file.size>64000||/(^|\/)(\.|node_modules\/|venv\/|dist\/|build\/)/.test(path)||
       !/\.(py|js|jsx|tsx?|mjs|html?|css|json|md|rs|go|java|c|cpp|h|rb|swift|sql|txt)$/i.test(path))continue;
    try{
      const text=await file.text();if(text.includes('\0'))continue;
      if(!first)files.forEach(f=>f.checked=false);
      const f=addFile(path,text,!first);first=first||f;count++;
    }catch{continue;}
  }
  if(first){$('file-search').value='';selectFile(first);}
  $('actual').textContent='Loaded '+count+' of '+selected.length+' files. Up to 100 source files, 64 KB each. Hidden and dependency folders skipped.';
};
selectFile(addFile('untitled.py',''));
for(const op of ['run','diff','check','patch'])$(op+'-code').onclick=async()=>{
  const file=selectedFile,source=file.text;
  resetOutput();$('actual').textContent='Working…';
  try{
    const name=op==='patch'?prompt('Repository-relative path for this edited file',file.name):file.name;
    if(name===null){resetOutput();return;}
    const data=await jsonPost('/api/studio',{operation:op,language:file.lang,source,original:file.original,name});
    if(selectedFile!==file||source!==file.text)return;
    if(op==='patch'&&data.output)downloadText('atlas.patch',data.output);
    if(['patch','diff'].includes(op)&&!data.output){$('actual').textContent='No changes.';return;}
    const expected=$('expected').value;
    const compare=op==='run'&&data.ok&&expected&&!data.truncated?(expected.trimEnd()===data.output.trimEnd()?'Matches expected output':'Differs from expected output'):'';
    $('actual').textContent=[data.ok?(op==='run'?'Actual output':''):'Error',data.output,compare,data.truncated?'Output truncated':''].filter(Boolean).join('\n');
  }catch(e){$('actual').textContent=e.message;}
};
$('preview-code').onclick=()=>{
  resetOutput();
  if(selectedFile.lang!=='html'){$('actual').textContent='Choose HTML to preview.';return;}
  const frame=$('preview');
  const doc=new DOMParser().parseFromString(selectedFile.text,'text/html');
  doc.querySelectorAll('meta,base,link,script,object,embed,iframe,form,svg,style').forEach(n=>n.remove());
  for(const node of doc.querySelectorAll('*'))for(const a of Array.from(node.attributes))node.removeAttribute(a.name);
  frame.srcdoc='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'">'+doc.body.innerHTML;frame.hidden=false;
};
for(const [id,instruction] of [['explain','Explain this code and its dependencies.'],['debug','Identify mistakes and propose a corrected version.'],['test','Write runnable unit tests and cover edge cases.']]){
  $(id+'-code').onclick=()=>{
    const chosen=files.filter(f=>f.checked);
    const project=chosen.map(f=>JSON.stringify({file:f.name,content:f.text})).join('\n');
    if(!chosen.length||project.length>8500||!state.online||state.busy){
      $('actual').textContent='Check files totalling up to 8,500 JSON characters and connect Ollama.';return;
    }
    if($('question').value.trim()){$('actual').textContent='Save or clear the current chat draft first.';return;}
    $('tools').close();$('clear').click();
    enqueue({task:'general',mode:'single',question:instruction+' Files: '+chosen.map(f=>f.name).join(', ').slice(0,600),
      document_ids:[],model:$('model').value,project});
  };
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
