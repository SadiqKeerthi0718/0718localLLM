'use strict';
const $ = id => document.getElementById(id);
function modelLabel(name) {
  return ({
    'atlas-auto': 'ATLAS Auto',
    'atlas-personal': 'ATLAS Personal',
    'qwen3:4b-instruct-2507-q4_K_M': 'Qwen 4b CV',
    'qwen3:4b': 'Qwen 4B',
    'qwen3:8b': 'Qwen 8B'
  })[name] || name;
}
const state = { docs: [], selected: new Set(), busy: false, online: false, editing: null };
function general() { return $('task').value === 'general'; }
const welcome = $('welcome').cloneNode(true);
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function notice(message = '') { $('notice').textContent = message; $('notice').hidden = !message; }
async function api(path, options = {}) {
  let response;
  try { response = await fetch(path, { ...options, signal: AbortSignal.timeout(30000) }); }
  catch (error) {
    if (error.name === 'TimeoutError' || error.name === 'AbortError') {
      throw new Error('The server took too long to respond. A submitted task may still be running.');
    }
    throw new Error('The local server is unavailable. Check the terminal, then refresh.');
  }
  let data;
  try { data = await response.json(); }
  catch { throw new Error('The server returned an unreadable response. Refresh the connection and retry.'); }
  if (!data || typeof data !== 'object') throw new Error('Invalid server response.');
  if (!response.ok) throw Object.assign(new Error(data.error || 'Request failed. Please retry.'), {status:response.status});
  return data;
}
function jsonPost(path, body) { return api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); }
function sync() {
  $('conversation').setAttribute('aria-busy', String(state.busy));
  $('depth').hidden=!general();
  if(!general())$('depth').value='instant';
  $('agent-role').hidden=!general()||$('depth').value!=='agents';
  $('send').disabled = state.busy || (!['code', 'edit', 'app', 'general', 'dictionary', 'wikipedia', 'math', 'web'].includes($('task').value) && !state.selected.size) || (!['app','dictionary','wikipedia','sources','math','web'].includes($('task').value) && (!state.online || !$('model').value));
  const personal=$('model').querySelector('option[value="atlas-personal"]');
  if(personal){
    personal.disabled=!general()||$('mode').value==='compare';
    if(personal.disabled&&$('model').value==='atlas-personal')$('model').value='atlas-auto';
  }
  const codeTask = ['code', 'edit', 'app', 'general', 'dictionary', 'math', 'web'].includes($('task').value);
  const dictionary = $('task').value === 'dictionary', math=$('task').value==='math', web=$('task').value==='web';
  $('question').placeholder = $('task').value==='sources'?'Find exact passages in selected PDFs':dictionary ? 'Enter an English word or phrase' : math ? 'Solve x^2 = 4' : web ? 'Search the web or enter a public URL' : 'Ask ATLAS';
  $('task-hint').textContent = dictionary ? 'Enter a word or phrase directly. Uses local Wiktionary entries.' : math ? 'Try solve x^2 = 4, differentiate x^3 or integrate sin(x). Use explicit multiplication, e.g. 2*x.' : web ? 'The entered query is sent to a public search provider. Chat history and memory stay local.' : general() ? 'Try “What does break the ice mean?” for a local dictionary lookup.' : $('task').value === 'app' ? 'Enter Open Safari, Open Chrome with a URL, or Open followed by a listed app. Launch requires clicking the prepared button.' : $('task').value === 'edit' ? 'Load a saved file below, then describe your edit in the question box. AI editing supports small files; manual editing supports larger files.' : codeTask ? 'Code drafting uses the selected local model. Documents and two-model workflows are not used; code is not run automatically.' : 'Study tasks use retrieved excerpts. Outputs may not cover the entire document.';
  $('options').textContent = ($('task').value === 'auto' ? 'Study tools' : $('task').selectedOptions[0].text.split(' ·')[0]) + ' ⌄';
  $('vision').disabled = state.busy;
  $('file').disabled = state.busy || Boolean(state.indexing);
  $('clear').disabled = state.busy;
  for (const id of ['model', 'large-model', 'mode', 'retrieval', 'verify', 'refresh', 'task', 'saved-output', 'save-output', 'new-output', 'run-calculation', 'output-revision', 'output-title', 'output-text', 'connection-url', 'wa-phone', 'wa-message', 'wa-prepare', 'connections-refresh']) $(id).disabled = state.busy;
  for (const button of document.querySelectorAll('.connection-action')) button.disabled = state.busy || button.dataset.available !== 'true';
  $('selection-hint').textContent = dictionary ? 'English dictionary · offline' : math ? 'Symbolic math · offline' : web ? 'Public web research · internet required' : general() ? 'General chat · Add a PDF' : codeTask ? 'File/code task · no document retrieval' : state.selected.size ? `${state.selected.size} source${state.selected.size === 1 ? '' : 's'} selected` : 'Upload and select a PDF to begin';
  $('doc-count').textContent = String(state.docs.length);
  if(window.resetMissingPDF)resetMissingPDF();
  if(window.syncVision)syncVision();
}
async function refresh() {
  const health = await api('/api/health');
  if (!Array.isArray(health.models)) throw new Error('Invalid model list.');
  refreshReadiness(health);
  state.online = health.ollama;
  $('health').textContent = health.ollama ? 'Ollama connected · local' : 'Ollama is offline';
  $('health-dot').classList.toggle('ready', health.ollama);
  const previous = $('model').value;
  $('model').replaceChildren();
  for (const name of health.models) { const option = el('option', modelLabel(name)); option.value = name; $('model').append(option); }
  if (!health.models.length) { const option = el('option', 'No local models available'); option.value = ''; $('model').append(option); }
  if (health.models.length) $('model').prepend(new Option('ATLAS Auto','atlas-auto'));
  if(health.personal)$('model').append(new Option('ATLAS Personal','atlas-personal'));
  if ((health.personal&&previous==='atlas-personal')||health.models.includes(previous) || (previous==='atlas-auto' && health.models.length)) $('model').value = previous;
  else if (health.models.length) $('model').value='atlas-auto';
  else if (health.default_model) $('model').value = health.default_model;
  const priorLarge = $('large-model').value;
  $('large-model').replaceChildren();
  const empty = el('option', 'Select an installed 8B model'); empty.value = ''; $('large-model').append(empty);
  for (const name of health.models) { const option = el('option', modelLabel(name)); option.value = name; $('large-model').append(option); }
  if (health.models.includes(priorLarge)) $('large-model').value = priorLarge;
  const data = await api('/api/documents');
  state.docs = data.documents;
  state.selected = new Set([...state.selected].filter(id => state.docs.some(d => d.id === id)));
  await refreshArtifacts();
  await refreshConnections();
  renderDocuments(); sync();
}
function renderDocuments() {
  $('documents').replaceChildren();
  if (!state.docs.length) $('documents').append(el('p', 'No documents yet.', 'muted small'));
  for (const doc of state.docs) {
    const row = el('div', undefined, 'document');
    const box = document.createElement('input'); box.type = 'checkbox'; box.checked = state.selected.has(doc.id);
    box.disabled = state.busy; box.id = `doc-${doc.id}`;
    box.addEventListener('change', () => { if (box.checked && general()&&!['research','agents'].includes($('depth').value)) $('task').value = 'auto'; box.checked ? state.selected.add(doc.id) : state.selected.delete(doc.id); sync(); });
    const label = el('label'); label.htmlFor = box.id;
    label.append(el('span', doc.name, 'document-name'), el('span', `${doc.pages} pages · ${doc.chunks} passages`, 'document-meta'));
    const remove = el('button', '×', 'delete'); remove.type = 'button'; remove.disabled = state.busy; remove.setAttribute('aria-label', `Remove ${doc.name}`);
    remove.addEventListener('click', async () => {
      if (!confirm(`Remove “${doc.name}” from this workspace?`)) return;
      await runTask(async () => { const task = await jsonPost('/api/delete', { document_id: doc.id }); await poll(task.job_id); await refresh(); });
    });
    const view=el('button','Read');view.type='button';view.title='Read '+doc.name;
    view.onclick=()=>openReader(doc.id,1);
    row.append(box, label, view, remove); $('documents').append(row);
  }
}
async function poll(id) {
  const started = Date.now();
  for (;;) {
    const job = await api(`/api/jobs/${id}`);
    if(job.status==='cancelled')throw new Error('Generation stopped. Partial text was not saved.');
    if (job.status === 'done') return job.result;
    if (job.status === 'error') throw new Error(job.error);
    const seconds = Math.round((Date.now() - started) / 1000);
    $('activity').textContent = `${job.status === 'queued' ? 'Queued' : 'Working locally'} · ${seconds}s · model loading and generation may take a few minutes`;
    if (seconds > 600) throw new Error('Task is taking longer than expected. It may still be running; check the terminal before retrying.');
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}
async function runTask(action) {
  if (state.busy) return;
  state.busy = true; notice(); sync(); renderDocuments();
  try { await action(); }
  catch (error) { notice(error.message); }
  finally { state.busy = false; $('activity').textContent = ''; sync(); renderDocuments(); }
}

function renderAnswer(container, result) {
  if(result.vision)renderVision(container,result);
  if(result.alternative){
    const cols=el('div',undefined,'model-columns');
    const {alternative,...first}=result;
    for(const answer of [first,alternative]){
      const panel=el('section',undefined,'model-output');
      panel.append(el('h3',modelLabel(answer.model_name)));
      renderAnswer(panel,answer);cols.append(panel);
    }
    container.append(cols,el('p','Follow-ups use the first answer.','answer-meta'));return;
  }
  if(result.comparison_error)container.append(el('p',result.comparison_error,'notice'));
  if(result.task_type==='web'){
    container.append(el('p','ATLAS · WEB RESEARCH','answer-label'),formattedReply(result.answer));
    const when=result.web_fetched_at?new Date(result.web_fetched_at).toLocaleString():'';
    container.append(el('p',[result.web_provider,when].filter(Boolean).join(' · '),'answer-meta'));
    for(const warning of result.web_warnings||[])container.append(el('p',warning,'notice'));
    for(const source of result.web_sources||[]){
      const card=el('details',undefined,'web-source'),summary=el('summary','['+source.id+'] '+source.title);
      const link=el('a',source.domain+' ↗');link.href=source.url;link.target='_blank';link.rel='noopener noreferrer';
      card.append(summary,link,el('p',[source.source_type,source.read_status,source.published].filter(Boolean).join(' · '),'answer-meta'),el('p',source.excerpt));
      container.append(card);
    }
    return;
  }
  if (result.task_type === 'general') {
    const source=result.answer.match(/\n\nWiktionary contributors via Kaikki · CC BY-SA 4\.0\n(https:\/\/en\.wiktionary\.org\/wiki\/[^\s]+#English)$/);
    const literal=result.vision_mode==='ocr'||(result.vision&&result.model_name==='ATLAS Vision');
    const reply=literal?el('div'):formattedReply(source?result.answer.slice(0,-source[0].length):result.answer);
    if(literal)reply.append(el('pre',result.answer,'vision-transcript'),copyControl(result.answer,'Copy text'));
    if(source&&!literal){
        const credit=el('p',undefined,'answer-meta');
        const entry=el('a','Wiktionary contributors via Kaikki');
        entry.href=source[1];entry.target='_blank';entry.rel='noopener noreferrer';
        const license=el('a','CC BY-SA 4.0');
        license.href='https://creativecommons.org/licenses/by-sa/4.0/';license.target='_blank';license.rel='noopener noreferrer';
        credit.append(entry,' · ',license);reply.querySelector('.answer').append(credit);
    }
    const meta=result.model_name==='English dictionary'?'English dictionary · Offline':modelLabel(result.model_name)+(result.vision?' · Vision':' · General chat');
    container.append(reply,el('p',meta,'answer-meta'));
    if(result.related?.length){
      const synonyms=el('details');synonyms.append(el('summary','Related meanings · Princeton WordNet'));
      for(const group of result.related)synonyms.append(el('p',group));
      container.append(synonyms);
    }
    if (result.extra_senses?.length) {
      const more=el('details',undefined,'dictionary-senses');
      more.append(el('summary','Show '+result.extra_senses.length+' more meanings'));
      more.append(formattedReply(result.extra_senses.join('\n\n')));
      container.append(more);
    }
    if (result.is_truncated) container.append(el('p','Answer reached the length limit.','notice'));
    if ('speechSynthesis' in window) {
      const listen=el('button','Read aloud');
      listen.onclick=()=>{
        if(listen.textContent==='Stop reading'){stopVoice();return;}
        stopVoice();
        listen.textContent='Stop reading';
        playLocal(result.answer,()=>{listen.textContent='Read aloud';});
      };
      container.append(listen);
    }
    return;
  }
  if(result.computer_plan){
    const plan=result.computer_plan;
    container.append(formattedReply(result.answer),el('p','Due: '+new Date(plan.due).toLocaleString(),'answer-meta'));
    const status=el('p','Awaiting approval.','answer-meta'),button=action('Approve local reminder',async()=>{
      button.disabled=true;
      try{
        const response=await computerAction(plan);renderSchedule(response);status.textContent='Scheduled locally.';
      }catch(error){status.textContent=error.message;button.disabled=false;}
    });
    container.append(button,status);return;
  }
  if (result.app_plan) {
    const plan = result.app_plan;
    container.append(formattedReply(result.answer));
    if (plan.url) container.append(el('p', 'URL: ' + plan.url, 'muted small'));
    const button = el('button', 'Open ' + plan.label, 'text-button'); button.type = 'button';
    const status = el('p', 'Not launched yet.', 'muted small');
    button.addEventListener('click', () => runTask(async () => {
      const opened = await jsonPost('/api/connections/launch', { app_id: plan.app_id, url: plan.url });
      status.textContent = opened.notice;
    }));
    container.append(button, status); return;
  }
  if (result.task_type) container.append(el('p', 'Task: ' + result.task_type, 'answer-meta'));
  if (result.code_status) container.append(el('p', result.code_status, 'notice'));
  if (result.artifact && !(result.comparison || result.draft)) {
    const artifact = result.artifact;
    const row = el('div', undefined, 'artifact-actions');
    for (const format of ['pdf', 'text']) {
      const link = el('a', 'Download ' + format.toUpperCase());
      link.href = '/api/artifacts/' + artifact.id + '/' + format + '?revision=' + artifact.revision;
      link.download = 'ATLAS-output.' + (format === 'text' ? 'txt' : 'pdf'); row.append(link);
    }
    const edit = el('button', 'Edit saved file', 'text-button'); edit.type = 'button';
    edit.addEventListener('click', () => loadArtifact(artifact.id, artifact.revision).catch(error => notice(error.message)));
    row.append(edit); container.append(row);
  }
  if (result.retrieval_performance) {
    const perf = result.retrieval_performance;
    const details = el('details');
    details.append(el('summary', 'Retrieval performance'));
    details.append(el('p', (perf.index_cache_hit ? 'Reused cached indexes' : 'Built indexes') +
      ' · ' + perf.indexed_chunks + ' passages · index setup ' + perf.index_setup_seconds +
      's · retrieval total ' + perf.total_retrieval_seconds + 's' +
      (perf.request_seconds == null ? '' : ' · request ' + perf.request_seconds +
       's · Python RSS ' + perf.rss_start_mb + ' → ' + perf.rss_end_mb + ' MiB')));
    if(perf.queries!=null)details.append(el('p',perf.queries+' queries · '+perf.pages+' source pages · '+perf.expanded_neighbors+' page-context passages · '+(perf.advanced_reranked?'fused candidates reranked':'rank fusion')));
    const peak = perf.sampled_peak_mib;
    if (peak) details.append(el('p', 'Sampled peak RSS · Python ' + peak.python +
      ' MiB · local Ollama ' + peak.ollama + ' MiB · combined ' + peak.combined +
      ' MiB · ' + peak.samples + ' samples. Shared memory may count twice.'));
    if (peak?.models != null) details.append(el('p', 'Ollama loaded models · up to ' + peak.models + ' MiB reported separately'));
    container.append(details);
  }
  if (result.model_mode === 'compare' || result.model_mode === 'review' || result.escalation?.performed) {
    if (result.escalation?.performed) container.append(el('p', 'Automatic escalation: ' + result.escalation.reason, 'answer-meta'));
    container.append(el('p', 'Sequential workflow · ' + result.total_elapsed_seconds + 's total', 'answer-meta'));
    if (result.review_notice) container.append(el('p', result.review_notice, 'muted small'));
    const outputs = result.model_mode === 'compare' ? result.comparison : [result.draft, result.reviewed_answer];
    const columns=el("div",undefined,"model-columns");container.append(columns);
    outputs.forEach((output, index) => {
      if (!output) return;
      const panel = el('section', undefined, 'model-output');
      panel.append(el('h3', result.model_mode === 'compare' ? 'Answer ' + (index + 1) : (index ? 'Reviewed answer' : 'Original draft')));
      renderAnswer(panel, output); columns.append(panel);
    });
    if (result.advanced_error) container.append(el('p', 'Advanced stage failed: ' + result.advanced_error, 'notice'));
    return;
  }
  if (result.escalation?.notice) container.append(el('p', result.escalation.notice, 'notice'));
  if (result.model_routing) container.append(el('p', 'Model selection: ' + modelLabel(result.model_routing.selected_model) + ' · ' + result.model_routing.reason, 'answer-meta'));
  container.append(el('div', result.task_type==='code' ? 'ATLAS · CODE DRAFT' : 'ATLAS · GROUNDED RESPONSE', 'answer-label'), formattedReply(result.answer));
  const status = result.task_type==='sources'?'Check the original PDF for extraction errors':result.verification ? 'Claim checks: ' + result.verification.status.replaceAll('_', ' ') : 'Claim verification not performed';
  container.append(el('div', modelLabel(result.model_name) + ' · ' + result.routing.strategy + ' · ' + result.elapsed_seconds + 's · ' + status, 'answer-meta'));
  if (result.is_truncated) container.append(el('p', 'This answer reached the token limit and may be incomplete.', 'notice'));
  if (result.verification_error) container.append(el('p', result.verification_error, 'notice'));
  for (const warning of result.citation_warnings || []) container.append(el('p', warning, 'notice'));
  const grid = el('div', undefined, 'evidence-grid');
  for (const source of result.evidence || []) {
    const details = el('details');
    details.append(el('summary', '[' + source.source_id + '] ' + source.filename + ' · page ' + source.page));
    details.append(el('p', source.text));
    if (/^[a-f0-9]{64}$/.test(source.document_id || '')) {
      const link = el('a', 'Open source PDF ↗');
      link.href = '/api/pdf/' + source.document_id + '#page=' + (Number(source.page) || 1);
      link.textContent='Read beside chat';
      link.onclick=e=>{e.preventDefault();openReader(source.document_id,Number(source.page)||1);};
      details.append(link);
    }
    grid.append(details);
  }
  container.append(grid);
  if (result.citation_audit?.status === 'unavailable') container.append(el('p', result.citation_audit.notice, 'notice'));
  if (result.citation_audit?.claims?.length) {
    const audit = result.citation_audit;
    const section = el('details'); section.append(el('summary', 'Citation audit · ' + audit.claims.length + ' claim(s) need inspection'));
    section.append(el('p', audit.notice));
    for (const item of audit.claims) {
      const row = el('div', undefined, 'claim');
      row.append(el('div', item.status.replaceAll('_', ' '), 'verdict'), el('div', item.claim_text));
      row.append(el('p', 'Original citation(s): ' + (item.original_citations.join(', ') || 'none') +
        ' · Original verdict: ' + item.original_verdict));
      if (item.limited) row.append(el('p', 'Only a bounded subset of alternative passages was checked.'));
      for (const alternative of item.alternatives) {
        const detail = el('details');
        detail.append(el('summary', '[' + alternative.source_id + '] ' + alternative.filename + ' · page ' + alternative.page + ' · model support ' + alternative.confidence));
        detail.append(el('p', alternative.passage));
        if (/^[a-f0-9]{64}$/.test(alternative.document_id || '')) {
          const link = el('a', 'Inspect source PDF ↗');
          link.href = '/api/pdf/' + alternative.document_id + '#page=' + alternative.page;
          link.target = '_blank'; link.rel = 'noopener'; detail.append(link);
        }
        row.append(detail);
      }
      section.append(row);
    }
    container.append(section);
  }
  if (result.verification) {
    const report = result.verification;
    const checks = el('details');
    checks.append(el('summary', 'Inspect ' + report.verifiable_claim_count + ' verifiable claims · ' + report.excluded_claim_count + ' excluded candidates'));
    if (!(report.claims || []).length) checks.append(el('p', 'No verifiable claims were extracted. This is not a supported-answer verdict.'));
    for (const item of report.claims || []) {
      const row = el('div', undefined, 'claim');
      row.append(el('div', item.verification.verdict.replaceAll('_', ' '), 'verdict'), el('div', item.claim.text));
      if (item.verification.reason) row.append(el('p', item.verification.reason));
      checks.append(row);
    }
    container.append(checks);
  }
  const exportButton = el('button', 'Download answer', 'text-button'); exportButton.type = 'button';
  exportButton.addEventListener('click', () => {
    const sources = (result.evidence || []).map(s => '[' + s.source_id + '] ' + s.filename + ', page ' + s.page).join('\n');
    const blob = new Blob([result.answer + '\n\nSources\n' + sources + '\n\n' + status], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob); const link = document.createElement('a');
    link.href = url; link.download = 'ATLAS-answer.txt'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  container.append(exportButton);
}
$('file').addEventListener('change', async () => {
  if(state.indexing)return;
  const originalTask=$('task').value;
  state.indexing=true;sync();
  try {
  const file = $('file').files[0]; if (!file) return;
  if (!file.name.toLowerCase().endsWith('.pdf') || file.size > 20 * 1024 * 1024 || !file.size) throw new Error('Choose a non-empty PDF smaller than 20 MB.');
  $('upload-status').textContent = 'Reading and indexing your PDF…';
  try {
    const task = await api('/api/documents?name=' + encodeURIComponent(file.name) + ($('vision').checked ? '&vision=1' : ''), { method: 'POST', headers: { 'Content-Type': 'application/pdf' }, body: file });
    const result = await poll(task.job_id); state.selected.add(result.document.id); if (general() && originalTask==='general' && !activeChat && !['research','agents'].includes($('depth').value)) $('task').value = 'auto'; await refresh();
    $('upload-status').textContent = result.duplicate ? 'This PDF is already indexed.' : 'Ready · ' + result.document.chunks + ' passages indexed';
    if (result.visuals) {
      const v = result.visuals;
      $('upload-status').textContent += ' · ' + v.tables + ' tables · ' + v.captions.length + ' AI captions';
      if (v.skipped || v.issues.length) $('upload-status').textContent += ' · Some visuals could not be processed.';
    }
    if (result.scanned_pages?.length) $('upload-status').textContent += ' · Some scanned pages need OCR.';
  } catch (error) { $('upload-status').textContent = 'Upload did not finish.'; throw error; }
  } catch(error){notice(error.message);}
  finally { state.indexing=false;$('file').value = '';sync(); }
});
$('ask-form').addEventListener('submit', event => {
  event.preventDefault();
  const question = $('question').value.trim();
  if(state.hasImages||state.loadingImages)return submitVision(question);
  if(general() && $('depth').value==='research' && !state.selected.size){
    $('library').open=true;
    return notice('Select at least one PDF in Documents for Research.');
  }
  if (!question || (!['code', 'edit', 'app', 'general', 'dictionary', 'wikipedia', 'math', 'web'].includes($('task').value) && !state.selected.size) || (!['app','dictionary','wikipedia','sources','math','web'].includes($('task').value) && !state.online)) return;
  if ($('task').value === 'edit' && !state.editing) return notice('Load a saved output before asking for an edit.');
  if (!state.busy) enqueue({task:$('task').value,artifact_id:state.editing?.id||null,
    expected_revision:state.editing?.revision||null,question,document_ids:[...state.selected],
    verify:$('verify').checked,model:$('model').value,retrieval:$('retrieval').value,
    economy:$('economy').checked,mode:$('mode').value,large_model:$('large-model').value||null});
});
$('question').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!$('send').disabled) $('ask-form').requestSubmit(); else if (!state.busy) panel('library'); }
});
$('clear').addEventListener('click', () => { if (!state.busy) $('conversation').replaceChildren(welcome.cloneNode(true)); });
$('refresh').addEventListener('click', () => refresh().catch(error => notice(error.message)));
$('depth').addEventListener('change',sync);
const initialRefresh=refresh().catch(error => { notice(error.message); sync(); });

async function refreshArtifacts() {
  const data = await api('/api/artifacts');
  const previous = $('saved-output').value;
  $('saved-output').replaceChildren();
  const empty = el('option', 'Choose a saved output'); empty.value = ''; $('saved-output').append(empty);
  $('recent').replaceChildren();
  for (const item of data.artifacts) {
    const recent = el('button', item.title);
    recent.title = item.title;
    recent.onclick = () => {
      if (state.busy) return;
      if (mobile.matches) sidebar(false);
      loadArtifact(item.id).catch(error => notice(error.message));
    };
    $('recent').append(recent);
    const option = el('option', item.title + ' · revision ' + item.revision); option.value = item.id;
    $('saved-output').append(option);
  }
  filterOutputs();
  if (data.artifacts.some(item => item.id === previous)) $('saved-output').value = previous;
}
async function loadArtifact(id, revision) {
  const item = await api('/api/artifacts/' + id + (revision ? '?revision=' + revision : ''));
  state.editing = item;
  $('output-title').value = item.title; $('output-text').value = item.content;
  $('output-editor').open = true; $('saved-output').value = item.id;
  const latest = await api('/api/artifacts/' + id);
  $('output-revision').replaceChildren();
  for (let number = latest.revision; number >= Math.max(1, latest.revision - 99); number--) {
    const option = el('option', 'Revision ' + number); option.value = String(number); $('output-revision').append(option);
  }
  $('output-revision').value = String(item.revision);
  $('tool-output').textContent = item.metadata.edited_not_reverified ? 'Edited file: claim verification must be repeated before treating this revision as verified.' : 'Loaded saved revision. Edits will create a new revision.';
}
$('saved-output').addEventListener('change', () => {
  if ($('saved-output').value) loadArtifact($('saved-output').value).catch(error => notice(error.message));
});
$('output-revision').addEventListener('change', () => {
  if (state.editing) loadArtifact(state.editing.id, Number($('output-revision').value)).catch(error => notice(error.message));
});
$('save-output').addEventListener('click', () => runTask(async () => {
  const item = await jsonPost('/api/artifacts', { title: $('output-title').value, content: $('output-text').value,
    artifact_id: state.editing?.id || null, expected_revision: state.editing?.revision || null });
  await refreshArtifacts(); await loadArtifact(item.id); $('tool-output').textContent = 'Saved revision ' + item.revision + '. Edited content has not been verified.';
}));
$('new-output').addEventListener('click', () => {
  state.editing = null; $('output-title').value = ''; $('output-text').value = '';
  $('output-revision').replaceChildren(); $('tool-output').textContent = ''; $('output-editor').open = true;
});
$('run-calculation').addEventListener('click', () => runTask(async () => {
  const result = await jsonPost('/api/calculate', { source: $('output-text').value });
  $('tool-output').replaceChildren(el('div',result.output),copyControl(result.output,'Copy output'),el('p',result.notice));
}));
$('task').addEventListener('change', sync);

async function refreshConnections() {
  const data = await api('/api/connections');
  $('connection-apps').replaceChildren();
  for (const app of data.apps) {
    const row = el('div', undefined, 'connection-app');
    row.append(el('strong', app.label), el('p', (app.installed ? 'Installed' : 'Not found') + ' · ' + app.description, 'muted small'));
    const button = el('button', 'Open ' + app.label, 'text-button connection-action'); button.type = 'button';
    button.dataset.available = String(app.launch_available); button.disabled = !app.launch_available || state.busy;
    button.addEventListener('click', () => runTask(async () => {
      const url = app.open_url ? $('connection-url').value.trim() : null;
      const result = await jsonPost('/api/connections/launch', { app_id: app.id, url });
      $('connection-status').textContent = result.notice;
    }));
    row.append(button); $('connection-apps').append(row);
  }
}
$('connections-refresh').addEventListener('click', () => runTask(refreshConnections));
$('wa-prepare').addEventListener('click', () => runTask(async () => {
  $('wa-draft').replaceChildren();
  const result = await jsonPost('/api/connections/whatsapp/draft', { phone: $('wa-phone').value, message: $('wa-message').value });
  $('wa-draft').append(el('p', 'Recipient: +' + result.phone), el('pre', result.message), el('p', result.notice, 'muted small'));
  const link = el('a', 'Open prepared draft in WhatsApp ↗'); link.href = result.url; link.target = '_blank'; link.rel = 'noopener noreferrer';
  $('wa-draft').append(link);
  $('connection-status').textContent = 'Draft prepared locally. No message has been sent.';
}));
for (const id of ['wa-phone', 'wa-message']) $(id).addEventListener('input', () => {
  $('wa-draft').replaceChildren(); $('connection-status').textContent = 'Message or number changed. Prepare a new draft before opening WhatsApp.';
});

const mobile = matchMedia('(max-width:760px)');
function sidebar(open) {
  document.body.classList.toggle('collapsed', !mobile.matches && !open);
  document.body.classList.toggle('mobile-open', mobile.matches && open);
  $('sidebar').inert = !open;
  $('side').setAttribute('aria-expanded', String(open));
}
function panel(id) {
  sidebar(true);
  if($(id).closest('#extras'))$('extras').open=true;
  $(id).open = true;
  $(id).scrollIntoView({block:'nearest'});
}
function resizeQuestion() {
  const q = $('question');
  q.style.height = 'auto';
  q.style.height = Math.min(145, q.scrollHeight) + 'px';
}
function filterOutputs() {
  for (const item of $('recent').children) item.hidden = !item.textContent.toLowerCase().includes($('filter').value.toLowerCase());
}
sidebar(!mobile.matches);
mobile.addEventListener('change', () => sidebar(!mobile.matches));
$('side').onclick = () => sidebar($('sidebar').inert);
$('shade').onclick = $('close-side').onclick = () => sidebar(false);
$('add').onclick = $('selection-hint').onclick = () => panel('library');
$('options').onclick = () => panel('research');
$('editor-toggle').onclick = () => {
  $('output-editor').open = !$('output-editor').open;
  if (mobile.matches) sidebar(false);
};
$('search-toggle').onclick = () => {
  $('filter').hidden = !$('filter').hidden;
  $('filter').value = ''; filterOutputs();
  if (!$('filter').hidden) $('filter').focus();
};
$('filter').oninput = filterOutputs;
$('question').oninput = resizeQuestion;
$('clear').onclick = () => {
  clearVision();
  $('output-editor').open = false; $('question').value = ''; resizeQuestion();
  activeChat=null; updateProjectLabel();window.trackWorkspaceChat?.(null);restoreDraft();  window.speechSynthesis?.cancel(); $('task').value = 'general'; sync(); notice();
  if (mobile.matches) sidebar(false);
  $('question').focus();
};
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (mobile.matches && !$('sidebar').inert) sidebar(false);
    else $('output-editor').open = false;
  }
});
for (const btn of document.querySelectorAll('[data-task]')) btn.onclick = () => {
  if (state.busy) return;
  $('task').value = btn.dataset.task; sync();
  $('question').value = {quiz:'Create a practice quiz with an answer key.',summary:'Summarize the main points in my notes.',compare:'Compare the selected documents and cite their differences.'}[btn.dataset.task];
  resizeQuestion(); $('question').focus();
  if (state.selected.size < (btn.dataset.task === 'compare' ? 2 : 1)) panel('library');
};

