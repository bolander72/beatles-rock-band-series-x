'use strict';
const $ = id => document.getElementById(id);
const {invoke, Channel} = window.__TAURI__.core;
const icons = {
  help:'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 0 1 6 0c0 2-3 2-3 4m0 3v.1"/>',
  console:'<rect x="5" y="2" width="14" height="20" rx="2"/><path d="M9 11v7m6-12h.1"/>',
  folder:'<path d="M3 18V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18"/>',
  disc:'<circle cx="12" cy="12" r="9.5"/><circle cx="12" cy="12" r="2.5"/><path d="M6.2 11.8a6 6 0 0 1 5-5.6M17.9 12a6 6 0 0 1-4.9 5.9"/>',
  key:'<circle cx="16" cy="8" r="5"/><path d="M12.5 11.5 3 21v-4m4 0h3"/>',
  retry:'<path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6"/>',
  arrow:'<path d="M4 12h16m-7-7 7 7-7 7"/>',close:'<path d="m6 6 12 12M6 18 18 6"/>',
  lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
  check:'<path d="m4 12 6 6 10-12"/>'
};
function icon(node,name){
  node.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+icons[name]+'</svg>';
}
document.querySelectorAll('[data-icon]').forEach(n=>icon(n,n.dataset.icon));
let pin='',source=null,busy=false,revision=0,timer,auth=null,loginRequired=false;
const text=(id,value)=>{$(id).textContent=value};
function message(value=''){
  text('error',value);
  $('error').hidden=!value;
  if(value) $('error').scrollIntoView({block:'nearest'});
}
function sync(){
  const existing=$('existing').checked;
  $('install').disabled=busy||!pin||!(source||existing);
  $('install').querySelector('span').textContent=existing?'Update launcher':'Install on Xbox';
  $('selection').hidden=$('checked').hidden=existing||!source;
  $('choices').hidden=Boolean(source&&!existing);
  $('iso').disabled=$('folder').disabled=busy||existing;
  $('existing').disabled=busy;
  $('verify').hidden=!pin;
  if(pin&&loginRequired){
    $('network').className=auth?'':'waiting';
    text('network',auth?'Login entered':'Login required');
  }
  $('auth').disabled=!pin||busy;
  $('scan').disabled=busy;
  $('auth').querySelector('span').textContent=auth?'Edit login':'Portal login';
}
function popup(which,title){
  for(const pane of ['tips','credentials','certificate'])$(pane).hidden=pane!==which;
  text('heading',title);
  $('popup').showModal();
}
$('dismiss').onclick=()=>$('popup').close();
$('help').onclick=()=>popup('tips','Setup help');
$('verify').onclick=()=>popup('certificate','Xbox certificate');
$('auth').onclick=()=>{
  $('user').value=auth?.user||'';
  $('password').value=auth?.password||'';
  popup('credentials','Device Portal login');
  $('user').focus();
};
$('credentials').onsubmit=e=>{
  e.preventDefault();
  const user=$('user').value.trim(),password=$('password').value;
  auth=user?{user,password}:null;
  $('popup').close();sync();message();
};
$('popup').onclose=()=>{$('user').value='';$('password').value=''};
// A manual edit, rescan or new selection invalidates every older reply
// and any credentials associated with the previous console.
function resetConnection(){
  clearTimeout(timer);
  pin='';auth=null;loginRequired=false;message();sync();
  $('retry').hidden=true;
  $('network').className='waiting';
  text('network','');
  text('fingerprint','');
  return ++revision;
}
function connected(cert,login=false){
  pin=cert;
  text('fingerprint',cert.match(/../g).join(' ').toUpperCase());
  loginRequired=login;
  $('network').className='';
  text('network','Connected');
  sync();
}
function manual(fallback=false){
  resetConnection();
  $('consoles').hidden=$('searching').hidden=$('manual').hidden=true;
  $('address').hidden=$('hint').hidden=$('scan').hidden=false;
  $('address').value='';
  if(fallback)text('network','No Xbox found');
  else $('address').focus();
}
async function discover(){
  const seq=resetConnection();
  $('address').value='';
  $('address').hidden=$('hint').hidden=$('consoles').hidden=$('scan').hidden=true;
  $('searching').hidden=$('manual').hidden=false;
  text('network','Searching…');
  const select=$('consoles');
  select.replaceChildren();
  select.onchange=null;
  let consoles;
  try{consoles=await invoke('discover')}catch{consoles=[]}
  if(seq!==revision)return;
  if(!consoles.length){manual(true);return}
  $('searching').hidden=true;
  select.hidden=$('scan').hidden=false;
  if(consoles.length>1){
    select.add(new Option('Choose your Xbox',''));
    text('network',consoles.length+' consoles found');
  }
  consoles.forEach((c,i)=>select.add(new Option(c.name+'  ·  '+c.address.split(':')[0],String(i))));
  select.onchange=()=>{
    resetConnection();
    const chosen=consoles[select.value];
    $('address').value=chosen?.address||'';
    if(chosen)connected(chosen.pin,chosen.login);
  };
  if(consoles.length===1)select.onchange();
}
$('scan').onclick=discover;
$('manual').onclick=()=>manual();
function connect(){
  const seq=resetConnection();
  const address=$('address').value.trim();
  $('scan').hidden=!!address;
  text('network',address?'Checking…':'');
  if(!address)return;
  timer=setTimeout(async()=>{
    try{
      const cert=await invoke('connect',{address});
      if(seq!==revision)return;
      connected(cert);
    }catch(e){
      if(seq!==revision)return;
      $('retry').hidden=false;
      $('network').className='bad';text('network','Check address');
      message(String(e));
    }
    sync();
  },600);
}
$('address').oninput=connect;
$('retry').onclick=connect;
$('existing').onchange=()=>{message();sync()};
$('remove').onclick=()=>{source=null;sync();$('iso').focus()};
function size(bytes){
  if(bytes<1000000)return Math.ceil(bytes/1000)+' KB';
  return bytes<1e9?(bytes/1e6).toFixed(1)+' MB':(bytes/1e9).toFixed(2)+' GB';
}
for(const id of ['iso','folder']){
  $(id).onclick=async()=>{
    busy=true;sync();message();
    const button=$(id);
    const label=button.lastChild;
    const initial=label.textContent;label.textContent='Checking…';
    try {
      const info=await invoke('choose',{folder:id==='folder'});
      if(!info)return;
      source=info;
      icon($('selection').querySelector('i'),id==='iso'?'disc':'folder');
      text('filename',info.name);
      text('metadata',info.count+' files · '+size(info.bytes));
    }catch(e){message(String(e))}
    finally{label.textContent=initial;busy=false;sync()}
  };
}
function show(section){
  for(const id of ['setup','running','complete'])$(id).hidden=id!==section;
  document.body.classList.toggle('working',section==='running');
  document.querySelector('main').scrollTop=0;
}
function progress({stage,message:label,done,total}){
  const i=['check','transfer','verify','deploy'].indexOf(stage);
  document.querySelectorAll('#stages li').forEach((li,n)=>li.className=n<i?'past':n===i?'current':'');
  const meter=document.querySelector('progress');
  if(total)meter.value=done/total;else meter.removeAttribute('value');
  text('percent',total?Math.floor(done*100/total)+'%':'');
  text('progressLabel',total?size(done)+' of '+size(total):['Preparing','Transferring','Verifying','Installing'][i]);
  text('activity',label);
  $('stop').hidden=i===3;
}
$('stop').onclick=async()=>{
  $('stop').disabled=true;
  text('stop','Stopping after this file…');
  await invoke('stop');
};
$('install').onclick=async()=>{
  if(busy||$('install').disabled)return;
  if(loginRequired&&!auth){$('auth').click();return}
  busy=true;sync();message();show('running');
  $('stop').disabled=false;text('stop','Stop after current file');
  const events=new Channel();
  events.onmessage=progress;
  progress({stage:'check',message:'Contacting Xbox…'});
  try{
    const request={address:$('address').value,pin,existing:$('existing').checked,user:auth?.user||'',password:auth?.password||''};
    auth=null;
    const pending=invoke('install',{request,events});
    const count=await pending;
    text('receipt','Launcher 0.6.0.22 is registered. '+(count?count+' game files transferred.':'Your existing game files were kept.'));
    show('complete');
  }catch(e){
    show('setup');
    const error=String(e);
    if(/connection lost|certificate changed|unavailable/i.test(error)){
      pin='';$('retry').hidden=$('address').hidden;text('network','Reconnect');$('network').className='bad';
    }
    if(error.includes('No complete game'))$('existing').checked=false;
    message(error);
    if(error.includes('Access refused')&&pin){
      loginRequired=true;
      popup('credentials','Device Portal login');
    }
  }finally{busy=false;sync()}
};
$('finish').onclick=()=>invoke('finish');
sync();
discover();
