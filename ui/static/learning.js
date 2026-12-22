'use strict';
let learnTimer,lastLearning,importRows=[];
$('mode').addEventListener('change',sync);
$('open-learning').onclick=()=>{stopVoice();toolPage('learning');};
function teach(entry){
  $('open-learning').click();
  $('rated').open=false;
  $('learn-question').value=entry.question;
  $('learn-answer').value=entry.result.answer;
  $('learn-split').value='train';
  $('learn-answer').focus();
}
async function loadLearning(){
  await learningAction();
  const list=$('review-list');
  list.replaceChildren();
  const chats=await historyStore('getAll');
  for(const chat of chats)for(const entry of chat.entries){
    if(entry.feedback&&entry.result.answer)list.append(action((entry.feedback>0?'👍 ':'👎 ')+entry.question.slice(0,85),()=>teach(entry)));
  }
  if(!list.children.length)list.textContent='Rate an answer or use Teach below a reply to review it.';
}
async function learningAction(op,data={}){
  clearTimeout(learnTimer);
  try{
    const state=await api('/api/learning',op?{method:'POST',headers:{'Content-Type':'application/json','X-Atlas-Review':'1'},body:JSON.stringify({op,...data})}:{});
    lastLearning=state;
    if(op==='import')clearImport();
    if(op==='approve'){$('learn-question').value='';$('learn-answer').value='';}
    const train=state.examples.filter(x=>x.split==='train').length,test=state.examples.length-train;
    $('learn-stats').textContent='Training '+train+' / '+state.min_train+' minimum · Checks '+test+' / '+state.min_test+' minimum';
    const profiles=$('learn-profile'),previous=profiles.value;
    profiles.replaceChildren();
    for(const profile of state.profiles||[])profiles.add(new Option(profile.label+(profile.ready?' · installed':' · download required'),profile.id));
    if([...profiles.options].some(o=>o.value===previous))profiles.value=previous;
    syncTrainingControls();
    $('learn-progress-panel').hidden=!state.running&&!state.progress_detail?.stage;
    const p=state.progress_detail||{},bar=$('learn-progress');
    if(p.total){bar.max=p.total;bar.value=p.step||0;}else{bar.removeAttribute('value');}
    $('learn-progress-detail').textContent=[p.stage,p.total?((p.step||0)+' / '+p.total):'',p.loss!=null?'Loss '+p.loss:'',state.elapsed_seconds!=null?state.elapsed_seconds+'s elapsed':''].filter(Boolean).join(' · ');
    $('learn-stop').hidden=!state.running;
    $('learn-approve').disabled=state.running;
    $('learn-enable').hidden=state.running||!state.candidate||state.active===state.candidate;
    $('learn-disable').hidden=state.running||!state.active;
    $('learn-status').textContent=(state.active?'Personal model enabled. ':'')+(state.progress||'Select a local model profile to train.');
    const list=$('learn-list');list.replaceChildren();
    for(const row of state.examples){
      const box=el('details');
      box.append(el('summary',(row.split==='test'?'Check · ':'Train · ')+row.question),el('p',row.answer));
      if(!state.running)box.append(action('Remove',()=>{
        if(confirm('Remove this pair and discard trained candidates to prevent reuse of this example?'))return learningAction('remove',{id:row.id});
      }));
      list.append(box);
    }
    const report=$('learn-report');report.replaceChildren();
    if(state.report){
      const rows=state.report.scores;
      report.append(el('h3','Base '+rows.filter(x=>x.base).length+'/'+rows.length+' · Candidate '+rows.filter(x=>x.candidate).length+'/'+rows.length));
      if(state.report.profile)report.append(el('p','Profile: '+state.report.profile+' · Steps: '+state.report.iterations+' · Validation loss: '+(state.report.validation_loss??'—')));
      for(const [label,score] of [['Base',rows.filter(x=>x.base).length],['Candidate',rows.filter(x=>x.candidate).length]]){
        const meter=el('meter');meter.min=0;meter.max=Math.max(1,rows.length);meter.value=score;meter.setAttribute('aria-label',label+' exact matches');
        report.append(el('span',label+' '),meter);
      }
      for(const r of rows)report.append(el('p',(r.base?'✓':'×')+' → '+(r.candidate?'✓':'×')+'  '+state.examples.find(x=>x.id===r.id)?.question));
    }
    const versions=$('learn-versions');versions.replaceChildren();
    for(const version of [...(state.versions||[])].reverse()){
      const record=el('div',undefined,'learning-version'),passed=version.report?.scores?.filter(x=>x.candidate).length||0,total=version.report?.scores?.length||0;
      record.append(el('strong',version.profile+' · '+passed+'/'+total+' exact checks'),el('p',(version.created?new Date(version.created*1000).toLocaleString():'Previous version')+' · '+version.id.slice(0,16)+(state.active===version.id?' · Active':'')));
      if(!state.running&&state.active!==version.id)record.append(action('Activate version',()=>learningAction('rollback',{id:version.id})));
      if(!state.running&&state.active!==version.id&&state.candidate!==version.id)record.append(action('Delete retired version',()=>{if(confirm('Delete this retired adapter?'))return learningAction('delete_version',{id:version.id});}));
      versions.append(record);
    }
    if(!versions.children.length)versions.textContent='Passing adapters will be listed here.';
    if(['enable','disable','remove','rollback'].includes(op))await refresh();
    if(['enable','rollback'].includes(op)){
      $('task').value='general';$('mode').value='single';$('model').value='atlas-personal';sync();
    }
    if(state.running)learnTimer=setTimeout(()=>learningAction(),1800);
  }catch(e){$('learn-status').textContent=e.message;}
}
$('learn-approve').onclick=()=>learningAction('approve',{question:$('learn-question').value,answer:$('learn-answer').value,split:$('learn-split').value});
$('learn-train').onclick=()=>{
  if(queueItems().length){$('learn-status').textContent='Finish queued messages before training.';return;}
  if(confirm('Train locally on the reviewed examples? Keep ATLAS open until evaluation finishes.'))learningAction('train',{profile:$('learn-profile').value,rank:Number($('learn-rank').value),layers:Number($('learn-layers').value),steps:Number($('learn-steps').value),learning_rate:Number($('learn-rate').value)});
};
$('learn-stop').onclick=()=>learningAction('stop');
$('learn-enable').onclick=()=>learningAction('enable');
$('learn-disable').onclick=()=>learningAction('disable');

