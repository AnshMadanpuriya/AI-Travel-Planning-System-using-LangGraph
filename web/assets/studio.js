/** Account sync and collaboration. Local cache is never an authorization decision. */
const KEY='voyagegraph.trips.v1', HINT='voyagegraph.last-account.v1';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clone=v=>JSON.parse(JSON.stringify(v));
const id=()=>globalThis.crypto?.randomUUID?.()||'trip-'+Date.now()+'-'+Math.random().toString(36).slice(2);
const money=n=>Number.isFinite(n)?new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0}).format(n):'—';
function load(key,fallback){try{return JSON.parse(localStorage.getItem(key)||'null')??fallback}catch{return fallback}}
function store(key,value){try{localStorage.setItem(key,JSON.stringify(value));return true}catch{return false}}
const allTrips=()=>{const rows=load(KEY,[]);return Array.isArray(rows)?rows.filter(r=>r&&r.id&&r.brief):[]};
function strip(record){const {_cloud,...rest}=record;return clone(rest)}
export async function studioRequest(url,{method='GET',body}={}){
  const options={method,cache:'no-store',credentials:'same-origin',headers:{'Accept':'application/json'},...(typeof AbortSignal.timeout==='function'?{signal:AbortSignal.timeout(15000)}:{})};
  if(method!=='GET'){options.headers['Content-Type']='application/json';options.body=JSON.stringify(body||{})}
  let response;
  try{response=await fetch('/api/studio'+url,options)}
  catch(error){
    if(error.name==='TimeoutError'||error.name==='AbortError')throw new Error('The account service took too long to respond. Check the server and try again.');
    throw new Error('Cannot reach the account service. Check your internet connection and that VoyageGraph is running.');
  }
  let data;try{data=await response.json()}catch{throw new Error('The account service is unavailable. Check the server and try again.')}
  if(!response.ok){const e=new Error(typeof data.detail==='string'?data.detail:'The request could not be completed.');e.status=response.status;e.fields=data.fields&&typeof data.fields==='object'?data.fields:{};throw e}
  return data;
}
export function createStudio(){
  let account=null,ready=false,offline=false;
  let pending;
  function setAccount(a,isOffline=false){account=a;offline=isOffline;ready=true;if(a)store(HINT,a);else if(!isOffline)store(HINT,null)}
  async function initialize(force=false){
    if(pending&&!force)return pending;
    if(ready&&!force)return {account,offline};
    const task=(async()=>{
      try{const result=await studioRequest('/session');setAccount(result.account)}
      catch{setAccount(load(HINT,null),true)}
      return {account,offline};
    })();
    pending=task;
    try{return await task}finally{if(pending===task)pending=null}
  }
  function visible(){
    return allTrips().filter(r=>!r._cloud||r._cloud.account_id===account?.id);
  }
  function put(record,{dirty=true}={}){
    const cloud=record._cloud;
    if(cloud&&dirty)cloud.dirty=true;
    if(cloud&&cloud.account_id!==account?.id)return false;
    const rows=allTrips().filter(r=>!((cloud&&r._cloud?r._cloud.id===cloud.id&&r._cloud.account_id===cloud.account_id:!r._cloud&&r.id===record.id)));
    return store(KEY,[clone(record),...rows].slice(0,90));
  }
  function removeLocal(record){
    return store(KEY,allTrips().filter(r=>!((record._cloud&&r._cloud?r._cloud.id===record._cloud.id&&r._cloud.account_id===record._cloud.account_id:!record._cloud&&!r._cloud&&r.id===record.id))));
  }
  function cacheRemote(remote){
    const record={...remote.record,_cloud:{id:remote.id,version:remote.version,role:remote.role,account_id:account.id,dirty:false,updated:remote.updated}};
    return {record,ok:put(record,{dirty:false})};
  }
  async function sign(action,username,password){
    const res=await studioRequest('/'+action,{method:'POST',body:{username:username.trim(),password}});
    // A successful POST alone is insufficient: the browser must actually
    // accept the session cookie before enabling account features.
    let verified;
    try{verified=await studioRequest('/session')}
    catch{throw new Error(action==='register'?'Account created, but the session could not be checked. Try signing in.':'Your sign-in could not be verified. Try again.')}
    if(!res.account||verified.account?.id!==res.account.id){
      setAccount(null);
      throw new Error((action==='register'?'Account created, but sign-in was not completed. ':'Sign-in was not completed. ')+'Allow cookies for this site, use one consistent VoyageGraph address, and try signing in again.');
    }
    setAccount(verified.account);return account;
  }
  async function logout(){
    await studioRequest('/logout',{method:'POST'});
    const owner=account?.id;
    const ok=store(KEY,allTrips().filter(r=>r._cloud?.account_id!==owner));
    setAccount(null);
    return ok;
  }
  async function refresh(){
    await initialize(true);
    if(!account||offline)return {message:offline?'Offline: saved copies remain available.':'Sign in to synchronize saved trips.'};
    const active=account.id;
    const result=await studioRequest('/trips');
    const remote=result.trips||[], remoteIds=new Set(remote.map(r=>r.id));
    // A revoked/deleted cloud record is no longer shown after an authenticated refresh.
    let cached=allTrips();
    const retained=cached.filter(r=>r._cloud?.account_id!==active||remoteIds.has(r._cloud.id));
    let warning=!store(KEY,retained);
    for(let index=0;index<remote.length;index+=4){
      await Promise.all(remote.slice(index,index+4).map(async r=>{
        if(account?.id!==active)return;
        const local=allTrips().find(t=>t._cloud?.id===r.id&&t._cloud.account_id===active);
        if(local?._cloud?.dirty){if(r.version!==local._cloud.version){local._cloud.remote_version=r.version;warning=!put(local,{dirty:false})||warning}return}
        if(local&&local._cloud.version===r.version)return;
        try{const latest=await studioRequest('/trips/'+encodeURIComponent(r.id));if(account?.id===active)warning=!cacheRemote(latest).ok||warning}catch{warning=true}
      }));
    }
    return {message:warning?'Some account trips could not be cached. Keep an exported copy and retry.':'Account trips refreshed.'};
  }
  async function sync(record){
    await initialize(true);
    if(!account||offline)throw new Error('Sign in from My trips and connect to the internet to sync.');
    const cloud=record._cloud;
    if(cloud&&cloud.account_id!==account.id)throw new Error('This trip belongs to a different account.');
    const active=account.id, snapshot=strip(record);
    const result=await studioRequest('/trips',{method:'POST',body:{record:snapshot,cloud_id:cloud?.id||null,version:cloud?.version||null}});
    if(account?.id!==active)throw new Error('The account changed while syncing. Refresh My trips.');
    const changed=JSON.stringify(strip(record))!==JSON.stringify(snapshot);
    record._cloud={id:result.id,version:result.version,role:result.role,account_id:active,dirty:changed,updated:result.updated};
    const ok=put(record,{dirty:false});
    return {message:changed?'The submitted version was synced; newer local edits still need sync.':ok?'Synced to your account.':'Synced online, but device storage is full.'};
  }
  async function latest(record){
    if(!record._cloud||record._cloud.account_id!==account?.id)throw new Error('Sign in to load this account trip.');
    const remote=await studioRequest('/trips/'+encodeURIComponent(record._cloud.id));
    const cached=cacheRemote(remote);return cached.record;
  }
  function duplicate(record){
    const newRecord=strip(record);newRecord.id=id();newRecord.created_at=new Date().toISOString();
    return {record:newRecord,ok:put(newRecord,{dirty:false})};
  }
  async function remove(record){
    if(record._cloud){
      await initialize(true);
      if(!account||offline||record._cloud.account_id!==account.id)throw new Error('Connect and sign in before deleting an account trip.');
      await studioRequest('/trips/'+encodeURIComponent(record._cloud.id),{method:'DELETE'});
    }
    return removeLocal(record);
  }
  async function share(record,role){
    if(!record._cloud||record._cloud.account_id!==account?.id||record._cloud.role!=='owner')throw new Error('Sync this trip as owner before sharing.');
    if(record._cloud.dirty)throw new Error('Sync your latest changes before sharing.');
    const result=await studioRequest('/trips/'+encodeURIComponent(record._cloud.id)+'/shares',{method:'POST',body:{role}});
    return location.origin+'/share#'+result.token;
  }
  async function revoke(record){
    await studioRequest('/trips/'+encodeURIComponent(record._cloud.id)+'/shares',{method:'DELETE'});
  }
  async function accept(token){
    await initialize(true);
    if(!account||offline)throw new Error('Sign in to accept the editor invitation.');
    return cacheRemote(await studioRequest('/shares/accept',{method:'POST',body:{token}})).record;
  }
  return {initialize,visible,put,remove,refresh,sync,latest,duplicate,share,revoke,accept,sign,logout,get account(){return account},get offline(){return offline}};
}

