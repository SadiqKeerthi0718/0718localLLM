'use strict';
const VAULT_FLAG='atlas.vault.enabled', VAULT_ITERATIONS=600000;
let vaultConfig=null,vaultKey=null,vaultAux=Object.create(null),vaultPending=Promise.resolve();
let releaseVaultSession=null, vaultImportFile=null, lastVaultActivity=Date.now();
const sensitiveKey=key=>key==='atlas.queue.v1'||key==='atlas.projects'||key==='atlas.scopes'||key==='atlas.scope'||key==='atlas.notes'||key.startsWith('atlas.draft.')||key.startsWith('atlas.notes.')||key.startsWith('atlas.note.expiry.');
const vaultEnabled=()=>!!vaultConfig||localStorage.getItem(VAULT_FLAG)!==null;
const vaultLocked=()=>vaultEnabled()&&!vaultKey;
window.vaultLocked=vaultLocked;
function bytes64(bytes){
  let text='';const array=new Uint8Array(bytes);
  for(let i=0;i<array.length;i+=8192)text+=String.fromCharCode(...array.subarray(i,i+8192));
  return btoa(text);
}
function from64(text){return Uint8Array.from(atob(text),c=>c.charCodeAt(0));}
function validEnvelope(value){
  try{return value&&typeof value.iv==='string'&&typeof value.cipher==='string'&&from64(value.iv).length===12&&from64(value.cipher).length>=16;}
  catch{return false;}
}
function validateConfig(config){
  if(!config||!(/^[a-f0-9]{32}$/).test(config.id)||config.iterations!==VAULT_ITERATIONS||!validEnvelope(config.check)||from64(config.salt).length!==16)throw Error('Invalid vault backup metadata.');
}
async function deriveVaultKey(password,salt){
  const material=await crypto.subtle.importKey('raw',new TextEncoder().encode(password),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:VAULT_ITERATIONS,hash:'SHA-256'},material,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}
