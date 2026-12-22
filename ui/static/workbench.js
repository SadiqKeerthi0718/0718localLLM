'use strict';
let workTabs=[],artifactPreview=null,splitChatId=null,pendingProjectMove=null;
function renderWorkspaceTabs(){
  const bar=$('chat-tabs');bar.replaceChildren();
  if(!workTabs.length)workTabs=[{id:null,title:'New chat'}];
  for(const tab of workTabs){
    const row=el('div',undefined,'workspace-tab'),active=tab.id===(activeChat?.id||null);
    const button=action(tab.title,()=>selectWorkspaceTab(tab.id),'Open tab: '+tab.title);
    button.setAttribute('role','tab');button.setAttribute('aria-selected',String(active));
    button.title=tab.title;
    const close=action('×',()=>closeWorkspaceTab(tab.id),'Close tab: '+tab.title);
    row.append(button,close);row.draggable=!!tab.id;
    row.ondragstart=e=>{if(tab.id)e.dataTransfer.setData('application/x-atlas-tab',tab.id);};
    row.ondragover=e=>{if(e.dataTransfer.types.includes('application/x-atlas-tab'))e.preventDefault();};
    row.ondrop=e=>{
      const id=e.dataTransfer.getData('application/x-atlas-tab');if(!id||id===tab.id)return;
      e.preventDefault();e.stopPropagation();
      const previous=workTabs.findIndex(t=>t.id===id),target=workTabs.findIndex(t=>t.id===tab.id);
      if(previous>=0&&target>=0)workTabs.splice(target,0,workTabs.splice(previous,1)[0]);
      renderWorkspaceTabs();
    };
    bar.append(row);
  }
}
window.trackWorkspaceChat=chat=>{
  if(vaultLocked())return;
  const id=chat?.id||null,title=chat?.title||'New chat';
  const found=workTabs.find(t=>t.id===id);
  if(found)found.title=title;
  else if(id&&workTabs.some(t=>t.id===null)){const draft=workTabs.find(t=>t.id===null);draft.id=id;draft.title=title;}
  else workTabs.push({id,title});
  renderWorkspaceTabs();
};
window.refreshWorkspaceTab=chat=>{const t=workTabs.find(x=>x.id===chat.id);if(t){t.title=chat.title;renderWorkspaceTabs();}};
window.removeWorkspaceTab=id=>{workTabs=workTabs.filter(t=>t.id!==id);renderWorkspaceTabs();};
async function selectWorkspaceTab(id){
  if(vaultLocked()||state.busy)return;
  if(!id){$('clear').click();return;}
  const chat=await historyStore('get',id);
  if(chat)openChat(chat);
  else window.removeWorkspaceTab(id);
}
async function closeWorkspaceTab(id){
  workTabs=workTabs.filter(t=>t.id!==id);
  if(id===(activeChat?.id||null)){if(workTabs.length)await selectWorkspaceTab(workTabs[workTabs.length-1].id);else $('clear').click();}
  renderWorkspaceTabs();
}
async function moveWorkspaceChat(id,project){
  if(vaultLocked())return;
  if(queueItems().some(item=>item.chat===id))return notice('Finish queued messages before moving this conversation.');
  const chat=await historyStore('get',id);
  if(!chat)return;
  chat.folder=project;await historyStore('put',chat);
  if(activeChat?.id===id)openChat(chat);else await showChats();
}
$('chat-tabs').ondragover=e=>{if(e.dataTransfer.types.includes('application/x-atlas-chat'))e.preventDefault();};
$('chat-tabs').ondrop=e=>{const id=e.dataTransfer.getData('application/x-atlas-chat');if(id){e.preventDefault();selectWorkspaceTab(id).catch(historyError);}};
$('chat-tabs').onkeydown=e=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
  const tabs=[...$('chat-tabs').querySelectorAll('[role="tab"]')],index=tabs.indexOf(document.activeElement);
  if(index<0)return;
  e.preventDefault();const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(index+(e.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
  tabs[next].focus();
};
$('new-tab').onclick=()=>$('clear').click();
function openWorkbench(title){
  closeReader();$('workbench-pane').hidden=false;document.body.classList.add('workbench-open');
  $('workbench-title').textContent=title;$('workbench-content').replaceChildren();
  $('workbench-frame').hidden=true;$('workbench-frame').removeAttribute('srcdoc');
  for(const id of ['workbench-source','workbench-copy','workbench-download','workbench-studio'])$(id).hidden=true;
}
window.closeWorkbench=()=>{
  artifactPreview=null;splitChatId=null;$('workbench-pane').hidden=true;
  $('workbench-content').replaceChildren();$('workbench-frame').removeAttribute('srcdoc');
  document.body.classList.remove('workbench-open');
};
window.clearWorkbench=()=>{closeWorkbench();workTabs=[];renderWorkspaceTabs();};
$('workbench-close').onclick=closeWorkbench;
async function openSplitPicker(){
  if(vaultLocked())return;
  const list=$('split-list');list.replaceChildren(el('p','Loading conversations…'));
  $('split-picker').showModal();
  const chats=await historyStore('getAll');list.replaceChildren();
  for(const chat of chats.filter(c=>c.id!==activeChat?.id).sort((a,b)=>(b.updated||0)-(a.updated||0)).slice(0,100)){
    list.append(action(chat.title,()=>{$('split-picker').close();showSplit(chat);}));
  }
  if(!list.children.length)list.append(el('p','Save another conversation to use split view.'));
}
function showSplit(chat){
  artifactPreview=null;splitChatId=chat.id;openWorkbench('Conversation · '+chat.title);
  for(const entry of chat.entries.slice(-60)){
    const message=el('article',undefined,'workbench-message');
    message.append(el('div',entry.question,'question'),formattedReply(entry.result.answer));$('workbench-content').append(message);
  }
  $('workbench-content').scrollTop=0;
}
$('split-chat').onclick=()=>openSplitPicker().catch(historyError);
$('split-cancel').onclick=()=>$('split-picker').close();
function staticArtifact(html){
  const template=document.createElement('template');template.innerHTML=html;
  const allowed=new Set('div span article section main aside header footer nav button p pre code h1 h2 h3 h4 h5 h6 b strong small i em blockquote ul ol li br hr table thead tbody tr th td label input textarea details summary figure figcaption'.split(' '));
  for(const node of template.content.querySelectorAll('*')){
    if(node.namespaceURI!=='http://www.w3.org/1999/xhtml'||!allowed.has(node.localName)){node.remove();continue;}
    for(const attribute of [...node.attributes])if(!['title','placeholder','value','disabled','open','type','min','max','step','checked'].includes(attribute.name))node.removeAttribute(attribute.name);
    if(node.localName==='input'&&!['text','number','range','checkbox','radio'].includes(node.type))node.type='text';
  }
  const container=el('div');container.append(template.content);
  return '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; form-action \'none\'; base-uri \'none\'"><body>'+container.innerHTML+'</body>';
}
async function openArtifactPreview(result,title='Response'){
  if(vaultLocked())return;
  openWorkbench('Artifact · '+title);
  let text=result.answer||'',html=(text.match(/\x60{3}html\s*\n([\s\S]*?)\x60{3}/i)||[])[1];
  if(!html&&/^\s*<(?:!doctype html|html|body|section|div)/i.test(text))html=text;
  artifactPreview={text,html,source:false,title};
  for(const id of ['workbench-source','workbench-copy','workbench-download','workbench-studio'])$(id).hidden=false;
  renderArtifactPreview();
}
function renderArtifactPreview(){
  if(!artifactPreview)return;
  const {text,html,source}=artifactPreview,box=$('workbench-content'),frame=$('workbench-frame');
  box.replaceChildren();frame.hidden=true;frame.removeAttribute('srcdoc');
  $('workbench-source').textContent=source?'Preview':'Source';
  if(source){box.append(el('pre',text,'workbench-source-text'));return;}
  if(html){box.append(el('p','Static, isolated HTML preview. Scripts and network access are disabled.','answer-meta'));frame.srcdoc=staticArtifact(html);frame.hidden=false;}
  else box.append(formattedReply(text));
}
function previewLatest(){
  const entry=activeChat?.entries?.at(-1);
  if(entry)openArtifactPreview(entry.result,entry.question);
  else notice('Ask a question first to preview a response.');
}
$('preview-last').onclick=previewLatest;
$('workbench-source').onclick=()=>{if(artifactPreview){artifactPreview.source=!artifactPreview.source;renderArtifactPreview();}};
$('workbench-copy').onclick=async()=>{if(artifactPreview)await navigator.clipboard.writeText(artifactPreview.text);};
$('workbench-download').onclick=()=>{if(artifactPreview)downloadText(artifactPreview.html?'ATLAS-artifact.html':'ATLAS-artifact.md',artifactPreview.html||artifactPreview.text);};
$('workbench-studio').onclick=()=>{
  if(!artifactPreview)return;
  const html=artifactPreview.html,text=html||artifactPreview.text;
  if(new Blob([text]).size>64000)return notice('This artifact exceeds the Code Studio file limit.');
  openSnippet(html?'artifact.html':'artifact.md',text);toolPage('studio');closeWorkbench();
};
const keyDefaults={'tab-key':'1','split-key':'2','artifact-key':'3'};
for(const [name,value]of Object.entries(keyDefaults)){
  const input=$(name);input.value=localStorage.getItem('atlas.shortcut.'+name)||value;
  input.onchange=()=>{
    const values=Object.keys(keyDefaults).map(k=>$(k).value);
    if(new Set(values).size!==values.length){input.value=localStorage.getItem('atlas.shortcut.'+name)||value;return notice('Choose a distinct key for each workspace shortcut.');}
    localStorage.setItem('atlas.shortcut.'+name,input.value);
  };
}
$('projects').ondragover=e=>{if(e.dataTransfer.types.includes('application/x-atlas-chat'))e.preventDefault();};
$('projects').ondrop=e=>{const id=e.dataTransfer.getData('application/x-atlas-chat');if(!id)return;e.preventDefault();pendingProjectMove=id;navigation('projects');};
window.consumeProjectMove=()=>{const id=pendingProjectMove;pendingProjectMove=null;return id;};
document.addEventListener('keydown',event=>{
  if(!(event.metaKey||event.ctrlKey)||!event.shiftKey||vaultLocked()||document.querySelector('dialog[open]'))return;
  const key=event.code.startsWith('Digit')?event.code.slice(5):event.key;
  const commands={'tab-key':()=>$('new-tab').click(),'split-key':()=>$('split-chat').click(),'artifact-key':previewLatest};
  for(const [name,fn]of Object.entries(commands))if(key===$(name).value){event.preventDefault();fn();break;}
});
renderWorkspaceTabs();