// Keep client hints compatible with backend validation. The server is the
// final authority and never echoes a password or raw validation input.
const identifierPattern=/^[A-Za-z0-9_.-]{3,32}$/;
const emailPattern=/^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;
export function validateAuthFields(mode,{username='',password='',confirm_password=''}={}){
  const fields={},name=username.trim(),local=name.split('@')[0];
  if(name.length>254||!(identifierPattern.test(name)||(emailPattern.test(name)&&!local.startsWith('.')&&!local.endsWith('.')&&!local.includes('..')))){
    fields.username='Use a username of 3–32 letters, numbers, dots, underscores or hyphens, or a valid email.';
  }
  const length=Array.from(password).length;
  if(mode==='register'){
    if(length<12||length>128||!password.trim())fields.password='Choose a password with 12–128 characters.';
    if(confirm_password!==password||!confirm_password)fields.confirm_password='Enter the same password again.';
  }else if(length<1||length>128)fields.password='Enter your password.';
  return fields;
}

export function mountAccount(holder,studio,{onChange=()=>{},invitation=false}={}){
  let busy=false,mode='login',identifier='';
  const prefix='vg-auth-'+id();
  const q=s=>holder.querySelector(s);
  const render=()=>{
    const a=studio.account;
    const registering=mode==='register';
    holder.innerHTML=a?'<div class="studio-account-signed"><div class="studio-avatar">'+esc(a.username.slice(0,2).toUpperCase())+'</div><div class="studio-account-name"><strong>'+esc(a.username)+'</strong><small>'+(studio.offline?'Offline cached account':'Signed in · Your account')+'</small></div><div class="studio-account-actions"><button type="button" class="btn btn-secondary btn-sm" data-account="refresh" '+(busy?'disabled':'')+'>Refresh synced trips</button><button type="button" class="btn btn-secondary btn-sm" data-account="logout" '+(busy?'disabled':'')+'>Sign out</button></div></div><p data-account-status class="studio-account-status" role="status"></p>':
    '<div class="studio-account-intro"><div><h3>'+(invitation?'Sign in to join the trip':'Take your trips across devices')+'</h3><p>'+(registering?'Create an account to save and sync trips.':'Sign in to access your synced trips.')+'</p></div><div class="studio-account-switch" role="group" aria-label="Account action"><button type="button" data-account="login" aria-pressed="'+(!registering)+'">Sign in</button><button type="button" data-account="register" aria-pressed="'+registering+'">Create account</button></div></div>'+
    '<form data-account-form class="studio-account-form '+(registering?'studio-account-register':'')+'" novalidate>'+
    '<label class="field studio-auth-field"><span>Username or email</span><input name="username" required maxlength="254" autocapitalize="none" spellcheck="false" autocomplete="username" placeholder="e.g. voyage_explorer" value="'+esc(identifier)+'" aria-describedby="'+prefix+'-username-hint '+prefix+'-username-error"><small id="'+prefix+'-username-hint" class="studio-auth-hint">'+(registering?'Username: 3–32 letters, numbers, . _ or -; or use an email.':'Use the same username or email you registered with.')+'</small><small id="'+prefix+'-username-error" data-field-error="username" class="studio-auth-error" hidden></small></label>'+
    '<div class="field studio-auth-field"><label for="'+prefix+'-password">Password</label><div class="studio-password-wrap"><input id="'+prefix+'-password" name="password" type="password" required '+(registering?'minlength="12" ':'')+'maxlength="128" autocomplete="'+(registering?'new-password':'current-password')+'" placeholder="'+(registering?'12 or more characters':'Enter your password')+'" aria-describedby="'+prefix+'-password-hint '+prefix+'-password-error"><button type="button" class="studio-password-toggle" data-account="toggle-password" aria-label="Show password" aria-pressed="false">Show</button></div><small id="'+prefix+'-password-hint" class="studio-auth-hint">'+(registering?'Use a unique password with at least 12 characters.':'Your password is case-sensitive.')+'</small><small id="'+prefix+'-password-error" class="studio-auth-error" data-field-error="password" hidden></small></div>'+
    (registering?'<label class="field studio-auth-field"><span>Confirm password</span><input name="confirm_password" type="password" required maxlength="128" autocomplete="new-password" placeholder="Repeat your password" aria-describedby="'+prefix+'-confirm-password-error"><small id="'+prefix+'-confirm-password-error" class="studio-auth-error" data-field-error="confirm_password" hidden></small></label>':'')+
    '<button type="submit" class="btn studio-auth-submit">'+(registering?'Create account':'Sign in')+'</button></form>'+
    (registering?'<p class="studio-identifier-note">Email is optional and used only as a sign-in identifier. Email verification and password recovery are not available yet.</p>':'')+
    '<p data-account-status class="studio-account-status" role="status" aria-live="polite"></p>';
  };
  const setStatus=(message,bad=false)=>{const node=q('[data-account-status]');if(node){node.textContent=message;node.classList.toggle('studio-danger',bad)}};
  function setFieldErrors(fields){
    const form=q('[data-account-form]');if(!form)return;
    let first;
    for(const name of ['username','password','confirm_password']){
      const input=form.elements.namedItem(name),error=q('[data-field-error="'+name+'"]');
      if(!input||!error)continue;
      const message=typeof fields[name]==='string'?fields[name]:'';
      error.textContent=message;error.hidden=!message;
      if(message){input.setAttribute('aria-invalid','true');first??=input}
      else input.removeAttribute('aria-invalid');
    }
    first?.focus();
  }
  function setFormBusy(value){
    const form=q('[data-account-form]');if(!form)return;
    form.setAttribute('aria-busy',String(value));
    form.querySelectorAll('input,button').forEach(el=>el.disabled=value);
    holder.querySelectorAll('.studio-account-switch button').forEach(el=>el.disabled=value);
    form.querySelector('[type="submit"]').textContent=value?(mode==='register'?'Creating account…':'Signing in…'):(mode==='register'?'Create account':'Sign in');
  }
  holder.addEventListener('click',async e=>{
    const b=e.target.closest('[data-account]');if(!b||busy)return;
    const action=b.dataset.account;
    if(action==='toggle-password'){
      const show=b.getAttribute('aria-pressed')!=='true';
      const form=q('[data-account-form]');
      for(const name of ['password','confirm_password']){
        const input=form?.elements.namedItem(name);if(input)input.type=show?'text':'password';
      }
      b.textContent=show?'Hide':'Show';b.setAttribute('aria-label',show?'Hide password':'Show password');b.setAttribute('aria-pressed',String(show));return;
    }
    if(action==='login'||action==='register'){
      identifier=q('[name="username"]')?.value.trim()||identifier;
      mode=action;render();q('[name="username"]')?.focus();return;
    }
    if(action==='logout'&&!confirm('Sign out and remove cached account trips from this device? Local unsynced edits in synced trips will also be removed.'))return;
    busy=true;render();
    try{
      if(action==='refresh'){const r=await studio.refresh();busy=false;render();setStatus(r.message);onChange()}
      if(action==='logout'){
        const ok=await studio.logout();busy=false;mode='login';identifier='';render();
        setStatus(ok?'Signed out.':'Signed out, but cached trips could not be cleared. Check your browser storage.',!ok);onChange()
      }
    }catch(err){busy=false;render();setStatus(err.message,true)}
  });
  holder.addEventListener('input',e=>{
    const name=e.target.name;if(!['username','password','confirm_password'].includes(name))return;const error=q('[data-field-error="'+name+'"]');
    if(error){error.textContent='';error.hidden=true;e.target.removeAttribute('aria-invalid')}
  });
  holder.addEventListener('submit',async e=>{
    if(!e.target.matches('[data-account-form]'))return;e.preventDefault();if(busy)return;
    const f=Object.fromEntries(new FormData(e.target)),fields=validateAuthFields(mode,f);
    identifier=f.username.trim();
    if(Object.keys(fields).length){setFieldErrors(fields);setStatus('Check the highlighted fields and try again.',true);return}
    setFieldErrors({});busy=true;setFormBusy(true);setStatus('');
    let message=mode==='register'?'Your account is ready.':'Signed in successfully.';
    try{
      await studio.sign(mode,identifier,f.password);
      if(!invitation){
        try{const result=await studio.refresh();if(!studio.account)throw new Error('Your session ended. Sign in again.');if(studio.offline)message+=' Trip sync unavailable; retry when online.';else if(result.message!=='Account trips refreshed.')message+=' '+result.message}
        catch(err){message+=' '+err.message}
      }
      busy=false;render();onChange();setStatus(message,!studio.account)
    }catch(err){
      busy=false;setFormBusy(false);setFieldErrors(err.fields||{});setStatus(err.message,true);
    }
  });
  render();
}

