/** Local-first activity timeline. Geographic data is copied only from known places. */
const googleMapsModule = new URL('./google-maps.js', import.meta.url);
googleMapsModule.search = new URL(import.meta.url).search;
const {googleMapsPlaceLink}=await import(googleMapsModule.href);
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const copy = value => JSON.parse(JSON.stringify(value));
const uid = () => globalThis.crypto?.randomUUID?.() || 'a-'+Date.now()+'-'+Math.random().toString(36).slice(2);
const dayLabel = d => new Date(d+'T12:00:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'});
const weekdays=['sunday','monday','tuesday','wednesday','thursday','friday','saturday'];
const clock = n => String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
const validPoint = p => p && Number.isFinite(p.latitude) && Number.isFinite(p.longitude) && Math.abs(p.latitude)<=90 && Math.abs(p.longitude)<=180;
const validTime = t => typeof t==='string'&&/^([01]\d|2[0-3]):[0-5]\d$/.test(t);
const slot = (a,i,n) => validTime(a.time)?(Number(a.time.slice(0,2))<12?'Morning':Number(a.time.slice(0,2))<17?'Afternoon':'Evening'):(i===0?'Morning':i===n-1?'Evening':'Afternoon');

export function initializeActivities(record) {
  const ids=new Set();
  for(const day of record.draft?.days||[]){
    for(const [i,a] of (day.activities||[]).entries()){
      if(typeof a.id!=='string'||!a.id||ids.has(a.id))a.id='activity-'+day.day+'-'+i+'-'+uid();
      ids.add(a.id);
    }
  }
  return record;
}

export function providerPlaces(record){
  const result=[],seen=new Set();
  for(const item of record.evidence||[]){
    if(item.tool!=='search_local_places'||item.status!=='success'||!Array.isArray(item.result?.places))continue;
    for(const p of item.result.places){
      if(typeof p.name!=='string'||!p.name.trim()||seen.has(p.name.toLowerCase()))continue;
      seen.add(p.name.toLowerCase());
      result.push({id:'p'+(result.length+1),name:p.name.slice(0,120),address:String(p.address||'').slice(0,180),coordinates:validPoint(p.coordinates)?p.coordinates:null,weekly_hours:p.weekly_hours||{},source:item.result.source||'Places search'});
      if(result.length>=30)return result;
    }
  }
  return result;
}

export function reprojectMap(record){
  const old=record.map_plan||{};
  const used=new Set(), oldStops=new Map();
  for(const day of old.days||[])for(const p of day.stops||[])oldStops.set(day.day+'|'+p.name,p);
  const days=(record.draft?.days||[]).map(day=>{
    const weekday=weekdays[new Date(day.date+'T12:00:00').getDay()];
    const stops=[],unlocated=[];
    for(const a of day.activities){
      if(a.place?.id)used.add(a.place.id);
      const prior=oldStops.get(day.day+'|'+a.place?.name);
      const windows=a.place?.weekly_hours?.[weekday];
      const known=Array.isArray(windows);
      const formatted=known?windows.filter(w=>Array.isArray(w)&&w.length===2&&w.every(Number.isFinite)&&w[0]>=0&&w[1]<=1440&&w[0]<w[1]).map(w=>w.map(clock)):null;
      const stop={id:a.id,name:a.title,address:a.place?.address||'',coordinates:a.place?.coordinates||null,slot:a.slot,opening_status:known?(formatted.length?'weekly':'closed'):'unknown',opening_windows:formatted,suggested_start:validTime(a.time)?a.time:null,planned_time:validTime(a.time),source:a.place?.source||''};
      // A manual edit invalidates old route optimization and provisional arrival times.
      // Preserve a source only when the underlying place still matches.
      if(!stop.source&&prior&&a.place?.id)stop.source=prior.source||'';
      if(validPoint(stop.coordinates))stops.push(stop);else unlocated.push(stop);
    }
    return {day:day.day,date:day.date,title:day.title,stops,unlocated};
  });
  record.map_plan={...old,version:1,center:validPoint(old.center)?old.center:days.flatMap(d=>d.stops)[0]?.coordinates||null,hotels:Array.isArray(old.hotels)?old.hotels:[],days,unscheduled:providerPlaces(record).filter(p=>!used.has(p.id)).map(p=>({id:p.id,name:p.name})),algorithm:'Manual itinerary order',optimization_mode:null,edited:true};
  record.edited_at=new Date().toISOString();
  return record.map_plan;
}

