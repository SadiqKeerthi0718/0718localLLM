'use strict';
let selectedComputerFile=null, fileSearchRoot='', moveToken=null;
const computerStatus=message=>$('computer-status').textContent=message;
const computerAction=data=>api('/api/computer',{method:'POST',headers:{'Content-Type':'application/json','X-Atlas-Action':'1'},body:JSON.stringify(data)});
$('open-computer').onclick=()=>{stopVoice();toolPage('computer');};
function clearMove(){
  moveToken=null;
  $('computer-move').replaceChildren();
}
function resetFile(){
  selectedComputerFile=null;fileSearchRoot='';$('computer-selected').textContent='';
  $('computer-preview').disabled=true;clearMove();
}
$('computer-root').oninput=resetFile;
$('computer-folder').oninput=clearMove;
$('computer-search').onclick=async()=>{
  resetFile();$('computer-files').replaceChildren();$('computer-search').disabled=true;
  $('computer-search-status').textContent='Searching filenames…';
  try{
    const report=await computerAction({op:'search',root:$('computer-root').value,query:$('computer-query').value});
    fileSearchRoot=report.root;
    $('computer-search-status').textContent=report.matches.length+' matches · '+report.scanned+' entries scanned'+(report.limited?' · search limit reached':'');
    for(const file of report.matches){
      const row=el('div',undefined,'computer-file');
      row.append(el('span',file.path),action('Select',()=>{
        selectedComputerFile=file.path;
        $('computer-selected').textContent='Selected: '+file.path;
        $('computer-preview').disabled=false;clearMove();
      }));$('computer-files').append(row);
    }
  }catch(error){$('computer-search-status').textContent=error.message;}
  finally{$('computer-search').disabled=false;}
};
$('computer-preview').onclick=async()=>{
  clearMove();if(!selectedComputerFile)return;
  try{
    const preview=await computerAction({op:'move_preview',root:fileSearchRoot,source:selectedComputerFile,folder:$('computer-folder').value});
    moveToken=preview.token;
    const box=$('computer-move');
    box.append(el('p','From: '+preview.source),el('p','To: '+preview.destination));
    box.append(action('Approve move',async()=>{
      const token=moveToken;if(!token)return;
      moveToken=null;
      box.replaceChildren(el('p','Moving selected file…'));
      try{
        const result=await computerAction({op:'move_apply',token});
        computerStatus('Moved to '+result.destination);
        $('computer-search').click();
      }catch(error){computerStatus(error.message);clearMove();}
    }));
  }catch(error){computerStatus(error.message);}
};
function renderSchedule(state){
  const list=$('schedule-list');list.replaceChildren();
  const due=state.schedules.filter(x=>x.ready).length;
  $('open-computer').textContent='Computer assistant'+(due?' · '+due+' due':'');
  for(const item of state.schedules){
    const row=el('div',undefined,'computer-scheduled');
    row.append(el('strong',item.title),el('p',(item.ready?'Due · ':'Scheduled · ')+new Date(item.due).toLocaleString()));
    if(item.app&&item.ready)row.append(action('Open scheduled app',async()=>{
      const result=await jsonPost('/api/connections/launch',{app_id:item.app});
      computerStatus(result.notice);
    }));
    row.append(action(item.ready?'Dismiss':'Cancel schedule',async()=>renderSchedule(await computerAction({op:'dismiss',id:item.id}))));
    list.append(row);
  }
  $('native-create').disabled=!state.native_available;
}
async function loadComputer(){
  try{
    const state=await api('/api/computer');renderSchedule(state);
    const apps=await api('/api/connections'),select=$('schedule-app'),previous=select.value;
    select.replaceChildren(new Option('Reminder only',''));
    for(const app of apps.apps)if(app.launch_available)select.add(new Option(app.label,app.id));
    if([...select.options].some(o=>o.value===previous))select.value=previous;
  }catch(error){computerStatus(error.message);}
}
function isoDate(id){
  const value=$(id).value;
  if(!value||!Number.isFinite(new Date(value).getTime()))throw Error('Choose a valid date and time.');
  return new Date(value).toISOString();
}
$('schedule-add').onclick=async()=>{
  try{
    const state=await computerAction({op:'schedule',title:$('schedule-title').value,due:isoDate('schedule-due'),app:$('schedule-app').value});
    renderSchedule(state);$('schedule-title').value='';computerStatus('Scheduled locally.');
  }catch(error){computerStatus(error.message);}
};
$('native-kind').onchange=()=>$('native-end-label').hidden=$('native-kind').value!=='calendar';
$('native-create').onclick=async()=>{
  try{
    const data={op:'native',kind:$('native-kind').value,title:$('native-title').value,collection:$('native-collection').value,due:isoDate('native-due')};
    if(data.kind==='calendar')data.end=isoDate('native-end');
    if(!confirm('Create '+data.title+' in '+data.collection+' at '+new Date(data.due).toLocaleString()+'?'))return;
    $('native-create').disabled=true;
    computerStatus('Waiting for macOS…');
    await computerAction(data);computerStatus('macOS confirmed creation.');
  }catch(error){computerStatus(error.message);}
  finally{$('native-create').disabled=false;}
};
setInterval(()=>api('/api/computer').then(renderSchedule).catch(()=>{}),30000);
api('/api/computer').then(renderSchedule).catch(()=>{});