export function mountComparison(holder,records,calculateBudget){
  if(records.length<2){holder.innerHTML='<div class="notice">Select at least two saved plans to compare.</div>';return}
  const metrics=[
    ['Travel dates',r=>r.brief.departure+' – '+r.brief.return_date],
    ['Duration',r=>(r.draft?.days?.length||Math.round((Date.parse(r.brief.return_date)-Date.parse(r.brief.departure))/86400000)+1)+' days'],
    ['Travelers',r=>r.brief.travelers],
    ['Target budget',r=>money(Number(r.brief.budget_inr))],
    ['Projected cost',r=>r.budget?.version?money(calculateBudget(r.budget,r.budget_state).projectedTotal/100):'Not calculated'],
    ['Recorded expenses',r=>r.budget?.version?money(calculateBudget(r.budget,r.budget_state).actualTotal/100):'Not tracked'],
    ['Remaining after reserve',r=>r.budget?.version?money(calculateBudget(r.budget,r.budget_state).remaining/100):'Not calculated'],
    ['Activities planned',r=>(r.draft?.days||[]).reduce((n,d)=>n+(d.activities?.length||0),0)],
    ['Pace',r=>r.brief.pace],
    ['Interests',r=>r.brief.interests],
  ];
  holder.innerHTML='<section class="studio-compare"><h2>Compare trip plans</h2><p>Compare published search estimates and your saved choices, not confirmed prices.</p><div class="studio-compare-scroll"><table><thead><tr><th scope="col">Trip details</th>'+records.map(r=>'<th scope="col"><span>'+esc(r.brief.origin)+'</span><strong>'+esc(r.brief.destination)+'</strong></th>').join('')+'</tr></thead><tbody>'+metrics.map(([name,fn])=>'<tr><th scope="row">'+name+'</th>'+records.map(r=>'<td>'+esc(fn(r))+'</td>').join('')+'</tr>').join('')+'</tbody></table></div></section>';
}

