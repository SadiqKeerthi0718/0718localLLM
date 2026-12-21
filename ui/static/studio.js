'use strict';
// Imported files are working copies. Neither model responses nor previews write to disk.
const files=[];
const editor=$('code-input');
let selectedFile,proposal,studioJob,studioVersion=0;
function languageFor(name){
  return ({py:'python',js:'javascript',mjs:'javascript',html:'html',htm:'html',css:'css'})[name.split('.').pop().toLowerCase()]||'text';
}
function uniqueName(name){
  let candidate=name,i=1;
  while(files.some(f=>f.name===candidate))candidate=name.replace(/(\.[^/.]+)?$/,m=>'-'+(++i)+m);
  return candidate;
}
function addFile(name,text,checked=true,fresh=false){
  const f={name:uniqueName(name),lang:languageFor(name),text,original:fresh?'':text,checked,fresh};
  files.push(f);return f;
}
function output(text,copy=text){
  $('actual').textContent=text;
  $('copy-output').replaceChildren();
  if(copy)$('copy-output').append(copyControl(copy,'Copy'));
}
function logStudio(text){
  const box=$('studio-terminal');
  box.textContent=(box.textContent+'› '+text+'\n').slice(-4000);
  box.scrollTop=box.scrollHeight;
}
function resetOutput(){
  studioVersion++;
  output('');$('preview').hidden=true;$('preview').removeAttribute('srcdoc');
  proposal=null;$('studio-review').hidden=true;
}
function selectFile(file){
  selectedFile=file;$('filename').value=file.name;$('language').value=file.lang;
  editor.value=file.text;$('expected').value=file.expected||'';
  resetOutput();drawFiles();paintCode();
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
  stopVoice();toolPage('studio');
  if(files.length>=100)return output('Remove a file before adding another.');
  files.forEach(f=>f.checked=false);
  $('file-search').value='';selectFile(addFile(name,text,true,true));
}
$('open-studio').onclick=()=>{stopVoice();toolPage('studio');};
$('new-code').onclick=()=>openSnippet('untitled.py','');
$('empty-project').onclick=()=>{if(confirm('Clear all working copies and unsaved edits?')){
  files.length=0;$('studio-terminal').textContent='';$('new-code').click();
}};
$('remove-file').onclick=()=>{
  if(selectedFile.text!==selectedFile.original&&!confirm('Discard edits to this working copy?'))return;
  files.splice(files.indexOf(selectedFile),1);selectFile(files[0]||addFile('untitled.py','',true,true));
};
function cursorPosition(){
  const before=editor.value.slice(0,editor.selectionStart).split('\n');
  $('cursor').textContent='Ln '+before.length+' · Col '+(before.at(-1).length+1);
}
function alignPaint(){
  $('paint').scrollTop=editor.scrollTop;$('paint').scrollLeft=editor.scrollLeft;
  $('gutter').scrollTop=editor.scrollTop;
}
function paintCode(){
  const value=editor.value,view=$('paint');
  const lang=selectedFile.lang==='text'?selectedFile.name.split('.').pop():selectedFile.lang;
  view.textContent=value+'\n';
  if(value.length<60000&&window.hljs&&hljs.getLanguage(lang)){
    try{view.innerHTML=hljs.highlight(value+'\n',{language:lang,ignoreIllegals:true}).value;}catch{}
  }
  $('gutter').textContent=value.split('\n').map((_,i)=>i+1).join('\n');
  alignPaint();cursorPosition();
}
editor.onscroll=alignPaint;
editor.onselect=editor.onkeyup=editor.onclick=cursorPosition;
editor.oninput=()=>{selectedFile.text=editor.value;selectedFile.error='';resetOutput();drawFiles();paintCode();};
editor.onkeydown=e=>{
  if(e.key==='Tab'&&!e.shiftKey){
    e.preventDefault();editor.setRangeText('    ',editor.selectionStart,editor.selectionEnd,'end');editor.oninput();
  }
  if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();$('run-code').click();}
};
$('language').onchange=()=>{selectedFile.lang=$('language').value;resetOutput();paintCode();};
$('filename').oninput=()=>{
  selectedFile.name=$('filename').value;$('language').value=languageFor(selectedFile.name);
  $('language').onchange();drawFiles();
};
$('expected').oninput=()=>selectedFile.expected=$('expected').value;
$('file-search').oninput=drawFiles;
$('download-file').onclick=()=>downloadText(selectedFile.name.split('/').pop()||'snippet.txt',selectedFile.text);
$('restore-code').onclick=()=>{if(confirm(selectedFile.previous!==undefined?'Undo the last AI edit?':'Restore the original working copy?')){
  selectedFile.text=selectedFile.previous??selectedFile.original;delete selectedFile.previous;selectFile(selectedFile);
}};
$('clear-output').onclick=()=>{resetOutput();$('studio-terminal').textContent='';};
for(const id of ['pick-files','pick-dir'])$(id).onchange=async e=>{
  const selected=Array.from(e.target.files);e.target.value='';
  let first,count=0;
  for(const file of selected){
    const path=file.webkitRelativePath||file.name;
    if(files.length>=100||file.size>64000||/(^|\/)(\.|node_modules\/|venv\/|dist\/|build\/)/.test(path)||
       !/\.(py|js|jsx|tsx?|mjs|html?|css|json|md|rs|go|java|c|cpp|h|rb|swift|sql|txt)$/i.test(path))continue;
    try{
      const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
      if(text.includes('\0'))continue;
      if(!first){
        if(files.length===1&&files[0].fresh&&!files[0].text)files.length=0;
        files.forEach(f=>f.checked=false);
      }
      const f=addFile(path.replace(/^[^/]+\//,''),text,!first);first=first||f;count++;
    }catch{continue;}
  }
  if(first){$('file-search').value='';selectFile(first);}
  output('Loaded '+count+' of '+selected.length+' files. Limit 100 UTF-8 files, 64 KB each. Hidden and dependency folders skipped.');
};
selectFile(addFile('untitled.py','',true,true));
const studioCall=data=>jsonPost('/api/studio',data);
function patchFor(f,name=f.name){
  return studioCall({operation:'patch',source:f.text,original:f.original,name,new:f.fresh});
}
$('project-patch').onclick=async()=>{
  const changed=files.filter(f=>f.text!==f.original).map(f=>({...f}));
  if(!changed.length)return output('No changes.');
  if(new Set(files.map(f=>f.name.toLowerCase())).size!==files.length)return output('Use unique file names before exporting.');
  try{
    let patch='';
    for(const f of changed)patch+=(await patchFor(f)).output;
    downloadText('atlas-project.patch',patch);
    logStudio('Exported '+changed.length+' changes. Review with git apply --check atlas-project.patch');
  }catch(e){output(e.message);}
};
for(const id of ['run-code','run-project','diff-code','check-code','patch-code'])$(id).onclick=async()=>{
  const op=id.split('-')[0];
  const f=selectedFile,source=f.text;
  resetOutput();const version=studioVersion;
  logStudio(op+' '+f.name);output('Working…','');
  try{
    const name=op==='patch'?prompt('Repository-relative path for this edited file',f.name):f.name;
    if(name===null)return resetOutput();
    const data=op==='patch'?await patchFor(f,name):await studioCall({operation:op,language:f.lang,source:id==='run-project'?projectSource(f):source,original:f.original});
    if(version!==studioVersion)return;
    if(op==='patch'&&data.output)downloadText('atlas.patch',data.output);
    logStudio(data.ok?'Completed':'Failed · use Suggest fix to review');
    if(['patch','diff'].includes(op)&&!data.output)return output('No changes.');
    const expected=$('expected').value;
    const compare=op==='run'&&data.ok&&expected&&!data.truncated?(expected.trimEnd()===data.output.trimEnd()?'Matches expected output':'Differs from expected output'):'';
    f.error=data.ok?'':data.output;
    output([data.ok?'':'Error',data.output||'No output',compare,data.truncated?'Output truncated':''].filter(Boolean).join('\n'),data.output);
  }catch(e){if(version===studioVersion)output(e.message);}
};

function proposedText(answer){
  const blocks=[...answer.matchAll(/^```[^\n]*\n([\s\S]*?)^```\s*$/gm)];
  if(blocks.length!==1||!blocks[0][1].trim())throw Error('Expected one complete code block. Refine the request and retry.');
  return blocks[0][1];
}
async function askStudio(kind){
  if(studioJob)return;
  const f=selectedFile,model=$('model').value,tests=kind==='test';
  if(!model||!state.online)return output('Connect Ollama and refresh ATLAS first.');
  if(tests&&!['python','javascript'].includes(f.lang))return output('Choose Python or JavaScript for runnable tests.');
  if(!f.checked)return output('Check the active file to include it in the request.');
  const project=JSON.stringify(files.filter(x=>x.checked).map(x=>({file:x.name,content:x.text})));
  if(project.length>8500)return output('Reduce checked files to 8,500 JSON characters.');
  const instruction=kind==='debug'?'Fix errors. Latest diagnostic: '+(f.error||'inspect the source').slice(0,500):
    tests?'Write runnable tests including edge cases for this file. Return ONLY test statements. ATLAS appends them after the exact active source. Do not redefine or import the implementation. Use simple assertions without dependencies. Invoke the tests and print a success message if all pass.':
    kind==='explain'?'Explain this file, its dependencies and any likely bugs.':$('studio-request').value.trim();
  if(!instruction)return output('Describe a change first.');
  const question=('Active file: '+f.name+'. '+instruction+(kind==='explain'?'':' Return exactly one fenced code block with the complete '+(tests?'test file':'replacement file')+', no commentary or terminal output.')).slice(0,2000);
  resetOutput();const version=studioVersion;
  const id=studioJob=uid();
  $('cancel-code').hidden=false;logStudio(modelLabel(model)+' · '+kind+' '+f.name);
  output('Waiting for the local model…','');
  try{
    await jsonPost('/api/tasks',{task:'general',model,question,project,request_id:id,history:[]});
    while(studioJob===id){
      const job=await api('/api/jobs/'+id);
      if(version!==studioVersion||studioJob!==id)return;
      if(job.status==='done'){
        const r=job.result;
        output(r.answer);
        if(kind==='explain')return;
        if(r.is_truncated)throw Error('Incomplete reply. No changes applied.');
        const proposed=proposedText(r.answer);
        const text=tests?f.text+'\n\n'+proposed:proposed;
        if(new Blob([text]).size>64000)throw Error('Proposed file exceeds 64 KB.');
        if(!tests&&text===f.text)return output('No changes proposed.');
        proposal={f,text,tests,original:f.text};
        $('review-label').textContent=tests?'Review new test file':'Review replacement · '+f.name;
        $('review-old').textContent=f.text||'(empty)';
        $('review-new').textContent=text;
        $('studio-review').hidden=false;
        output('Review before accepting. No code was executed.','');
        $('studio-review').scrollIntoView({block:'nearest'});return;
      }
      if(job.status==='error'||job.status==='cancelled')throw Error(job.error||'Cancelled');
      if(job.preview)output(job.preview,'');
      await delay(400);
    }
  }catch(e){if(version===studioVersion)output(e.message);}
  finally{
    if(studioJob===id){studioJob=null;$('cancel-code').hidden=true;}
    jsonPost('/api/discard',{id}).catch(()=>{});
  }
}
for(const kind of ['debug','test','explain','propose'])$(kind+'-code').onclick=()=>askStudio(kind);
$('cancel-code').onclick=()=>{
  const id=studioJob;studioJob=null;$('cancel-code').hidden=true;
  if(id)jsonPost('/api/discard',{id}).catch(()=>{});
  resetOutput();output('Stopped. No changes applied.');
};
$('reject-code').onclick=()=>{resetOutput();logStudio('Rejected proposal');};
$('accept-code').onclick=()=>{
  if(!proposal||proposal.f!==selectedFile||proposal.original!==selectedFile.text)return output('The file changed. Request a fresh suggestion.');
  const {f,text,tests}=proposal;
  if(tests){
    if(files.length>=100)return output('Remove a file before accepting a new test.');
    const name=f.name.replace(/[^/]+$/,n=>'test_'+n);
    openSnippet(name,text);
  }else{
    f.previous=f.text;f.text=text;f.error='';selectFile(f);
  }
  logStudio('Accepted working copy · '+selectedFile.name);
};

// Parse in an inert template. Only reconstructed elements enter the script-disabled frame.
function webPreview(file){
  const template=document.createElement('template');template.innerHTML=file.text;
  const root=template.content;
  const resolve=ref=>{
    const parts=file.name.split('/').slice(0,-1);
    for(const part of ref.split('/')){
      if(part==='..')parts.pop();else if(part&&part!=='.')parts.push(part);
    }
    const match=files.find(f=>f.name===parts.join('/'));
    if(!match)throw Error('Missing local asset: '+ref);
    return match.text;
  };
  const css=[],scripts=[];
  for(const node of root.querySelectorAll('style,link[rel="stylesheet"],script')){
    if(node.localName==='script')scripts.push(node.hasAttribute('src')?resolve(node.getAttribute('src')):node.textContent);
    else css.push(node.localName==='style'?node.textContent:resolve(node.getAttribute('href')));
  }
  const allowed=new Set('div span article section main aside header footer nav button p pre code h1 h2 h3 h4 h5 h6 b strong small i em blockquote ul ol li br hr table thead tbody tr th td label input textarea details summary a figure figcaption'.split(' '));
  for(const node of root.querySelectorAll('*')){
    if(node.namespaceURI!=='http://www.w3.org/1999/xhtml'||!allowed.has(node.localName)){node.remove();continue;}
    for(const attr of [...node.attributes])if(!['class','id','title','placeholder','value','disabled'].includes(attr.name))node.removeAttributeNode(attr);
  }
  return {root,css:css.join('\n'),script:scripts.join('\n;\n')};
}
async function simulateScripts(root,script){
  if(!script.trim())return '';
  const nodes=[...root.querySelectorAll('*')];
  const values=nodes.map(n=>({id:n.id,tag:n.localName,classes:[...n.classList],textContent:n.textContent,style:{}}));
  const source='const elements='+JSON.stringify(values)+';\n'+
    'const document={getElementById:id=>elements.find(n=>n.id===id)||null,querySelector:q=>elements.find(n=>q[0]==="#"?n.id===q.slice(1):q[0]==="."?n.classes.includes(q.slice(1)):n.tag===q)||null};\n'+
    'const before=elements.map(n=>n.textContent);\n'+script+'\n;console.log("__ATLAS_DOM__"+JSON.stringify(elements.map((n,i)=>[before[i]===n.textContent?null:String(n.textContent),n.style])));';
  const result=await studioCall({operation:'run',language:'javascript',source});
  if(!result.ok||result.truncated)throw Error(result.output||'JavaScript preview failed.');
  const marker=result.output.lastIndexOf('__ATLAS_DOM__');
  if(marker<0)throw Error('No DOM updates returned.');
  const updates=JSON.parse(result.output.slice(marker+13));
  updates.forEach(([text,style],i)=>{
    if(text!==null)nodes[i].textContent=text;
    for(const [key,value] of Object.entries(style)){
      if(['color','backgroundColor','fontSize','display','padding','margin','textAlign'].includes(key))nodes[i].style[key]=String(value);
    }
  });
  return result.output.slice(0,marker);
}
$('preview-code').onclick=async()=>{
  resetOutput();const version=studioVersion;
  try{
    const file=selectedFile.lang==='html'?selectedFile:files.find(f=>f.lang==='html');
    if(!file)throw Error('Open an HTML file to preview.');
    const {root,css,script}=webPreview(file);
    const logs=await simulateScripts(root,script);
    if(version!==studioVersion)return;
    const frame=$('preview');
    frame.onload=()=>{
      if(version!==studioVersion||!frame.hasAttribute('srcdoc'))return;
      const doc=frame.contentDocument;
      if(!doc?.body)return;
      doc.body.replaceChildren(doc.importNode(root,true));
      const sheet=new frame.contentWindow.CSSStyleSheet();
      sheet.replaceSync(css);doc.adoptedStyleSheets=[sheet];
    };
    frame.srcdoc='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; base-uri \'none\'; form-action \'none\'"><body></body>';
    frame.hidden=false;logStudio('Preview '+file.name);output(logs||'Preview ready.');
    frame.scrollIntoView({block:'nearest'});
  }catch(e){if(version===studioVersion)output(e.message);}
};

// Assemble sibling modules in memory. The interpreter still receives a single isolated source.
function projectSource(active){
  const dir=f=>f.name.slice(0,f.name.lastIndexOf('/')+1);
  const modules=Object.create(null);
  for(const f of files){
    if(f===active||!f.checked||f.lang!==active.lang||dir(f)!==dir(active))continue;
    const name=f.name.slice(dir(f).length);
    if(!/^[A-Za-z_][A-Za-z0-9_]*\.(py|js)$/.test(name))throw Error('Use simple sibling module names such as helper.py or helper.js.');
    if(Object.hasOwn(modules,name))throw Error('Duplicate module: '+name);
    modules[name]=f.text;
  }
  if(!Object.keys(modules).length)throw Error('Check at least one other Python or JavaScript file in this folder.');
  logStudio('Included: '+Object.keys(modules).join(', '));
  if(active.lang==='python')return [
    'import sys, importlib.util',
    '_atlas_files = '+JSON.stringify(modules),
    'class _AtlasLoader:',
    '    def find_spec(self, fullname, path, target=None):',
    '        if fullname + ".py" in _atlas_files:',
    '            return importlib.util.spec_from_loader(fullname, self)',
    '    def create_module(self, spec): return None',
    '    def exec_module(self, module):',
    '        name = module.__name__ + ".py"',
    '        exec(compile(_atlas_files[name], name, "exec"), module.__dict__)',
    'sys.meta_path.append(_AtlasLoader())',
    'exec(compile('+JSON.stringify(active.text)+', '+JSON.stringify(active.name)+', "exec"))'
  ].join('\n');
  if(active.lang!=='javascript')throw Error('Run project supports Python and JavaScript.');
  return [
    'const atlasFiles='+JSON.stringify(modules)+', atlasCache=Object.create(null);',
    'function require(path){',
    '  const name=path.replace(/^\\.\\//,"")+(path.endsWith(".js")?"":".js");',
    '  if(!Object.prototype.hasOwnProperty.call(atlasFiles,name))throw Error("Missing checked file: "+name);',
    '  if(!atlasCache[name]){const mod=atlasCache[name]={exports:{}};',
    '  new Function("module","exports","require",atlasFiles[name])(mod,mod.exports,require);}',
    '  return atlasCache[name].exports;',
    '}',active.text
  ].join('\n');
}