async function vaultSeal(value,context,key=vaultKey){
  if(!key)throw Error('Unlock ATLAS first.');
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const cipher=await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:new TextEncoder().encode(context)},key,new TextEncoder().encode(JSON.stringify(value)));
  return {iv:bytes64(iv),cipher:bytes64(cipher)};
}
async function vaultOpen(value,context,key=vaultKey){
  if(!key||!validEnvelope(value))throw Error('Encrypted data is unavailable.');
  const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:from64(value.iv),additionalData:new TextEncoder().encode(context)},key,from64(value.cipher));
  return JSON.parse(new TextDecoder().decode(plain));
}
async function privacyStore(method,value){
  const db=await chatDB;
  return new Promise((resolve,reject)=>{
    const tx=db.transaction('privacy',method==='get'?'readonly':'readwrite'),req=tx.objectStore('privacy')[method](value);
    tx.oncomplete=()=>resolve(req.result);tx.onabort=()=>reject(tx.error);
  });
}
function plaintextAux(){
  const result=Object.create(null);
  for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(sensitiveKey(k))result[k]=localStorage.getItem(k);}
  return result;
}
function purgePlainAux(){for(const key of Object.keys(plaintextAux()))localStorage.removeItem(key);}
function persistAux(){
  if(!vaultKey)return;
  const snapshot={...vaultAux},key=vaultKey;
  vaultPending=vaultPending.catch(()=>{}).then(async()=>{
    await privacyStore('put',{id:'aux',value:await vaultSeal(snapshot,'aux',key)});
  });
  vaultPending.catch(()=>{if(window.notice)notice('Encrypted workspace changes could not be saved. Check local storage.');});
}
function vaultFlush(){return vaultPending;}
const atlasStorage={
  getItem(key){
    if(!sensitiveKey(key)||!vaultEnabled())return localStorage.getItem(key);
    return vaultKey&&Object.hasOwn(vaultAux,key)?vaultAux[key]:null;
  },
  setItem(key,value){
    if(!sensitiveKey(key)||!vaultEnabled())return localStorage.setItem(key,value);
    if(!vaultKey)throw Error('Unlock ATLAS first.');
    vaultAux[key]=String(value);persistAux();
  },
  removeItem(key){
    if(!sensitiveKey(key)||!vaultEnabled())return localStorage.removeItem(key);
    if(!vaultKey)throw Error('Unlock ATLAS first.');
    delete vaultAux[key];persistAux();
  }
};
async function acquireVaultSession(){
  if(releaseVaultSession)return true;
  return new Promise((resolve,reject)=>{
    navigator.locks.request('atlas-vault-session',{ifAvailable:true},lock=>{
      if(!lock){resolve(false);return;}
      return new Promise(done=>{releaseVaultSession=()=>{releaseVaultSession=null;done();};resolve(true);});
    }).catch(reject);
  });
}
async function initializeVault(){
  const record=await privacyStore('get','config');
  vaultConfig=record?.value||null;
  if(vaultConfig){localStorage.setItem(VAULT_FLAG,'1');purgePlainAux();}
  else if(localStorage.getItem(VAULT_FLAG)==='migrating'){
    await navigator.locks.request('atlas-vault-storage',{ifAvailable:true},async lock=>{
      if(!lock)return;
      const current=await privacyStore('get','config');
      if(current){vaultConfig=current.value;localStorage.setItem(VAULT_FLAG,'1');purgePlainAux();}
      else localStorage.removeItem(VAULT_FLAG);
    });
  }
}
const vaultReady=initializeVault();
vaultReady.then(()=>documentReady).then(()=>{if(vaultLocked())showVaultLock();}).catch(()=>notice('Vault storage could not be opened.'));
window.vaultHistory=async(method,value)=>{
  await vaultReady;
  return navigator.locks.request('atlas-vault-storage',async()=>{
    if(vaultLocked()){
      if(method==='getAll')return [];
      if(method==='get')return undefined;
      throw Error('Unlock ATLAS first.');
    }
    if(!vaultEnabled())return historyRaw(method,value);
    if(method==='put')return historyRaw('put',{id:value.id,sealed:await vaultSeal(value,'chat:'+value.id)});
    if(method==='delete')return historyRaw(method,value);
    const raw=await historyRaw(method,value);
    const open=record=>record?vaultOpen(record.sealed,'chat:'+record.id):undefined;
    return method==='getAll'?Promise.all(raw.map(open)):open(raw);
  });
};
async function commitVault(config,chats,aux){
  const db=await chatDB;
  return new Promise((resolve,reject)=>{
    const tx=db.transaction(['chats','privacy'],'readwrite');
    const store=tx.objectStore('chats');store.clear();
    for(const chat of chats)store.put(chat);
    tx.objectStore('privacy').put({id:'config',value:config});
    tx.objectStore('privacy').put({id:'aux',value:aux});
    tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error);
  });
}
function privacyText(text){$('vault-status').textContent=text;}
function updateVaultPanel(){
  $('vault-setup').hidden=vaultEnabled();$('vault-enabled').hidden=!vaultEnabled();
  privacyText(vaultEnabled()?'Encryption enabled. Your passphrase is held only for this unlocked session.':'Encryption is off. Enable a vault to protect saved browser conversation data.');
  $('vault-timer').value=localStorage.getItem('atlas.vault.timer')||'15';
}
function showVaultLock(){
  for(const dialog of document.querySelectorAll('dialog[open]'))if(dialog.id!=='vault-unlock')dialog.close();
  document.body.classList.add('vault-locked');
  if(!$('vault-unlock').open)$('vault-unlock').showModal();
  $('vault-unlock-password').value='';$('vault-unlock-password').focus();
}
function hideVaultLock(){
  document.body.classList.remove('vault-locked');$('vault-unlock').close();
  lastVaultActivity=Date.now();showChats().catch(historyError);restoreDraft();drawQueue();pump();
  $('question').focus();
}
async function enableVault(){
  const password=$('vault-password').value;
  if(password.length<12||password!==$('vault-confirm').value)throw Error('Use at least 12 characters and matching passphrases.');
  if(queueItems().length||state.busy||state.hasImages)throw Error('Finish queued work and remove pending images before enabling encryption.');
  if(!await acquireVaultSession())throw Error('ATLAS is unlocked in another tab.');
  try{
    await navigator.locks.request('atlas-change',async()=>{
    if(queueItems().length||state.busy||state.hasImages)throw Error('Finish queued work before enabling encryption.');
    await visionStore('clear');
    await navigator.locks.request('atlas-vault-storage',async()=>{
      const existing=await privacyStore('get','config');
      if(existing)throw Error('A vault is already enabled.');
      localStorage.setItem(VAULT_FLAG,'migrating');
      const raw=await historyRaw('getAll'),aux=plaintextAux();
      const salt=crypto.getRandomValues(new Uint8Array(16)),key=await deriveVaultKey(password,salt);
      const config={id:uid(),salt:bytes64(salt),iterations:VAULT_ITERATIONS,check:await vaultSeal('atlas-unlock','check',key)};
      const records=[];
      for(const chat of raw)records.push({id:chat.id,sealed:await vaultSeal(chat,'chat:'+chat.id,key)});
      await commitVault(config,records,await vaultSeal(aux,'aux',key));
      vaultConfig=config;vaultKey=key;vaultAux=aux;
      localStorage.setItem(VAULT_FLAG,'1');purgePlainAux();
    });
    });
    $('vault-password').value='';$('vault-confirm').value='';updateVaultPanel();
    saveVaultBackup().catch(e=>privacyText('Vault enabled. Automatic local backup pending: '+e.message));
  }catch(error){
    if(!vaultConfig){localStorage.removeItem(VAULT_FLAG);releaseVaultSession?.();}throw error;
  }
}
async function unlockVault(password){
  if(!await acquireVaultSession())throw Error('This vault is unlocked in another ATLAS window. Lock it there first.');
  try{
    const record=await privacyStore('get','config');
    if(!record)throw Error('Vault setup is still in progress.');
    const config=record.value;validateConfig(config);
    const key=await deriveVaultKey(password,from64(config.salt));
    if(await vaultOpen(config.check,'check',key)!=='atlas-unlock')throw Error('Invalid passphrase.');
    const aux=await privacyStore('get','aux');
    const data=await vaultOpen(aux?.value,'aux',key);
    if(!data||typeof data!=='object'||Array.isArray(data))throw Error('Vault data is invalid.');
    vaultConfig=config;vaultKey=key;vaultAux=data;
    localStorage.setItem(VAULT_FLAG,'1');purgePlainAux();hideVaultLock();updateVaultPanel();
  }catch(error){
    releaseVaultSession?.();
    throw Error(error.name==='OperationError'?'Incorrect passphrase or damaged vault.':error.message);
  }
}
async function lockVault(){
  if(!vaultKey){if(vaultEnabled())showVaultLock();else toolPage('privacy');return;}
  if(queueItems().length||state.busy||state.loadingImages||(typeof studioJob!=='undefined'&&studioJob)||(typeof privateJob!=='undefined'&&privateJob))throw Error('Finish or cancel queued requests before locking.');
  await vaultFlush();
  stopVoice();clearVision();closeReader();
  if(window.clearWorkbench)clearWorkbench();
  activeChat=null;state.folder='';state.selected.clear();
  $('conversation').replaceChildren(welcome.cloneNode(true));$('chats').replaceChildren();
  for(const id of ['question','notes','memory-query','learn-question','learn-answer','output-text','output-title','private-question'])$(id).value='';
  $('memory-results').replaceChildren();$('memory-summary').textContent='';$('recap').textContent='';
  vaultAux=Object.create(null);vaultKey=null;releaseVaultSession?.();showVaultLock();
}
async function vaultPackage(){
  if(!vaultKey)throw Error('Unlock the vault first.');
  await vaultFlush();
  return {format:'atlas-vault-v1',config:vaultConfig,chats:await historyRaw('getAll'),aux:(await privacyStore('get','aux')).value};
}
async function saveVaultBackup(){
  const packageData=await vaultPackage();
  const result=await jsonPost('/api/vault-backup',packageData);
  localStorage.setItem('atlas.vault.backupAt',String(Date.now()));
  privacyText('Encrypted local backup saved · '+new Date(result.created).toLocaleString());
  return result;
}
async function restoreVault(){
  if(!vaultImportFile||vaultEnabled())throw Error('Restore into a browser profile without a vault.');
  if(vaultImportFile.size>32*1024**2)throw Error('Vault backup exceeds 32 MB.');
  if((await historyRaw('getAll')).length||Object.keys(plaintextAux()).some(k=>plaintextAux()[k]&&!['[]','{}',''].includes(plaintextAux()[k])))throw Error('Restore into an empty browser profile to preserve existing data.');
  const data=JSON.parse(await vaultImportFile.text());
  if(data.format!=='atlas-vault-v1'||!Array.isArray(data.chats)||!validEnvelope(data.aux))throw Error('Invalid encrypted backup.');
  validateConfig(data.config);
  const key=await deriveVaultKey($('vault-password').value,from64(data.config.salt));
  if(await vaultOpen(data.config.check,'check',key)!=='atlas-unlock')throw Error('Incorrect passphrase.');
  const seen=new Set();
  for(const record of data.chats){
    if(!record||typeof record.id!=='string'||seen.has(record.id)||!validEnvelope(record.sealed))throw Error('Invalid encrypted conversation.');
    const chat=await vaultOpen(record.sealed,'chat:'+record.id,key);
    if(chat.id!==record.id||!Array.isArray(chat.entries))throw Error('Invalid saved chat.');
    seen.add(record.id);
  }
  const aux=await vaultOpen(data.aux,'aux',key);
  if(!aux||Array.isArray(aux)||typeof aux!=='object'||Object.keys(aux).some(k=>!sensitiveKey(k)||typeof aux[k]!=='string'))throw Error('Invalid vault settings.');
  // Pending requests are deliberately not replayed after restoring a backup.
  delete aux['atlas.queue.v1'];
  if(!await acquireVaultSession())throw Error('ATLAS is unlocked elsewhere.');
  try{
    await navigator.locks.request('atlas-vault-storage',async()=>{
      if(await privacyStore('get','config'))throw Error('A vault already exists.');
      localStorage.setItem(VAULT_FLAG,'migrating');
      await commitVault(data.config,data.chats,await vaultSeal(aux,'aux',key));
      vaultConfig=data.config;vaultKey=key;vaultAux=aux;localStorage.setItem(VAULT_FLAG,'1');purgePlainAux();
    });
    $('vault-password').value='';$('vault-confirm').value='';vaultImportFile=null;$('vault-restore').disabled=true;
    updateVaultPanel();showChats().catch(historyError);privacyText('Encrypted conversations restored. Pending jobs were not replayed.');
  }catch(error){if(!vaultConfig)localStorage.removeItem(VAULT_FLAG);releaseVaultSession?.();throw error;}
}
$('vault-enable').onclick=async()=>{ $('vault-enable').disabled=true;try{await enableVault();}catch(e){privacyText(e.message);}finally{$('vault-enable').disabled=false;} };
$('vault-lock').onclick=()=>lockVault().catch(e=>privacyText(e.message));
$('vault-unlock').addEventListener('cancel',e=>e.preventDefault());
$('vault-unlock-form').onsubmit=async e=>{
  e.preventDefault();const button=$('vault-unlock-button');button.disabled=true;
  $('vault-unlock-status').textContent='Unlocking…';
  try{await unlockVault($('vault-unlock-password').value);$('vault-unlock-password').value='';$('vault-unlock-status').textContent='';}
  catch(error){$('vault-unlock-status').textContent=error.message;}
  finally{button.disabled=false;}
};
$('vault-export').onclick=async()=>{try{downloadText('ATLAS-encrypted-vault.json',JSON.stringify(await vaultPackage()));}catch(e){privacyText(e.message);}};
$('vault-backup-now').onclick=()=>saveVaultBackup().catch(e=>privacyText(e.message));
$('vault-import').onchange=()=>{vaultImportFile=$('vault-import').files[0];$('vault-restore').disabled=!vaultImportFile;};
$('vault-restore').onclick=()=>restoreVault().catch(e=>privacyText(e.name==='OperationError'?'Incorrect passphrase or damaged backup.':e.message));
$('vault-timer').onchange=()=>localStorage.setItem('atlas.vault.timer',$('vault-timer').value);
for(const type of ['pointerdown','keydown','input'])window.addEventListener(type,()=>{lastVaultActivity=Date.now();},{passive:true});
setInterval(()=>{
  if(!vaultKey)return;
  const minutes=Number(localStorage.getItem('atlas.vault.timer')||15);
  if(minutes&&Date.now()-lastVaultActivity>=minutes*60000&&!queueItems().length&&!state.busy)lockVault().catch(()=>{});
  else if(Date.now()-Number(localStorage.getItem('atlas.vault.backupAt')||0)>=86400000)saveVaultBackup().catch(()=>{});
},30000);
window.addEventListener('storage',event=>{
  if(event.key===VAULT_FLAG&&event.newValue&&!vaultKey)documentReady.then(showVaultLock);
});