export function applyActivityChange(record, action){
  initializeActivities(record);
  const days=record.draft.days;
  const from=days.find(d=>d.activities.some(a=>a.id===action.id));
  const to=days.find(d=>d.day===Number(action.day));
  const existing=from?.activities.find(a=>a.id===action.id);
  const normalize = day => day.activities.forEach((a,i)=>{a.slot=slot(a,i,day.activities.length)});
  if(action.type==='remove'&&existing){
    from.activities=from.activities.filter(a=>a.id!==action.id);normalize(from);
  }else if(action.type==='move'&&existing&&to){
    if(from!==to&&to.activities.length>=20)return false;
    const old=from.activities.indexOf(existing);
    let at=Math.max(0,Math.min(to.activities.length,Number(action.index)));
    if(!Number.isInteger(at))return false;
    if(from===to&&at>old)at--;
    from.activities.splice(old,1);
    to.activities.splice(at,0,existing);
    normalize(from);if(to!==from)normalize(to);
  }else if(action.type==='update'&&existing&&to){
    if(from!==to&&to.activities.length>=20)return false;
    const changes=action.activity;
    if(!changes||typeof changes.title!=='string'||!changes.title.trim())return false;
    const revised={...existing,title:changes.title.trim().slice(0,180),detail:String(changes.detail||'').slice(0,1500),time:validTime(changes.time)?changes.time:null,place:changes.place||null};
    if(from===to)from.activities[from.activities.indexOf(existing)]=revised;
    else {from.activities=from.activities.filter(a=>a.id!==action.id);to.activities.push(revised)}
    normalize(from);if(to!==from)normalize(to);
  }else if(action.type==='add'&&to&&to.activities.length<20){
    const a=action.activity;
    if(!a||typeof a.title!=='string'||!a.title.trim())return false;
    to.activities.push({id:uid(),title:a.title.trim().slice(0,180),detail:String(a.detail||'').slice(0,1500),time:validTime(a.time)?a.time:null,place:a.place||null,slot:'Morning'});
    normalize(to);
  }else return false;
  reprojectMap(record);
  return true;
}