function syncTrainingControls(){
  if(!lastLearning)return;
  const state=lastLearning,profile=(state.profiles||[]).find(p=>p.id===$('learn-profile').value);
  const train=state.examples.filter(x=>x.split==='train').length,test=state.examples.length-train;
  $('learn-profile-status').textContent=profile?(profile.ready?'Local MLX base ready.':'Additional base download: '+profile.download):'Choose a profile.';
  $('learn-install').hidden=!profile||profile.ready||profile.id==='qwen4b-cv'||state.running;
  $('learn-train').disabled=!profile?.ready||state.running||train<state.min_train||test<state.min_test;
  $('learn-import-file').disabled=state.running;
  $('learn-import-approve').disabled=state.running||!$('learn-import-consent').checked||!importRows.length;
  for(const id of ['learn-profile','learn-rank','learn-layers','learn-steps','learn-rate'])$(id).disabled=state.running;
}
$('learn-profile').onchange=syncTrainingControls;
$('learn-install').onclick=()=>{
  const profile=lastLearning?.profiles.find(p=>p.id===$('learn-profile').value);
  if(profile&&confirm('Download the pinned '+profile.label+' MLX base ('+profile.download+')? This uses internet and additional disk space.'))learningAction('install',{profile:profile.id});
};
$('learn-export').onclick=()=>{if(lastLearning)downloadText('ATLAS-reviewed-dataset.json',JSON.stringify(lastLearning.examples,null,2));};
function clearImport(){
  importRows=[];$('learn-import-preview').hidden=true;$('learn-import-list').replaceChildren();
  $('learn-import-consent').checked=false;$('learn-import-file').value='';syncTrainingControls();
}
$('learn-import-cancel').onclick=clearImport;
$('learn-import-consent').onchange=syncTrainingControls;
$('learn-import-file').onchange=async()=>{
  const file=$('learn-import-file').files[0];if(!file)return;
  try{
    if(file.size>2000000)throw Error('Dataset file exceeds 2 MB.');
    const text=await file.text();
    let parsed;
    try{parsed=JSON.parse(text);}catch{parsed=text.split(/\r?\n/).filter(x=>x.trim()).map(x=>JSON.parse(x));}
    importRows=Array.isArray(parsed)?parsed:parsed.examples;
    if(!Array.isArray(importRows)||!importRows.length||importRows.length>500||importRows.some(row=>!row||typeof row.question!=='string'||typeof row.answer!=='string'||!['train','test'].includes(row.split)))throw Error('Expected up to 500 question, answer and split pairs.');
    const list=$('learn-import-list');list.replaceChildren();
    for(const row of importRows){
      const box=el('details');box.append(el('summary',row.split+' · '+row.question),el('p',row.answer));list.append(box);
    }
    $('learn-import-preview').hidden=false;$('learn-import-consent').checked=false;syncTrainingControls();
  }catch(error){clearImport();$('learn-status').textContent=error.message;}
};
$('learn-import-approve').onclick=async()=>{
  if(!$('learn-import-consent').checked)return;
  await learningAction('import',{examples:importRows,reviewed:true});
};
