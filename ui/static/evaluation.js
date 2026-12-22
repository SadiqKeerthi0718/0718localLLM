'use strict';
let evaluationJob=null;
function renderEvaluation(data){
 const box=$('evaluation-results');box.replaceChildren();
 if(!data.reports.length)box.append(el('p','No evaluation reports yet.'));
 for(const report of data.reports){
  const panel=el('details');panel.open=report===data.reports[0];
  panel.append(el('summary',new Date(report.created).toLocaleString()+' · '+report.suite+(report.complete?'':' · incomplete')),el('p',report.notice));
  for(const model of report.models){
   panel.append(el('h3',modelLabel(model.model)+' · '+model.passed+'/'+model.total+' exact · '+(model.content_passed??model.passed)+'/'+model.total+' content'),el('p','Median '+(model.median_tokens_per_second??'—')+' tok/s · Mean '+(model.mean_seconds??'—')+'s per case · Min available RAM '+(model.min_available_gib??'—')+' GiB'));
   for(const [category,score]of Object.entries(model.categories)){
    const row=el('div',undefined,'evaluation-category'),meter=el('meter');meter.max=score.total;meter.value=score.passed;meter.setAttribute('aria-label',category+' exact matches');
    row.append(el('span',category+' · '+score.passed+'/'+score.total+' exact · '+(score.content_passed??score.passed)+' content'),meter);panel.append(row);
   }
   const detail=el('details');detail.append(el('summary','Review individual responses'));
   for(const item of model.results){
    detail.append(el('p',(item.passed?'✓ ':item.content_passed?'≈ ':'× ')+item.question),el('p','Expected: '+item.expected),el('p','Reply: '+(item.error||item.answer)),el('small',item.seconds+'s · '+(item.tokens_per_second??'—')+' tok/s · '+item.available_gib+' GiB available'));
   }
   panel.append(detail);
  }
  panel.append(action('Export report',()=>downloadText('ATLAS-evaluation-'+report.id+'.json',JSON.stringify(report,null,2))));
  box.append(panel);
 }
}
async function loadEvaluation(){
 try{
  const [health,data]=await Promise.all([api('/api/health'),api('/api/evaluation')]);
  const box=$('evaluation-models');const selected=new Set([...box.querySelectorAll('input:checked')].map(x=>x.value));box.replaceChildren();
  const names=[...health.models,...(health.personal?['atlas-personal']:[])];
  for(const name of names){
   const label=el('label'),check=el('input');check.type='checkbox';check.value=name;check.checked=selected.has(name)||(!selected.size&&name===health.default_model);
   label.append(check,' '+modelLabel(name));box.append(label);
  }
  renderEvaluation(data);
  if(data.progress){$('evaluation-progress').hidden=false;$('evaluation-progress').max=data.progress.total;$('evaluation-progress').value=data.progress.completed;}
 }catch(error){$('evaluation-status').textContent=error.message;}
}
$('evaluation-run').onclick=async()=>{
 if(evaluationJob)return;
 const models=[...$('evaluation-models').querySelectorAll('input:checked')].map(x=>x.value);
 if(!models.length||models.length>3){$('evaluation-status').textContent='Select one to three models.';return;}
 $('evaluation-run').disabled=true;$('evaluation-stop').hidden=false;$('evaluation-status').textContent='Queued…';
 try{
  const task=await jsonPost('/api/evaluation',{models,full:$('evaluation-suite').value==='full'});evaluationJob=task.job_id;
  for(;;){
   const [job,status]=await Promise.all([api('/api/jobs/'+evaluationJob),api('/api/evaluation')]);
   if(status.progress){const p=$('evaluation-progress');p.hidden=false;p.max=status.progress.total;p.value=status.progress.completed;
     $('evaluation-status').textContent=modelLabel(status.progress.model)+' · '+status.progress.completed+'/'+status.progress.total;}
   if(job.status==='done'||job.status==='cancelled'||job.status==='error'){
    $('evaluation-status').textContent=job.status==='done'?'Evaluation complete.':job.error||'Evaluation stopped.';
    renderEvaluation(status);break;
   }
   await delay(800);
  }
 }catch(error){$('evaluation-status').textContent=error.message;}
 finally{evaluationJob=null;$('evaluation-run').disabled=false;$('evaluation-stop').hidden=true;$('evaluation-progress').hidden=true;}
};
$('evaluation-stop').onclick=()=>{if(evaluationJob)jsonPost('/api/cancel',{id:evaluationJob}).catch(error=>$('evaluation-status').textContent=error.message);};
