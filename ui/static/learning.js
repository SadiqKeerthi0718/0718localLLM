'use strict';
let learnTimer;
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
    if(op==='approve'){$('learn-question').value='';$('learn-answer').value='';}
    const train=state.examples.filter(x=>x.split==='train').length,test=state.examples.length-train;
    $('learn-stats').textContent='Training '+train+' / '+state.min_train+' minimum · Checks '+test+' / '+state.min_test+' minimum';
    $('learn-train').disabled=!state.ready||state.running||train<state.min_train||test<state.min_test;
    $('learn-stop').hidden=!state.running;
    $('learn-approve').disabled=state.running;
    $('learn-enable').hidden=state.running||!state.candidate||state.active===state.candidate;
    $('learn-disable').hidden=state.running||!state.active;
    $('learn-status').textContent=(state.active?'Personal model enabled. ':'')+(state.ready?state.progress||'Local trainer ready.':'Local training setup incomplete.');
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
      for(const r of rows)report.append(el('p',(r.base?'✓':'×')+' → '+(r.candidate?'✓':'×')+'  '+state.examples.find(x=>x.id===r.id)?.question));
    }
    if(['enable','disable','remove'].includes(op))await refresh();
    if(op==='enable'){
      $('task').value='general';$('mode').value='single';$('model').value='atlas-personal';sync();
    }
    if(state.running)learnTimer=setTimeout(()=>learningAction(),1800);
  }catch(e){$('learn-status').textContent=e.message;}
}
$('learn-approve').onclick=()=>learningAction('approve',{question:$('learn-question').value,answer:$('learn-answer').value,split:$('learn-split').value});
$('learn-train').onclick=()=>{
  if(queueItems().length){$('learn-status').textContent='Finish queued messages before training.';return;}
  if(confirm('Train locally on the approved examples? Keep ATLAS open until evaluation finishes.'))learningAction('train');
};
$('learn-stop').onclick=()=>learningAction('stop');
$('learn-enable').onclick=()=>learningAction('enable');
$('learn-disable').onclick=()=>learningAction('disable');
