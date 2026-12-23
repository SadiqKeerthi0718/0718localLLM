'use strict';
const attachedImages=[];
let visionEpoch=0;
let cameraStream=null;
const imageDefaults={
  analyze:'Describe what is visible in each image.',
  ocr:'Extract the visible text.',
  notes:'Transcribe my handwritten notes and flag uncertain words.',
  chart:'Explain the trends, labels and relationships in this chart or diagram.',
  code:'Identify the error in this screenshot and suggest a fix.',
  math:'Read the problem and solve it step by step.',
  compare:'Compare these images and explain the main differences.'
};
// Keep large payloads separate from localStorage and from permanent chat history.
async function visionStore(operation,key,images){
  if(operation==='put'&&vaultEnabled())images={sealed:await vaultSeal(images,'image:'+key)};
  const result=await new Promise((resolve,reject)=>{
    const request=indexedDB.open('atlas-pending-images',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('pending');
    request.onerror=()=>reject(request.error);
    request.onsuccess=()=>{
      const db=request.result;
      const tx=db.transaction('pending',operation==='get'?'readonly':'readwrite');
      const store=tx.objectStore('pending');
      const r=operation==='put'?store.put(images,key):operation==='clear'?store.clear():store[operation](key);
      tx.oncomplete=()=>{db.close();resolve(r.result);};
      tx.onabort=()=>{db.close();reject(tx.error);};
    };
  });
  return operation==='get'&&result?.sealed?await vaultOpen(result.sealed,'image:'+key):result;
}
function syncVision(){
  const active=!!state.hasImages;
  $('vision-tray').hidden=!active;
  $('attach-image').disabled=state.busy||state.loadingImages||attachedImages.length>=3;
  $('question').required=!active;
  if(active){
    $('depth').hidden=true;
    $('question').placeholder=imageDefaults[$('vision-mode').value];
    $('selection-hint').textContent='ATLAS Vision · '+attachedImages.length+' attached';
    $('send').disabled=state.busy||state.loadingImages;
    $('model').disabled=$('vision-mode').value==='ocr'||state.busy;
  }else if(state.loadingImages)$('send').disabled=true;
}
function drawVision(){
  const tray=$('vision-images');tray.replaceChildren();
  attachedImages.forEach((entry,i)=>{
    const tile=el('div'),image=el('img');
    image.src='data:image/jpeg;base64,'+entry.data;image.alt=entry.name;
    tile.append(image,el('small','Image '+(i+1)),action('×',()=>{
      if(state.loadingImages)return;
      attachedImages.splice(i,1);drawVision();
    },'Remove image '+(i+1)));
    tray.append(tile);
  });
  state.hasImages=!!attachedImages.length;sync();
}
function clearVision(){
  visionEpoch++;attachedImages.length=0;state.loadingImages=false;
  $('vision-mode').value='analyze';drawVision();
}
function closeCamera(){
  if(cameraStream){cameraStream.getTracks().forEach(track=>track.stop());cameraStream=null;}
  const dialog=$('camera-dialog');if(dialog?.open)dialog.close();$('camera-video').srcObject=null;
}
async function openCamera(){
  if(attachedImages.length>=3)return notice('Remove an image before taking another photo.');
  if(!navigator.mediaDevices?.getUserMedia)return notice('Camera access is unavailable in this browser.');
  try{
    cameraStream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:720}},audio:false});
    $('camera-video').srcObject=cameraStream;$('camera-status').textContent='Position the subject, then take a photo.';$('camera-dialog').showModal();
  }catch(error){closeCamera();notice(error.name==='NotAllowedError'?'Camera permission was denied. Enable it in browser settings and try again.':'Unable to start the camera.');}
}
async function captureCamera(){
  const video=$('camera-video');if(!cameraStream||!video.videoWidth)return notice('The camera is not ready yet.');
  const canvas=$('camera-canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;canvas.getContext('2d').drawImage(video,0,0);
  canvas.toBlob(async blob=>{if(blob){closeCamera();await attachVision([new File([blob],'camera-photo.jpg',{type:'image/jpeg',lastModified:Date.now()})]);}},'image/jpeg',.9);
}
async function normalizeImage(file){
  if(!['image/png','image/jpeg','image/webp'].includes(file.type)||!file.size||file.size>12*1024*1024)
    throw Error('Use PNG, JPEG or WebP up to 12 MB each.');
  const img=new Image();
  img.src=await new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(reader.error);
    reader.readAsDataURL(file);
  });
  try{
    await img.decode();
    if(!img.naturalWidth||img.naturalWidth*img.naturalHeight>40000000)throw Error('Crop this image below 40 megapixels.');
    const canvas=document.createElement('canvas');
    const scale=Math.min(1,2048/Math.max(img.naturalWidth,img.naturalHeight));
    canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
    canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
    const ctx=canvas.getContext('2d');
    ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(img,0,0,canvas.width,canvas.height);
    for(const quality of [.92,.8,.65,.45]){
      const data=canvas.toDataURL('image/jpeg',quality).split(',')[1];
      if(data&&data.length<=1600000)return {name:file.name,data};
    }
    throw Error('Crop this image to reduce its size.');
  }finally{img.removeAttribute('src');}
}
async function attachVision(files){
  if(!files.length||state.loadingImages||state.busy)return;
  if(files.length+attachedImages.length>3)return notice('Attach at most three images per question.');
  const epoch=visionEpoch;
  state.loadingImages=true;sync();stopVoice();notice();
  try{
    const added=[];
    for(const file of files)added.push(await normalizeImage(file));
    if(epoch!==visionEpoch)return;
    attachedImages.push(...added);$('task').value='general';
    $('question').focus();
  }catch(e){notice(e.name==='EncodingError'?'Could not read this image. Choose another file.':e.message);}
  finally{if(epoch===visionEpoch){state.loadingImages=false;drawVision();}}
}
async function submitVision(question){
  if(state.loadingImages||state.busy||!attachedImages.length)return;
  const mode=$('vision-mode').value,model=$('model').value||'atlas-auto';
  if(!general())return notice('Choose General chat or remove the attached images.');
  if(mode==='compare'&&attachedImages.length<2)return notice('Attach another image to compare.');
  if(mode!=='ocr'&&model==='atlas-personal')return notice('Select ATLAS Auto or a Qwen model for Vision.');
  const imageKey=uid(),epoch=visionEpoch;
  state.loadingImages=true;sync();
  try{
    await visionStore('put',imageKey,attachedImages.map(i=>i.data));
    if(epoch!==visionEpoch){await visionStore('delete',imageKey);return;}
    const ok=await enqueue({task:'general',model,question:question||imageDefaults[mode],imageKey,vision_mode:mode,document_ids:[]});
    if(!ok)await visionStore('delete',imageKey);
    else if(epoch===visionEpoch)clearVision();
  }catch(e){notice('Image queue unavailable. Check free browser storage and try again.');}
  finally{if(epoch===visionEpoch){state.loadingImages=false;sync();}}
}
function renderVision(container,result){
  for(const warning of result.vision_warnings||[])container.append(el('p',warning,'notice'));
  for(const item of result.vision){
    const details=el('details',undefined,'image-evidence');
    details.append(el('summary','Image '+item.image+' · extracted evidence'));
    for(const [label,text] of [['Recognized text',item.text],['Moondream description',item.description]]){
      if(text)details.append(el('strong',label),copyControl(text,'Copy'),el('pre',text));
    }
    if(!item.text&&!item.description)details.append(el('p','No readable content.'));
    container.append(details);
  }
}
$('attach-image').onclick=()=>$('vision-files').click();
$('open-camera').onclick=()=>openCamera();$('capture-camera').onclick=()=>captureCamera();$('close-camera').onclick=()=>closeCamera();
$('camera-dialog').addEventListener('cancel',closeCamera);$('camera-dialog').addEventListener('close',()=>{if(cameraStream)closeCamera();});
$('vision-files').onchange=e=>{const files=[...e.target.files];e.target.value='';attachVision(files);};
$('vision-mode').onchange=sync;
$('question').addEventListener('paste',e=>{
  const files=[...e.clipboardData.files].filter(f=>f.type.startsWith('image/'));
  if(files.length){e.preventDefault();attachVision(files);}
});
const composer=document.querySelector('.composer-area');
composer.addEventListener('dragover',e=>{if(e.dataTransfer.types.includes('Files'))e.preventDefault();});
composer.addEventListener('drop',e=>{
  if(e.dataTransfer.files.length){
    e.preventDefault();const files=[...e.dataTransfer.files];
    if(files.length===1&&files[0].name.toLowerCase().endsWith('.pdf')){
      if(state.indexing||state.busy)return notice('Wait for the current upload to finish.');
      const transfer=new DataTransfer();transfer.items.add(files[0]);$('file').files=transfer.files;
      $('file').dispatchEvent(new Event('change'));return;
    }
    attachVision(files);
  }
});
