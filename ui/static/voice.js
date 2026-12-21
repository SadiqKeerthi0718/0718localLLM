'use strict';
const voiceSettings=document.querySelector('.voice-settings');
const synth=window.speechSynthesis;
let capture=null,handsSession=null,voiceEpoch=0,listenTimer,followUntil=0,playback=null,transcribing=null;
const prefsVoice='atlas.voice.';
function voiceStatus(text){
  $('voice-status').textContent=$('mini-status').textContent=text;
  $('interrupt').textContent=$('mini-talk').textContent=playback?'Interrupt':transcribing?'Cancel':capture?'Finish':'Dictate';
  $('voice-orb').classList.toggle('active',!!(capture||playback||transcribing));
}
function localVoices(){
  return (synth?.getVoices()||[]).filter(v=>v.localService&&/^en(?:[-_]|$)/i.test(v.lang));
}
function listVoices(){
  const select=$('local-voice'),voices=localVoices();
  select.replaceChildren(...voices.map(v=>new Option(v.name+' · '+v.lang,v.voiceURI)));
  if(!voices.length)select.add(new Option('No local English voices',''));
  const saved=localStorage.getItem(prefsVoice+'local-voice');
  if(voices.some(v=>v.voiceURI===saved))select.value=saved;
}
listVoices();
synth?.addEventListener?.('voiceschanged',listVoices);
function wakeWords(text){
  return text.toLowerCase().match(/[a-z0-9]+/g)||[];
}
function wakePhrase(){
  const value=$('wake-phrase').value.trim();
  return /^[a-z ]{3,40}$/i.test(value)&&wakeWords(value).length>=2?value:'';
}
for(const id of ['local-voice','speech-rate','speech-pitch','voice-pause','wake-phrase']){
  const input=$(id),key=prefsVoice+id;
  if(id!=='local-voice'&&localStorage.getItem(key))input.value=localStorage.getItem(key);
  input.addEventListener('change',()=>{
    if(id==='wake-phrase'){
      stopVoice();
      if(!wakePhrase()){
        input.value=localStorage.getItem(key)||'Hey ATLAS';
        voiceStatus('Use at least two English words, up to 40 letters and spaces.');return;
      }
    }
    localStorage.setItem(key,input.value);
  });
}
function releaseCapture(c){
  if(!c)return;
  clearTimeout(c.timer);$('level').value=0;
  if(c.node)c.node.onaudioprocess=null;
  c.stream?.getTracks().forEach(t=>t.stop());
  c.node?.disconnect();c.source?.disconnect();c.ctx?.close().catch(()=>{});
  $('mic').setAttribute('aria-pressed','false');$('mic').setAttribute('aria-label','Start voice input');
}
function dropCapture(){
  const c=capture;capture=null;releaseCapture(c);
}
function cancelSpeech(){
  const old=playback;playback=null;
  if(capture?.monitor)dropCapture();
  synth?.cancel();old?.reset?.();
}
function stopVoice(){
  voiceEpoch++;clearTimeout(listenTimer);handsSession=null;followUntil=0;
  if(transcribing?.id)jsonPost('/api/cancel',{id:transcribing.id}).catch(()=>{});
  transcribing=null;dropCapture();cancelSpeech();
  $('hands').textContent=$('mini-hands').textContent='Start hands-free';
  $('hands').setAttribute('aria-pressed','false');voiceStatus('Microphone off');
}
function handsReady(){
  return general()&&state.online&&!state.busy&&!state.hasImages&&!state.loadingImages&&
    !$('question').value.trim()&&$('depth').value!=='research'&&!document.hidden;
}
function resumeHands(){
  clearTimeout(listenTimer);
  if(!handsSession||capture||playback||transcribing)return;
  listenTimer=setTimeout(()=>{
    if(!handsSession||capture||playback||transcribing)return;
    if(!handsReady()){stopVoice();return;}
    if(queueItems().length){resumeHands();return;}
    startCapture();
  },350);
}
function awaitFollowUp(){
  if(handsSession&&$('voice-follow').checked)followUntil=Date.now()+12000;
  resumeHands();
}
function playLocal(text,reset=null,reply=false){
  cancelSpeech();
  const voices=localVoices();
  const voice=voices.find(v=>v.voiceURI===$('local-voice').value)||voices[0];
  if(!voice||typeof SpeechSynthesisUtterance==='undefined'){
    reset?.();voiceStatus('No local English voice available. Check system speech settings.');
    if(reply)awaitFollowUp();return;
  }
  const clean=text.split('\n\nWiktionary contributors via Kaikki')[0]
    .replace(/\x60{3}[\s\S]*?(?:\x60{3}|$)/g,' Code block omitted. ')
    .replace(/\[S\d+\]|[*#\x60]/g,'').trim().slice(0,6000);
  const chunks=clean.match(/.{1,220}(?:\s+|$)|\S{1,220}/gs)||[];
  const token=playback={reset};
  function done(error){
    if(token!==playback)return;
    playback=null;if(capture?.monitor)dropCapture();reset?.();
    voiceStatus(error?'Speech unavailable. Your text reply is saved.':'Finished speaking.');
    if(reply)awaitFollowUp();
  }
  function next(){
    if(token!==playback)return;
    if(!chunks.length)return done(false);
    const u=new SpeechSynthesisUtterance(chunks.shift());
    u.voice=voice;u.lang=voice.lang;token.utterance=u;
    u.rate=Number($('speech-rate').value);u.pitch=Number($('speech-pitch').value);
    u.onend=next;u.onerror=()=>done(true);
    try{synth.speak(u);}catch{done(true);}
  }
  voiceStatus('Speaking · Interrupt to talk');next();
  if(reply&&handsSession&&$('voice-barge').checked&&playback===token)startCapture(true);
}
function speakReply(text){
  if(text&&(handsSession||$('voice-replies').checked))playLocal(text,null,true);
  else resumeHands();
}
function handleSpeech(session,text,follow=false){
  if(!session||session!==handsSession||document.hidden)return;
  const words=wakeWords(wakePhrase()),tokens=[...text.matchAll(/[a-z0-9]+/gi)];
  const matched=words.length>=2&&words.every((w,i)=>tokens[i]?.[0].toLowerCase()===w);
  if(!matched&&!follow){voiceStatus('Wake phrase not detected.');resumeHands();return;}
  const question=(matched?text.slice(tokens[words.length-1].index+words.at(-1).length):text)
    .replace(/^[,.:!?\s-]+/,'').trim();
  if(!/[a-z0-9]/i.test(question)||/^\[.*\]$/.test(question)){
    voiceStatus('Say your wake phrase and question together.');resumeHands();return;
  }
  if(/^(?:stop listening|end voice mode|go to sleep)[.!?]*$/i.test(question)){stopVoice();return;}
  if(!handsReady()||queueItems().length||question.length>2000){
    stopVoice();voiceStatus('Paused. Check General chat, your draft and the queue.');return;
  }
  followUntil=0;
  $('mini-text').textContent=question;
  voiceStatus('Answering locally…');
  enqueue({task:'general',model:$('model').value,question,document_ids:[],mode:'single',
    economy:$('economy').checked,voiceSession:session});
}
async function finishRecording(c){
  if(capture!==c||!c.node)return;
  dropCapture();
  if(c.monitor)return;
  if(!c.heard||c.length<4000){voiceStatus('No speech detected.');resumeHands();return;}
  const pcm=new Int16Array(c.length);let offset=0;
  for(const chunk of c.parts){pcm.set(chunk,offset);offset+=chunk.length;}
  transcribing=c;voiceStatus('Transcribing locally…');
  try{
    const prime=c.session&&wakePhrase().toLowerCase()==='hey atlas';
    const job=await api(prime?'/api/voice?hands=1':'/api/voice',{method:'POST',body:pcm.buffer});
    c.id=job.job_id;
    if(c.epoch!==voiceEpoch){await jsonPost('/api/cancel',{id:c.id});return;}
    for(let i=0;i<600;i++){
      if(c.epoch!==voiceEpoch)return;
      const j=await api('/api/jobs/'+c.id);
      if(c.epoch!==voiceEpoch)return;
      if(j.status==='error'||j.status==='cancelled')throw Error(j.error||'Dictation cancelled.');
      if(j.status==='done'){
        transcribing=null;
        const text=j.result.text;
        if(c.session){handleSpeech(c.session,text,c.follow);return;}
        const q=$('question'),combined=[q.value.trim(),text].filter(Boolean).join(' ');
        if(!$('voice-mini').hidden)miniVoice(false);
        q.value=combined.slice(0,2000);q.dispatchEvent(new Event('input'));q.focus();
        voiceStatus(combined.length>2000?'Transcript trimmed to 2,000 characters.':'Review your transcript and press Send.');
        return;
      }
      await delay(250);
    }
    throw Error('Transcription timed out.');
  }catch(error){
    if(c.epoch!==voiceEpoch)return;
    if(c.session&&/no speech detected/i.test(error.message)){transcribing=null;resumeHands();return;}
    stopVoice();voiceStatus(error.message);
  }
}
function listeningStatus(){
  voiceStatus(handsSession?(followUntil>Date.now()?'Listening for a follow-up · no wake phrase':'Listening for “'+wakePhrase()+'”…'):'Listening locally… Pause or tap the microphone to finish.');
}
function processAudio(c,input,rate){
  if(capture!==c)return;
  const count=Math.min(720000-c.length,Math.round(input.length*16000/rate));
  const data=new Int16Array(count);
  let energy=0;
  for(let i=0;i<count;i++){
    const x=input[Math.floor(i*rate/16000)]||0;
    data[i]=Math.max(-32768,Math.min(32767,x*32767));energy+=x*x;
  }
  const rms=Math.sqrt(energy/Math.max(1,count));
  $('level').value=Math.min(1,rms*6);
  c.parts.push(data);c.length+=count;
  // Retain a short pre-roll while waiting, so long silences never fill the utterance.
  if(!c.heard&&c.length>10000&&c.parts.length>1)c.length-=c.parts.shift().length;
  if(c.monitor){
    c.loud=rms>.055?c.loud+count:0;
    if(c.loud<3200)return;
    c.monitor=false;cancelSpeech();c.follow=true;voiceStatus('Interrupted · listening…');
  }
  if(!c.heard&&followUntil&&Date.now()>followUntil){followUntil=0;listeningStatus();}
  if(rms>.01){
    if(!c.heard)c.follow=c.follow||followUntil>Date.now();
    c.heard=true;c.silent=0;
  }else c.silent+=count;
  if(c.length>=720000||(c.heard&&c.silent>=Number($('voice-pause').value)*16))finishRecording(c);
}
async function startCapture(monitor=false){
  if(capture||transcribing||state.busy||document.hidden)return;
  const c=capture={epoch:voiceEpoch,session:handsSession,parts:[],length:0,heard:false,silent:0,loud:0,monitor};
  if(!monitor)voiceStatus('Waiting for microphone permission…');
  try{
    c.ctx=new AudioContext();
    c.ctx.onstatechange=()=>{
      if(capture===c&&c.node&&['closed','interrupted'].includes(c.ctx.state)){
        stopVoice();voiceStatus('Audio interrupted. Start listening again when ready.');
      }
    };
    await c.ctx.resume();
    if(capture!==c)return;
    c.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,
      noiseSuppression:true,autoGainControl:true}});
    if(capture!==c){c.stream.getTracks().forEach(t=>t.stop());return;}
    c.stream.getAudioTracks()[0].onended=()=>{
      if(capture===c){stopVoice();voiceStatus('Input device disconnected. Select a microphone and retry.');}
    };
    c.source=c.ctx.createMediaStreamSource(c.stream);
    c.node=c.ctx.createScriptProcessor(2048,1,1);
    c.node.onaudioprocess=e=>processAudio(c,e.inputBuffer.getChannelData(0),e.inputBuffer.sampleRate);
    c.source.connect(c.node);c.node.connect(c.ctx.destination);
    $('mic').setAttribute('aria-pressed','true');$('mic').setAttribute('aria-label','Finish dictation');
    if(!monitor)listeningStatus();
    else voiceStatus('Speaking · microphone listening for interruptions');
    if(!c.session)c.timer=setTimeout(()=>finishRecording(c),45000);
  }catch(e){
    if(capture!==c)return;
    stopVoice();voiceStatus(e.name==='NotAllowedError'?'Microphone permission denied. Check system and browser permissions.':'Microphone unavailable. Check the input device.');
  }
}
function talk(){
  if(document.querySelector('dialog[open]'))return;
  voiceSettings.open=true;
  if(transcribing){stopVoice();return;}
  if(capture&&!capture.monitor){
    if(capture.node)finishRecording(capture);else stopVoice();
    return;
  }
  if(handsSession&&queueItems().length){voiceStatus('Wait for the queued reply or stop generation in chat.');return;}
  if(handsSession&&!handsReady()){stopVoice();return;}
  const interrupted=!!playback;
  cancelSpeech();
  if(interrupted&&handsSession)followUntil=Date.now()+12000;
  startCapture();
}
$('mic').onclick=$('interrupt').onclick=$('mini-talk').onclick=talk;
$('stop-voice').onclick=$('mini-stop').onclick=stopVoice;
$('hands').onclick=$('mini-hands').onclick=()=>{
  if(handsSession){stopVoice();return;}
  voiceSettings.open=true;
  if(!handsReady()||queueItems().length){
    voiceStatus('Start in General chat with an empty draft, no attachments and no queued requests.');return;
  }
  if(!wakePhrase()){voiceStatus('Set a wake phrase with at least two English words.');return;}
  stopVoice();handsSession=uid();
  $('hands').textContent=$('mini-hands').textContent='End hands-free';
  $('hands').setAttribute('aria-pressed','true');
  startCapture();
};
$('voice-preview').onclick=()=>{stopVoice();playLocal('Hello. I am Atlas, your local voice assistant.');};
$('voice-follow').onchange=()=>{if(!$('voice-follow').checked){followUntil=0;if(capture)capture.follow=false;}};
$('voice-barge').onchange=()=>{if(capture?.monitor&&!$('voice-barge').checked)dropCapture();};
$('voice-replies').onchange=()=>{if(!$('voice-replies').checked)stopVoice();};
$('task').addEventListener('change',stopVoice);
$('clear').addEventListener('click',stopVoice);
$('ask-form').addEventListener('submit',stopVoice,true);
$('question').addEventListener('input',()=>{if(handsSession)stopVoice();});
voiceSettings.addEventListener('toggle',()=>{if(!voiceSettings.open)stopVoice();});
window.addEventListener('pagehide',stopVoice);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopVoice();});
document.addEventListener('keydown',event=>{
  if(event.shiftKey&&(event.metaKey||event.ctrlKey)&&event.code==='Space'){
    event.preventDefault();if(!event.repeat)talk();
  }
  if(event.key==='Escape'&&(handsSession||capture||playback||transcribing))stopVoice();
});
function miniVoice(open){
  if(document.querySelector('dialog[open]'))return;
  $('voice-mini').hidden=!open;
  document.querySelector('.app').inert=open;
  if(open){
    voiceSettings.open=true;
    $('mini-text').textContent=activeChat?.entries.at(-1)?.result?.answer?.slice(0,600)||'';
  }
  window.webkit?.messageHandlers?.atlasPanel?.postMessage(open);
  (open?$('voice-expand'):$('voice-panel')).focus();
}
$('voice-panel').onclick=()=>miniVoice(true);
$('voice-expand').onclick=()=>miniVoice(false);