export function mountShareDialog(target,record,studio){
  const dialog=document.createElement('dialog');dialog.className='studio-dialog studio-share-dialog';
  dialog.innerHTML='<div class="studio-dialog-head"><h2>Share this trip</h2><button type="button" class="studio-x" data-share="close" aria-label="Close">×</button></div><p class="muted">Links expire in seven days. A view link includes dates, destinations and activity titles; it excludes expense records, private notes and hotel starting points.</p><div class="studio-sharing-options"><button class="btn btn-secondary" data-share="view">Create view-only link</button><button class="btn" data-share="edit">Invite an editor</button></div><p class="muted studio-danger">Editors sign in and can see and edit the complete synced plan, including budget and notes. An editor invite is single-use. Share only with people you trust.</p><div class="studio-share-result" hidden><label class="field"><span>Share link</span><input readonly data-share-link></label><button type="button" class="btn btn-secondary" data-share="copy">Copy link</button></div><button type="button" class="studio-text-button studio-danger" data-share="revoke">Revoke all links and editor access</button><p class="studio-account-status" data-share-status role="status"></p>';
  document.body.append(dialog);
  const set=msg=>dialog.querySelector('[data-share-status]').textContent=msg;
  let busy=false;
  dialog.addEventListener('click',async e=>{
    const btn=e.target.closest('[data-share]');if(!btn)return;
    const action=btn.dataset.share;
    if(action==='close'){dialog.close();return}
    if(action==='copy'){
      const input=dialog.querySelector('[data-share-link]');input.select();
      try{await navigator.clipboard.writeText(input.value);set('Link copied.')}catch{set('Select and copy the link from the field.')}
      return;
    }
    if(busy)return;
    busy=true;btn.disabled=true;
    try{
      if(action==='revoke'){
        if(!confirm('Revoke all share links and collaborators? Previously downloaded copies cannot be erased.'))return;
        await studio.revoke(record);dialog.querySelector('.studio-share-result').hidden=true;set('All links and editor grants have been revoked.');
      }else if(action==='view'||action==='edit'){
        const url=await studio.share(record,action);dialog.querySelector('[data-share-link]').value=url;dialog.querySelector('.studio-share-result').hidden=false;set('Link created. Copy it to share.');
      }
    }catch(err){set(err.message)}finally{busy=false;btn.disabled=false}
  });
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
}
