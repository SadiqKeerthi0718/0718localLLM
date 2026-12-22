'use strict';
// The browser remains the owner of saved memory and chat history.
const expiryKey = scope => 'atlas.note.expiry.' + scope;
const projectScope = name => 'project:' + name;
let editingExpiry = new Map();

function scopeForChat(folder) {
  const selected=atlasStorage.getItem('atlas.scope')||'';
  if(atlasStorage.getItem('atlas.memory.project')==='true'){
    if(folder)return projectScope(folder);
    if(selected.startsWith('project:'))return '';
  }
  return selected.startsWith('project:')&&selected!==projectScope(folder)?'':selected;
}
function expiryMap(scope){
  try {
    const data=JSON.parse(atlasStorage.getItem(expiryKey(scope))||'[]');
    return new Map(data);
  } catch {return new Map();}
}
function activeNoteText(scope){
  const key=noteKey(scope),text=atlasStorage.getItem(key)||'',expiry=expiryMap(scope),now=Date.now();
  const lines=text.split('\n').filter(line=>!(expiry.get(line)>0&&expiry.get(line)<=now));
  const active=lines.join('\n');
  if(active!==text){
    atlasStorage.setItem(key,active);
    for(const [line,time] of expiry)if(time>0&&time<=now)expiry.delete(line);
    atlasStorage.setItem(expiryKey(scope),JSON.stringify([...expiry]));
  }
  return active;
}
function loadExpirations(scope){
  const text=activeNoteText(scope);
  editingExpiry=expiryMap(scope);
  for(const line of text.split('\n'))if(line.trim()&&!editingExpiry.has(line))editingExpiry.set(line,0);
  return text;
}
function persistNotes(scope,text,days){
  const expiry=new Map(),now=Date.now(),lines=[];
  for(const line of text.split('\n')){
    const time=editingExpiry.has(line)?editingExpiry.get(line):(days?now+days*86400000:0);
    if(time>0&&time<=now)continue;
    lines.push(line);
    if(line.trim()&&time)expiry.set(line,time);
  }
  atlasStorage.setItem(noteKey(scope),lines.join('\n'));
  atlasStorage.setItem(expiryKey(scope),JSON.stringify([...expiry]));
  editingExpiry=expiry;
  return lines.join('\n');
}
function expirationSelect(line){
  const control=el('select');control.setAttribute('aria-label','Expiration for '+line.slice(0,50));
  const time=editingExpiry.get(line);
  const label=time?'Expires '+new Date(time).toLocaleDateString():editingExpiry.has(line)?'Never expires':'Use new note default';
  control.add(new Option(label,'current'));
  for(const [text,value] of [['Never expires','0'],['7 days','7'],['30 days','30'],['90 days','90']])control.add(new Option(text,value));
  control.onchange=()=>{
    if(control.value==='current')return;
    const days=Number(control.value);
    editingExpiry.set(line,days?Date.now()+days*86400000:0);
    listNotes();$('note-status').textContent='Save notes to apply expiration.';
  };
  return control;
}
function scopedEntries(chat,scope){
  return (chat?.entries||[]).filter(e=>e.result?.task_type==='general'&&!e.request?.projectRequired&&(e.request?.scope||'')===scope);
}
function excerpt(entry){
  return 'Question: '+entry.question.slice(0,220)+' · Previous reply (unverified): '+entry.result.answer.slice(0,300);
}
function scopeSummary(chat,scope){
  const entries=scopedEntries(chat,scope);
  if(!entries.length)return 'No conversation summary in this scope yet.';
  return entries.slice(-6).map(excerpt).join('\n');
}
function memoryWords(text){
  const aliases={coding:'code',programming:'code',colour:'color',favourite:'favorite',job:'work',occupation:'work',prefer:'preference',brief:'concise'};
  return new Set((text.toLowerCase().match(/[\p{L}\p{N}]+/gu)||[]).map(w=>aliases[w]||w)
    .filter(w=>w.length>2&&!['the','and','for','how','what','which','that','with','you','your','was','are','this','can','could','please'].includes(w)));
}
function relevance(query,text){
  const words=memoryWords(text);
  return [...query].filter(w=>words.has(w)).length;
}
async function crossContext(chatId,question,scope){
  const query=memoryWords(question);
  if(!query.size)return '';
  const chats=(await historyStore('getAll')).filter(c=>c.id!==chatId&&!c.archived)
    .sort((a,b)=>(b.updated||0)-(a.updated||0)).slice(0,50);
  const candidates=chats.flatMap(c=>scopedEntries(c,scope).slice(-8).map(e=>excerpt(e)));
  return [...new Set(candidates)].map(text=>({text,score:relevance(query,text)}))
    .filter(x=>x.score>0).sort((a,b)=>b.score-a.score).slice(0,3)
    .map(x=>'Past conversation excerpt: '+x.text).join('\n').slice(0,1200);
}
async function searchMemories(){
  const query=$('memory-query').value.trim(),scope=$('scope').value;
  const button=$('memory-search'),results=$('memory-results'),status=$('memory-search-status');
  if(!query)return;
  button.disabled=true;results.replaceChildren();status.textContent='Searching local conversation excerpts…';
  let id;
  try{
    const chats=(await historyStore('getAll')).sort((a,b)=>(b.updated||0)-(a.updated||0)).slice(0,80);
    const candidates=chats.flatMap(chat=>scopedEntries(chat,scope).slice(-6).reverse().map(entry=>({chat,entry,text:excerpt(entry).slice(0,700)}))).slice(0,80);
    if(!candidates.length){status.textContent='No saved conversations in this scope.';return;}
    const submission=await jsonPost('/api/memory-search',{query,candidates:candidates.map(c=>c.text)});
    id=submission.job_id;
    let report;
    for(let i=0;i<120;i++){
      const job=await api('/api/jobs/'+id);
      if(job.status==='done'){report=job.result;break;}
      if(job.status==='cancelled'||job.status==='error')throw Error(job.error||'Search stopped.');
      await delay(500);
    }
    if(!report)throw Error('Search took too long. Try again.');
    if($('scope').value!==scope || !$('tools').open)return;
    status.textContent=report.matches.length+' matches · '+report.engine;
    for(const match of report.matches){
      const candidate=candidates[match.index];if(!candidate)continue;
      const row=el('div',undefined,'memory-search-result');
      row.append(action(candidate.chat.title,()=>{$('tools').close();openChat(candidate.chat);}),el('p',candidate.text));
      results.append(row);
    }
  }catch(error){status.textContent=error.message;}
  finally{
    button.disabled=false;
    if(id)jsonPost('/api/discard',{id}).catch(()=>{});
  }
}