export function mountEditor(holder, record, {api,persist,loadMap,initialDay,readonly=false}){
  if(!record.draft?.days?.length){holder.innerHTML='<div class="notice">Generate a new trip to edit its day-by-day itinerary.</div>';return ()=>{}}
  initializeActivities(record);
  const days=record.draft.days;
  let selected=days.find(d=>d.day===initialDay)?.day||days[0].day;
  let withMap=matchMedia('(min-width:1050px)').matches&&!readonly;
  let undo=null, mapCleanup=null,mapSerial=0,disposed=false,dragId=null;
  const q=s=>holder.querySelector(s);
  holder.innerHTML='<section class="studio-editor"><header class="studio-editor-head"><div><h2>Itinerary timeline</h2><p>Arrange your days around what matters to you.</p></div><div class="studio-editor-tools">'+(!readonly?'<button type="button" class="btn btn-secondary btn-sm" data-editor="undo" disabled>↶ Undo</button>':'')+'<button type="button" class="btn btn-secondary btn-sm" data-editor="map" aria-pressed="false">Show map</button></div></header><nav class="studio-daystrip" aria-label="Itinerary days"></nav><div class="studio-editor-grid"><div class="studio-timeline-panel"><div data-editor-heading></div><div data-editor-timeline></div><p class="studio-editor-status" role="status" data-editor-status></p></div><div class="studio-map-side" data-editor-map hidden></div></div></section><dialog class="studio-dialog" data-activity-dialog><div class="studio-dialog-head"><h2>Edit activity</h2><button type="button" class="studio-x" aria-label="Close" data-editor="close">×</button></div><form data-activity-form><div class="form-grid"><label class="field full"><span>Activity title</span><input name="title" required maxlength="180"></label><label class="field"><span>Day</span><select name="day"></select></label><label class="field"><span>Time (optional)</span><input name="time" type="time"></label><label class="field full"><span>Location from trip search</span><select name="place"></select></label><label class="field full"><span>Details / travel notes</span><textarea name="detail" maxlength="1500" rows="4"></textarea></label></div><p class="muted">Custom activity times and locations are your plan, not a reservation. Check opening hours and travel time.</p><div class="studio-dialog-actions"><button type="button" class="btn btn-secondary" data-editor="close">Cancel</button><button type="submit" class="btn">Save activity</button></div></form></dialog>';
  const dialog=q('[data-activity-dialog]'), form=q('[data-activity-form]');
  let editing=null,choices=[];
  const stateDay=()=>days.find(d=>d.day===selected)||days[0];
  const status=msg=>{q('[data-editor-status]').textContent=msg};
  function save(message){
    const ok=persist(record);
    status(ok?message+' · Saved on this device.':'Changes are open here but local storage is full. Download a copy.');
  }
  function change(action,message){
    const before={draft:copy(record.draft),map:copy(record.map_plan||null),edited_at:record.edited_at};
    if(!applyActivityChange(record,action)){status('This change could not be applied. A day can contain up to 20 activities.');return}
    undo=before;render();save(message);refreshMap();
  }
  function openForm(a=null,replace=false){
    if(readonly)return;
    editing=a;choices=providerPlaces(record);
    q('.studio-dialog-head h2').textContent=a?(replace?'Replace activity':'Edit activity'):'Add activity';
    form.elements.title.value=replace?'':a?.title||'';
    form.elements.detail.value=replace?'':a?.detail||'';
    form.elements.time.value=replace?'':a?.time||'';
    form.elements.day.innerHTML=days.map(d=>'<option value="'+d.day+'">Day '+d.day+' · '+esc(dayLabel(d.date))+'</option>').join('');
    form.elements.day.value=String(selected);
    form.elements.place.innerHTML='<option value="">No mapped location</option>'+(!replace&&a?.place?'<option value="keep">Keep current location · '+esc(a.place.name)+'</option>':'')+choices.map((p,i)=>'<option value="'+i+'">'+esc(p.name)+'</option>').join('');
    form.elements.place.value=!replace&&a?.place?'keep':'';
    dialog.showModal();
    form.elements.title.focus();
  }
  function render(){
    const d=stateDay();
    q('.studio-daystrip').innerHTML=days.map(x=>'<button type="button" data-editor-day="'+x.day+'" class="'+(selected===x.day?'active':'')+'" aria-pressed="'+(selected===x.day)+'"><strong>Day '+x.day+'</strong><span>'+esc(dayLabel(x.date))+'</span><small>'+x.activities.length+' activities</small></button>').join('');
    let previous=null,warning=false;
    for(const a of d.activities)if(validTime(a.time)){if(previous&&a.time<previous)warning=true;previous=a.time}
    q('[data-editor-heading]').innerHTML='<div class="studio-timeline-heading"><div><span class="eyebrow">'+esc(dayLabel(d.date))+'</span><h3>'+esc(d.title)+'</h3><p>'+d.activities.length+' '+(d.activities.length===1?'activity':'activities')+(record.edited_at?' · Customized':' · Suggested')+'</p></div>'+(!readonly?'<button type="button" class="btn btn-sm" data-editor="add">+ Add activity</button>':'')+'</div>'+(warning?'<p class="studio-timing-warning">Some activity times are out of order. Adjust times or reorder the timeline.</p>':'');
    q('[data-editor-timeline]').innerHTML=d.activities.length?'<div class="studio-timeline">'+d.activities.map((a,i)=>'<article class="studio-activity" data-activity-id="'+esc(a.id)+'" '+(!readonly?'draggable="true"':'')+'><div class="studio-time"><span class="studio-time-dot">'+(i+1)+'</span><span>'+esc(a.time||a.slot)+'</span></div><div class="studio-activity-card"><div class="studio-activity-top"><h4>'+esc(a.title)+'</h4>'+(!readonly?'<span class="studio-grip" aria-label="Drag to reorder" title="Drag to reorder">⠿</span>':'')+'</div><p>'+esc(a.detail)+'</p>'+(a.place?'<div class="studio-place"><span>⌖ '+esc(a.place.name)+'</span>'+(a.place.address?'<small>'+esc(a.place.address)+'</small>':'')+googleMapsPlaceLink(a.place,record.brief?.destination)+'</div>':'')+(!readonly?'<div class="studio-activity-actions"><button type="button" data-act="edit">Edit</button><button type="button" data-act="replace">Replace</button><button type="button" data-act="up" aria-label="Move '+esc(a.title)+' up" '+(!i?'disabled':'')+'>↑</button><button type="button" data-act="down" aria-label="Move '+esc(a.title)+' down" '+(i===d.activities.length-1?'disabled':'')+'>↓</button><button type="button" class="studio-danger" data-act="remove">Remove</button></div>':'')+'</div></article>').join('')+'</div>':'<div class="studio-timeline-empty"><h4>A little room to explore</h4><p>No activities planned for this day.</p>'+(!readonly?'<button type="button" class="btn btn-secondary btn-sm" data-editor="add">Add an activity</button>':'')+'</div>';
    if(q('[data-editor="undo"]'))q('[data-editor="undo"]').disabled=!undo;
    q('[data-editor="map"]').textContent=withMap?'Hide map':'Show map';
    q('[data-editor="map"]').setAttribute('aria-pressed',String(withMap));
    q('.studio-editor-grid').classList.toggle('studio-has-map',withMap);
    q('[data-editor-map]').hidden=!withMap;
  }
  async function refreshMap(){
    mapCleanup?.();mapCleanup=null;
    const serial=++mapSerial,mapHolder=q('[data-editor-map]');
    if(!withMap){mapHolder.innerHTML='';return}
    record.map_state={...(record.map_state||{}),day:selected};
    mapHolder.innerHTML='<div class="studio-map-loading">Opening map…</div>';
    const mount=document.createElement('div');mount.className='studio-compact-map';
    mapHolder.replaceChildren(mount);
    try{
      const {mountMap}=await loadMap();
      if(disposed||serial!==mapSerial||!mount.isConnected)return;
      const cleanup=await mountMap(mount,record,{api,persist:r=>persist(r,{preferencesOnly:true})});
      if(disposed||serial!==mapSerial||!mount.isConnected)cleanup?.();else mapCleanup=cleanup;
    }catch{if(mount.isConnected)mount.innerHTML='<div class="notice">Map unavailable. Your itinerary remains accessible.</div>'}
  }
  const click=e=>{
    const b=e.target.closest('button');if(!b)return;
    if(b.dataset.editorDay){selected=Number(b.dataset.editorDay);render();refreshMap();return}
    if(b.dataset.editor==='map'){withMap=!withMap;render();refreshMap();return}
    if(b.dataset.editor==='add')openForm();
    if(b.dataset.editor==='close')dialog.close();
    if(b.dataset.editor==='undo'&&undo){
      // Retain the existing days array used by the editor.
      days.splice(0,days.length,...undo.draft.days);record.draft={...undo.draft,days};
      record.map_plan=undo.map;record.edited_at=undo.edited_at;undo=null;render();save('Last activity change undone');refreshMap();
    }
    const row=b.closest('[data-activity-id]'),d=stateDay(),a=d.activities.find(x=>x.id===row?.dataset.activityId);
    if(!a||readonly)return;
    const i=d.activities.indexOf(a);
    if(b.dataset.act==='edit')openForm(a);
    if(b.dataset.act==='replace')openForm(a,true);
    if(b.dataset.act==='remove')change({type:'remove',id:a.id},'Activity removed; Undo is available');
    if(b.dataset.act==='up')change({type:'move',id:a.id,day:selected,index:i-1},'Activity moved');
    if(b.dataset.act==='down')change({type:'move',id:a.id,day:selected,index:i+2},'Activity moved');
  };
  const submit=e=>{
    e.preventDefault();if(readonly)return;
    const f=new FormData(form),placeValue=f.get('place'),place=placeValue==='keep'?editing?.place:placeValue===''?null:choices[Number(placeValue)];
    const a={title:f.get('title'),detail:f.get('detail'),time:f.get('time'),place:place?copy(place):null};
    const day=Number(f.get('day'));
    if(!a.title.trim()){form.elements.title.focus();return}
    if(day!==selected&&days.find(d=>d.day===day)?.activities.length>=20){status('That day is full.');return}
    dialog.close();selected=day;
    change({type:editing?'update':'add',id:editing?.id,day,activity:a},editing?'Activity updated':'Activity added');
  };
  const selectPlace=()=>{
    const p=choices[Number(form.elements.place.value)];
    if(form.elements.place.value!==''&&form.elements.place.value!=='keep'&&p){
      form.elements.title.value=p.name;
      if(!form.elements.detail.value)form.elements.detail.value='Check opening hours and travel details before visiting.';
    }
  };
  const dragStart=e=>{
    const row=e.target.closest('[data-activity-id]');if(!row||readonly)return;
    if(e.target.closest('button')){e.preventDefault();return}
    dragId=row.dataset.activityId;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',dragId);row.classList.add('studio-dragging');
  };
  const clearDrag=()=>{dragId=null;holder.querySelectorAll('.studio-drop-target,.studio-dragging').forEach(el=>el.classList.remove('studio-drop-target','studio-dragging'))};
  const dragOver=e=>{if(!dragId)return;const row=e.target.closest('[data-activity-id],[data-editor-day]');if(!row)return;e.preventDefault();holder.querySelectorAll('.studio-drop-target').forEach(el=>el.classList.remove('studio-drop-target'));row.classList.add('studio-drop-target')};
  const drop=e=>{
    if(!dragId)return;const row=e.target.closest('[data-activity-id],[data-editor-day]');if(!row)return;e.preventDefault();
    const day=row.dataset.editorDay?Number(row.dataset.editorDay):selected;
    const d=days.find(x=>x.day===day);
    const index=row.dataset.editorDay?d.activities.length:d.activities.findIndex(a=>a.id===row.dataset.activityId)+(e.clientY>row.getBoundingClientRect().top+row.getBoundingClientRect().height/2?1:0);
    const id=dragId;clearDrag();change({type:'move',id,day,index},'Activity moved');selected=day;render();refreshMap();
  };
  holder.addEventListener('click',click);holder.addEventListener('dragstart',dragStart);holder.addEventListener('dragover',dragOver);holder.addEventListener('drop',drop);holder.addEventListener('dragend',clearDrag);
  form.addEventListener('submit',submit);form.elements.place.addEventListener('change',selectPlace);
  render();refreshMap();
  return ()=>{disposed=true;mapSerial++;mapCleanup?.();if(dialog.open)dialog.close();holder.removeEventListener('click',click);holder.removeEventListener('dragstart',dragStart);holder.removeEventListener('dragover',dragOver);holder.removeEventListener('drop',drop);holder.removeEventListener('dragend',clearDrag)};
}