const permissionLabels={web:'Public web research',computer:'Computer assistant',launch:'App launches and message handoffs',code:'Isolated code execution',training:'Training and model downloads',voice:'Microphone transcription'};
async function loadPrivacy(){
  await vaultReady;updateVaultPanel();
  try{
    const state=await api('/api/privacy'),box=$('privacy-permissions');box.replaceChildren();
    for(const [name,label] of Object.entries(permissionLabels)){
      const row=el('label'),check=el('input');check.type='checkbox';check.checked=state.permissions[name];check.dataset.permission=name;row.append(check,' '+label);box.append(row);
    }
    await loadMaintenance();
  }catch(error){privacyText(error.message);}
}
$('open-privacy').onclick=()=>{stopVoice();toolPage('privacy');};
$('save-permissions').onclick=async()=>{
  const permissions=Object.fromEntries([...document.querySelectorAll('[data-permission]')].map(input=>[input.dataset.permission,input.checked]));
  try{
    await api('/api/privacy',{method:'POST',headers:{'Content-Type':'application/json','X-Atlas-Privacy':'1'},body:JSON.stringify({permissions})});privacyText('Tool permissions saved.');
  }catch(error){privacyText(error.message);}
};
async function loadMaintenance(){
  const data=await api('/api/maintenance'),box=$('maintenance-list');box.replaceChildren();
  if(data.integrity){
    box.append(el('p','Last integrity check: '+new Date(data.integrity.checked_at).toLocaleString()));
    for(const [name,value]of Object.entries(data.integrity.databases))box.append(el('p',name+' · '+value));
  }
  box.append(el('h3','Workspace snapshots'));
  if(data.backup_directory)box.append(el('p','Local backup directory: '+data.backup_directory,'small'));
  for(const snapshot of data.snapshots){
    const row=el('div',undefined,'maintenance-row');row.append(el('span',new Date(snapshot.created).toLocaleString()+' · '+(snapshot.bytes/1048576).toFixed(1)+' MiB'),
      action('Verify',()=>maintenanceJob('verify',snapshot.id)));box.append(row);
  }
  if(!data.snapshots.length)box.append(el('p','No workspace snapshots yet.'));
  box.append(el('h3','Encrypted vault backups'));
  for(const backup of data.encrypted_vaults){
    const link=el('a','Download '+new Date(backup.created).toLocaleString());link.href='/api/vault-backup/'+backup.id;link.download='ATLAS-encrypted-vault.json';box.append(link,el('br'));
  }
  if(data.last_error)$('maintenance-status').textContent=data.last_error;
}
async function maintenanceJob(op,id){
  $('maintenance-status').textContent='Working locally…';
  try{
    const response=await jsonPost('/api/maintenance',{op,id});
    const result=response.job_id?await poll(response.job_id):response;
    $('maintenance-status').textContent=op==='verify'?(result.verified?'Backup verified.':'Backup verification failed.'):op==='backup'?'Workspace snapshot created.':'Database integrity check complete.';
    await loadMaintenance();
  }catch(error){$('maintenance-status').textContent=error.message;}
}
$('integrity-check').onclick=()=>maintenanceJob('check');
$('workspace-backup').onclick=()=>maintenanceJob('backup');
$('maintenance-refresh').onclick=()=>loadMaintenance().catch(e=>$('maintenance-status').textContent=e.message);