function copyControl(text, label) {
  const button = el('button', label, 'copy-action');
  button.type = 'button';
  button.setAttribute('aria-live','polite');
  let timer;
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = 'Copied ✓';
    } catch {
      const field = el('textarea');
      field.value = text;
      field.className = 'clipboard-field';
      document.body.append(field);
      field.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch {}
      field.remove(); button.focus();
      button.textContent = ok ? 'Copied ✓' : 'Copy unavailable';
    }
    clearTimeout(timer);
    timer = setTimeout(()=>button.textContent=label,1800);
  };
  return button;
}
function formattedReply(raw) {
  const root = el('div', undefined, 'reply-body');
  const answer = el('div', undefined, 'answer');
  const lines = raw.replace(/\r\n?/g,'\n').split('\n');
  let prose = [], hint = '';
  function flush() {
    if (prose.length) {
      const text = prose.join('\n');
      if (text.trim()) answer.append(markdownBlock(text));
      hint = text.trim().split('\n').pop().replace(/[*#_:\s]/g,'').toLowerCase();
      prose = [];
    }
  }
  for (let i=0; i<lines.length; i++) {
    const match = lines[i].match(/^\s*(\x60{3,}|~{3,})\s*([^\s\x60~]*)[^\x60~]*$/);
    if (!match) { prose.push(lines[i]); continue; }
    flush();
    const lang = match[2].toLowerCase(), body=[];
    const end = new RegExp('^\\s*' + match[1][0] + '{'+match[1].length+',}\\s*$');
    while (++i<lines.length && !end.test(lines[i])) body.push(lines[i]);
    const afterCommand = answer.lastElementChild?.classList.contains('terminal');
    const output = (afterCommand && !lang && !hint) || /^(output|stdout|stderr|result|expected-output)$/.test(lang) ||
      (/(output|results?)$/.test(hint) && /^(text|plaintext|console|bash|sh)?$/.test(lang));
    const terminal = !output && /^(bash|shell|sh|zsh|terminal|console|cmd|powershell|fish|ps1|shell-session)$/.test(lang);
    const kind = output ? 'output' : terminal ? 'terminal' : 'code';
    const title = output ? 'Expected output' : terminal ? 'Terminal' : lang || 'Code';
    const box = el('section',undefined,'snippet '+kind);
    const bar = el('div',undefined,'snippet-bar');
    const value = body.join('\n');
    bar.append(el('span',title),copyControl(value,terminal?'Copy commands':output?'Copy output':'Copy code'));
    const pre = el('pre'); pre.tabIndex=0; decorateCode(pre,bar,value,lang,kind);
    box.append(bar,pre);answer.append(box);hint='';
  }
  flush(); root.append(answer,copyControl(raw,'Copy response'));return root;
}

let activeChat=null;
const documentReady=new Promise(resolve=>{
  if(document.readyState==='complete')resolve();
  else document.addEventListener('DOMContentLoaded',resolve,{once:true});
});
const chatDB=new Promise((resolve,reject)=>{
  const req=indexedDB.open('atlas-history',2);
  req.onupgradeneeded=()=>{
    if(!req.result.objectStoreNames.contains('chats'))req.result.createObjectStore('chats',{keyPath:'id'});
    if(!req.result.objectStoreNames.contains('privacy'))req.result.createObjectStore('privacy',{keyPath:'id'});
  };
  req.onblocked=()=>reject(Error('Close older ATLAS tabs to upgrade chat storage.'));
  req.onsuccess=()=>resolve(req.result);
  req.onerror=()=>reject(req.error);
});
async function historyRaw(method,value) {
  const db=await chatDB;
  return new Promise((resolve,reject)=>{
    const tx=db.transaction('chats',['getAll','get'].includes(method)?'readonly':'readwrite');
    const store=tx.objectStore('chats');
    const req=method==='getAll'?store.getAll():store[method](value);
    tx.oncomplete=()=>resolve(req.result);
    tx.onabort=()=>reject(tx.error);
  });
}
async function historyStore(method,value){
  await documentReady;
  return window.vaultHistory?window.vaultHistory(method,value):historyRaw(method,value);
}
function historyError(){notice('Chat history unavailable. Check browser storage permissions and free space.');}
function openChat(chat) {
  if(state.busy||window.vaultLocked?.())return;
  stopVoice();notice();clearVision();activeChat=chat;state.folder=chat.folder||'';updateProjectLabel();window.trackWorkspaceChat?.(chat);
  $('conversation').replaceChildren();$('output-editor').open=false;
  for(const [index,{question,result}] of chat.entries.entries()){
    const msg=el('article',undefined,'message');
    msg.append(el('div',question,'question'));renderAnswer(msg,result);messageActions(msg,chat,index);$('conversation').append(msg);
  }
  state.selected=new Set(chat.docs.filter(id=>state.docs.some(d=>d.id===id)));
  $('task').value=chat.task==='edit'?'general':chat.task;
  restoreDraft();renderDocuments();sync();showActive();
  $('conversation').scrollTop=$('conversation').scrollHeight;
  $('chat-filter').value='';showChats().catch(historyError);
  if(mobile.matches)sidebar(false);
}
async function showChats(){
  const list=await historyStore('getAll');
  const term=$('chat-search').value.toLowerCase();
  const filter=$('chat-filter'),selected=filter.value;
  filter.replaceChildren(new Option('All chats',''),new Option('Favourites','favorites'),new Option('Archived','archive'));
  for(const folder of [...new Set(list.map(x=>x.folder).filter(Boolean))].sort())filter.append(new Option(folder,'folder:'+folder));
  if([...filter.options].some(o=>o.value===selected))filter.value=selected;
  if(state.folder&&!Array.from(filter.options).some(o=>o.value==='folder:'+state.folder))
    filter.add(new Option(state.folder,'folder:'+state.folder));
  if(state.folder&&(!selected||selected.startsWith('folder:')))filter.value='folder:'+state.folder;
  $('chats').replaceChildren();
  let lastGroup='';
  for(const chat of list.sort((a,b)=>Number(!!b.pinned)-Number(!!a.pinned)||b.updated-a.updated)){
    if(filter.value==='archive'?!chat.archived:chat.archived&&!term)continue;
    if(filter.value==='favorites'&&!chat.entries.some(e=>e.feedback===1))continue;
    if(filter.value.startsWith('folder:')&&filter.value!=='folder:'+chat.folder)continue;
    if(!chat.title.toLowerCase().includes(term)&&!chat.entries.some(e=>(e.question+' '+e.result.answer).toLowerCase().includes(term)))continue;
    const date=new Date(chat.updated);
    const group=chat.pinned?'Pinned':date.toDateString()===new Date().toDateString()?'Today':date.toLocaleDateString();
    if(group!==lastGroup){$('chats').append(el('div',group,'chat-date'));lastGroup=group;}
    const row=el('div',undefined,'chat-row'),open=el('button',(chat.archived?'Archived · ':chat.pinned?'★ ':'')+chat.title);
    open.title=chat.title;open.dataset.chatId=chat.id;
    row.draggable=true;row.ondragstart=e=>e.dataTransfer.setData('application/x-atlas-chat',chat.id);
    if(chat.id===activeChat?.id)open.setAttribute('aria-current','page');
    open.onclick=()=>openChat(chat);
    const menu=el('details'),actions=el('summary','•••');
    actions.setAttribute('aria-label','Chat actions');menu.append(actions);
    for(const label of ['Rename','Move to folder',chat.pinned?'Unpin':'Pin',chat.archived?'Restore':'Archive','Export','Delete']){
      const button=el('button',label);
      button.onclick=async()=>{
        if(state.busy)return;
        if(queueItems().some(item=>item.chat===chat.id))return notice('Finish or cancel queued messages before changing this chat.');
        menu.open=false;
        try{
          if(['Pin','Unpin','Archive','Restore'].includes(label)){
            if(label==='Pin'||label==='Unpin')chat.pinned=!chat.pinned;
            else chat.archived=!chat.archived;
            await historyStore('put',chat);
          }else if(label==='Move to folder'){
            const name=prompt('Folder name (leave blank to remove)',chat.folder||'');
            if(name===null)return;
            chat.folder=name.trim().slice(0,60);await historyStore('put',chat);
            if(activeChat?.id===chat.id){activeChat.folder=state.folder=chat.folder;updateProjectLabel();}
          }else if(label==='Rename'){
            const name=prompt('Chat name',chat.title)?.trim();if(!name)return;
            chat.title=name.slice(0,120);await historyStore('put',chat);
            if(activeChat?.id===chat.id)activeChat.title=chat.title;
          }else if(label==='Delete'){
            if(!confirm('Delete this conversation from this browser? Saved outputs remain separate.'))return;
            await historyStore('delete',chat.id);window.removeWorkspaceTab?.(chat.id);if(activeChat?.id===chat.id)$('clear').click();
          }else{
            const a=el('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(chat,null,2)],{type:'application/json'}));
            a.download='ATLAS-chat.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
          }
          await showChats();
        }catch{historyError()}
      };
      menu.append(button);
    }
    row.append(open,menu);$('chats').append(row);
  }
}
$('chat-filter').onchange=()=>{
  const v=$('chat-filter').value;
  if(v.startsWith('folder:')||state.folder){state.folder=v.startsWith('folder:')?v.slice(7):'';$('clear').click();}
  showChats().catch(historyError);
};
$('chat-search').oninput=()=>showChats().catch(historyError);
showChats().catch(historyError);
async function refreshReadiness(health) {
  const issues = [];
  if (!health.ollama) issues.push('Ollama is offline. Start Ollama locally.');
  else if (!health.models.length) issues.push('No Ollama model is installed. Install qwen3:4b or another supported local model.');
  try {
    const data = await api('/api/readiness');
    if (!data.dependencies_installed) issues.push('Missing Python packages: ' + data.missing.join(', ') + '. Install requirements.txt in the project environment.');
    $('readiness-title').textContent = issues.length ? 'Setup required · web server running' : 'Setup checks passed';
    $('readiness-text').textContent = issues.length ? issues.join(' ') : 'Dependencies and model discovery checks passed. Model weights and live inference still need validation.';
    $('readiness-panel').open = !!issues.length;
    $('readiness-panel').classList.toggle('setup-required', !!issues.length);
  } catch {
    $('readiness-title').textContent = 'Readiness check unavailable';
    $('readiness-text').textContent = 'Refresh to check the installation again.';
  }
}
