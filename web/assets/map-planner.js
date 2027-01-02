// Map workspace is loaded only when a traveller opens the map tab.
const googleMapsModule = new URL('./google-maps.js', import.meta.url);
googleMapsModule.search = new URL(import.meta.url).search;
const {googleMapsSearchUrl,googleMapsDayRoutes,googleMapsAnchor,googleMapsPlaceLink}=await import(googleMapsModule.href);
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const point = p => p && Number.isFinite(p.latitude) && Number.isFinite(p.longitude) && Math.abs(p.latitude)<=90 && Math.abs(p.longitude)<=180 ? [p.latitude,p.longitude] : null;
const distance = (a,b) => {const rad=x=>x*Math.PI/180;const h=Math.sin(rad(b[0]-a[0])/2)**2+Math.cos(rad(a[0]))*Math.cos(rad(b[0]))*Math.sin(rad(b[1]-a[1])/2)**2;return 6371.0088*2*Math.asin(Math.sqrt(Math.min(1,h)))};
const km = v => Number.isFinite(v) ? (v<1?Math.round(v*1000)+' m':v.toFixed(1)+' km'):'—';
const minutes = s => {if(!Number.isFinite(s))return '—';const m=Math.round(s/60);return m<60?m+' min':Math.floor(m/60)+'h '+m%60+'m'};
const dateLabel = d => new Date(d+'T12:00:00').toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'});
const colors=['#087e83','#bd6a35','#5265aa','#9a537d','#418456','#a68d39'];
const modeNames={walking:'Walking',driving:'Driving',transit:'Public transport'};
let leafletPromise;
function loadLeaflet(){
 if(globalThis.L)return Promise.resolve(globalThis.L);
 if(leafletPromise)return leafletPromise;
 const base=new URL('./vendor/leaflet/',import.meta.url), version=new URL(import.meta.url).search;
 leafletPromise=Promise.all(['leaflet.css','leaflet.js'].map((file,i)=>new Promise((resolve,reject)=>{
   const node=document.createElement(i?'script':'link'),url=new URL(file,base);url.search=version;
   if(i)node.src=url.href;else{node.rel='stylesheet';node.href=url.href}
   node.onload=resolve;node.onerror=()=>{node.remove();reject(new Error('Map library unavailable.'))};document.head.append(node);
 }))).then(()=>globalThis.L).catch(e=>{leafletPromise=null;throw e});
 return leafletPromise;
}

export async function mountMap(holder,record,{api,persist}){
 const data=record.map_plan;
 if(!data||!Array.isArray(data.days)){holder.innerHTML='<div class="panel"><h2>Map your next journey</h2><p>Generate a fresh trip to get day-by-day maps and optimized stops.</p><a class="btn" href="/plan">Plan a trip</a></div>';return ()=>{}}
 const days=data.days, hotels=data.hotels||[];
 const state=record.map_state||(record.map_state={});
 let dayIndex=days.findIndex(d=>d.day===state.day);
 if(state.day===0)dayIndex=-1;else if(dayIndex<0)dayIndex=Math.max(0,days.findIndex(d=>d.stops.length));
 let mode=['walking','driving','transit'].includes(state.mode)?state.mode:'walking';
 const budgetHotel=record.budget_state?.selected?.stays || record.budget?.groups?.find(g=>g.id==='stays')?.selected_id;
 let baseId=state.base_id??(hotels.some(h=>h.id===budgetHotel)?budgetHotel:(data.default_base_id||'none'));
 let custom=point(state.custom)?state.custom:null;
 let activeStop=null, settingStart=false, expanded=false, route=null, busy=false, message='', destroyed=false, serial=0;
 const config=await api('/api/map/config').catch(()=>({modes:{}}));
 if(!holder.isConnected)return ()=>{};
 if(!state.mode&&!config.modes?.[mode])mode=Object.keys(modeNames).find(m=>config.modes?.[m])||mode;
 holder.innerHTML='<section class="map-workspace"><header class="map-heading"><div><h2>Explore your itinerary</h2><p>See your stops, plan the journey between them.</p></div><button class="btn btn-secondary btn-sm" data-map="expand" aria-expanded="false">Enlarge map ↗</button></header><div class="map-daybar" role="group" aria-label="Choose itinerary day"></div><div class="map-toolbar"><label class="field map-base"><span>Starting point</span><select data-map="base"><option value="none">First attraction</option>'+hotels.map(h=>'<option value="'+esc(h.id)+'">'+esc(h.name)+' · hotel option</option>').join('')+'<option value="custom">Custom start on map</option></select></label><div class="map-mode-group"><span class="map-field-label">Travel mode</span><div class="map-modes" role="group" aria-label="Travel mode">'+Object.entries(modeNames).map(([id,label])=>'<button type="button" data-mode="'+id+'" aria-pressed="false">'+(id==='walking'?'↟':id==='driving'?'▰':'⇄')+' '+label+'</button>').join('')+'</div></div><button type="button" class="btn map-calculate" data-map="calculate">Calculate route →</button></div><div class="map-google-actions" data-map="google"></div><div class="map-layout"><aside class="map-stops-panel"><div data-map="day-info"></div><div class="map-stops" data-map="stops"></div></aside><div class="map-visual"><div class="map-canvas" data-map="canvas" role="region" aria-label="Interactive itinerary map"></div><div class="map-overlay"><button type="button" data-map="pick" class="map-float-btn">Set start</button> <button type="button" data-map="fit" class="map-float-btn">Fit stops</button></div><div class="map-legend"><span><i class="map-key marker"></i> Stops</span><span><i class="map-key hotel"></i> Start</span><span data-map="legend"><i class="map-key line dashed"></i> Straight-line preview</span></div><div class="map-metrics" data-map="metrics"></div></div></div><p class="map-note" data-map="notice" role="status"></p><details class="map-scheduling"><summary>About stop timing and routing</summary><p>'+(data.edited?'Your customized itinerary order is shown.':'Nearby attractions are grouped using '+(data.optimization_mode?esc(modeNames[data.optimization_mode]||data.optimization_mode)+' travel-time estimates':'geographic distance')+' and the order considers regular weekly hours when returned.')+' Suggested visit times are not reservations or holiday-hour confirmation. Route duration excludes sightseeing; check the route and opening hours together before travelling.</p><div data-map="unscheduled"></div></details></section>';
 const q=s=>holder.querySelector(s), work=q('.map-workspace'), canvas=q('[data-map="canvas"]'), baseSelect=q('[data-map="base"]');
 baseSelect.value=baseId;if(!baseSelect.value){baseId='none';baseSelect.value='none'}
 const day=()=>dayIndex===-1?null:days[dayIndex];
 const base=()=>baseId==='custom'&&custom?{name:'Custom starting point',coordinates:custom}:hotels.find(h=>h.id===baseId);
 const stops=()=>day()?day().stops:days.flatMap(d=>d.stops.map(s=>({...s,_day:d.day})));
 const routePoints=()=>[...(base()&&point(base().coordinates)?[base().coordinates]:[]),...stops().map(s=>s.coordinates)].filter(point);
 const save=()=>{Object.assign(state,{day:day()?.day||0,mode,base_id:baseId,custom});record.map_state=state;if(record.id)persist(record)};
 const invalidate=()=>{serial++;route=null;busy=false;message='';activeStop=null};
 let L,map,layers,markers={},resizeObserver,observer,tilesFailed=false;
 try {L=await loadLeaflet()}catch(e){message=e.message}
 if(!holder.isConnected)return ()=>{};
 if(L){
   map=L.map(canvas,{scrollWheelZoom:false,zoomControl:true,attributionControl:true,worldCopyJump:true,maxZoom:19});
   map.attributionControl.setPrefix(false);
   const center=point(data.center)||[20,0];
   map.setView(center,data.center?12:2);
   if(config.tile_url){
     const attr='© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'+(config.tile_attribution?' · '+esc(config.tile_attribution):'');
     const tiles=L.tileLayer(config.tile_url,{attribution:attr,maxZoom:19,keepBuffer:1,noWrap:true}).addTo(map);
     tiles.on('tileerror',()=>{if(!tilesFailed){tilesFailed=true;renderMetrics()}});
   }
   layers=L.layerGroup().addTo(map);
   map.on('click',e=>{if(!settingStart)return;custom={latitude:e.latlng.lat,longitude:e.latlng.lng};settingStart=false;baseId='custom';baseSelect.value='custom';invalidate();save();render(true)});
   resizeObserver=new ResizeObserver(()=>map.invalidateSize({pan:false}));resizeObserver.observe(canvas);
 }else{canvas.innerHTML='<div class="map-no-tiles">Interactive map unavailable. Your stop list remains available.</div>'}
 function fit(){
   if(!map)return;
   const pts=routePoints().map(point).filter(Boolean);
   if(route)for(const line of route.geometry||[])for(const [lon,lat] of line)pts.push([lat,lon]);
   if(pts.length===1)map.setView(pts[0],14,{animate:false});
   else if(pts.length>1)map.fitBounds(L.latLngBounds(pts),{padding:[35,35],maxZoom:15,animate:false});
   else map.setView(point(data.center)||[20,0],data.center?12:2,{animate:false});
 }
 function chooseStop(id){
   activeStop=id;holder.querySelectorAll('[data-stop]').forEach(el=>el.classList.toggle('selected',el.dataset.stop===id));
   const marker=markers[id];if(marker){marker.openPopup();map.panTo(marker.getLatLng(),{animate:!matchMedia('(prefers-reduced-motion: reduce)').matches})}
 }
 function draw(){
   if(!map)return;layers.clearLayers();markers={};
   const b=base(), pts=routePoints().map(point).filter(Boolean);
   if(day()&&pts.length>=2){
     if(route){for(const line of route.geometry||[]){const latlngs=line.map(([lon,lat])=>[lat,lon]);L.polyline(latlngs,{color:'#fff',weight:8,opacity:.9,interactive:false}).addTo(layers);L.polyline(latlngs,{color:'#087e83',weight:4,opacity:1,interactive:false}).addTo(layers)}}
     else L.polyline(pts,{color:'#687e82',weight:3,dashArray:'6 9',opacity:.85,interactive:false}).addTo(layers);
   }
   function marker(p,label,html,color,isBase=false){
     if(!point(p.coordinates))return;
     const icon=L.divIcon({className:'voyage-pin',html:'<span style="--pin:'+color+'" class="'+(isBase?'is-base':'')+'">'+esc(label)+'</span>',iconSize:[36,36],iconAnchor:[18,18],popupAnchor:[0,-18]});
     const pin=L.marker(point(p.coordinates),{icon,title:p.name,alt:p.name,keyboard:true}).addTo(layers).bindPopup(html);
     if(!isBase){markers[p.id]=pin;pin.on('click',()=>chooseStop(p.id))}
   }
   if(b)marker(b,'⌂','<strong>'+esc(b.name)+'</strong><br>Selected starting point<br>'+googleMapsPlaceLink(b,record.brief.destination),'#253f45',true);
   stops().forEach((s,i)=>marker(s,day()?i+1:s._day,'<strong>'+esc(s.name)+'</strong><br>'+esc(s.address||'')+(s.suggested_start?'<br>'+(s.planned_time?'Planned ':'Suggested ')+esc(s.suggested_start):'')+'<br>'+googleMapsPlaceLink(s,record.brief.destination),colors[((day()?.day||s._day||1)-1)%colors.length]));
 }
 function renderMetrics(){
   const current=day(), pts=routePoints().map(point).filter(Boolean), straight=pts.slice(1).reduce((sum,p,i)=>sum+distance(pts[i],p),0);
   q('[data-map="metrics"]').innerHTML='<div><span>'+(!route?'Straight-line distance':'Route distance')+'</span><strong>'+(!current||pts.length<2?'—':km(route?route.distance_m/1000:straight))+'</strong></div><div><span>Travel time</span><strong>'+minutes(route?.duration_s)+'</strong></div><div><span>Mapped stops</span><strong>'+stops().length+'</strong></div>';
   q('[data-map="legend"]').innerHTML=route?'<i class="map-key line"></i> Provider route':'<i class="map-key line dashed"></i> Straight-line preview';
   let msg=message|| (settingStart?'Tap the map to set your starting point.':!current?'Select a day to calculate its route.':!stops().length?'No mapped sightseeing stops for this day.':pts.length<2?'Choose a hotel or custom start to calculate a route to this stop.':!config.modes?.[mode]?'Open Google Maps for this travel mode. The in-app map shows a straight-line preview.':route?route.note+' · '+route.source+' · Checked '+new Date(route.checked_at_utc).toLocaleString():'Select Calculate route for provider distance and travel time. Dotted lines are not directions.');
   if(tilesFailed)msg+=' Some base-map tiles could not load.';
   q('[data-map="notice"]').textContent=msg;
   const btn=q('[data-map="calculate"]');btn.disabled=busy||!current||pts.length<2||pts.length>5||!config.modes?.[mode]||(mode==='transit'&&!data.timezone)||settingStart;btn.textContent=busy?'Calculating…':'Calculate route →';
   if(pts.length>5)q('[data-map="notice"]').textContent+=' Routing supports up to five points (including the start). Map preview remains available.';
   if(mode==='transit'&&!data.timezone)q('[data-map="notice"]').textContent+=' Public transport needs a known destination timezone.';
 }
 function renderGoogle(){
   const current=day(), pts=routePoints(), links=current?googleMapsDayRoutes(pts,mode):[];
   const actions=q('[data-map="google"]'), css='btn btn-secondary btn-sm map-google-button';
   if(links.length){
     const parts=links.length>1;
     actions.innerHTML='<div class="map-google-copy"><strong>'+esc(modeNames[mode])+' in Google Maps</strong>'+
       (parts?'<small>'+ (mode==='transit'?'Open each transport leg in order.':'Open each route part in order.')+'</small>':'')+'</div><div class="map-google-links">'+
       links.map((link,i)=>googleMapsAnchor(link.url,parts?'Open '+(mode==='transit'?'leg ':'part ')+(i+1)+' in Google Maps':'Open in Google Maps',{className:css,ariaLabel:(parts?'Open '+(mode==='transit'?'leg ':'part ')+(i+1):'Open day '+current.day+' route')+' in Google Maps (new tab)'})).join('')+'</div>';
     return;
   }
   // All-days overview and a single located stop open a location, not a fake route.
   const single=current&&pts.length?pts[0]:record.brief.destination;
   const search=googleMapsSearchUrl(single);
   actions.innerHTML=search?'<div class="map-google-copy"><strong>'+ (current&&pts.length?'Explore this location':'Explore '+esc(record.brief.destination))+'</strong><small>'+ (current&&pts.length?'Location pin':'Choose a day for directions between mapped stops.')+'</small></div>'+googleMapsAnchor(search,'Open in Google Maps',{className:css,ariaLabel:'Open location in Google Maps (new tab)'}):'';
 }
 function render(refit=false){
   const current=day(), overview=!current;
   q('.map-daybar').innerHTML='<button type="button" data-day="-1" aria-pressed="'+overview+'" class="'+(overview?'active':'')+'"><strong>All days</strong><small>Overview</small></button>'+days.map((d,i)=>'<button type="button" data-day="'+i+'" class="'+(i===dayIndex?'active':'')+'" aria-pressed="'+(i===dayIndex)+'"><strong>Day '+esc(d.day)+'</strong><small>'+esc(dateLabel(d.date))+'</small></button>').join('');
   holder.querySelectorAll('[data-mode]').forEach(btn=>{const id=btn.dataset.mode;btn.setAttribute('aria-pressed',String(mode===id));btn.classList.toggle('active',mode===id);btn.title=config.modes?.[id]?'Calculate or open Google Maps directions':'Open directions in Google Maps'});
   q('[data-map="day-info"]').innerHTML='<span class="map-date">'+esc(current?dateLabel(current.date):'Trip overview')+'</span><h3>'+esc(current?current.title:record.brief.destination)+'</h3><p>'+stops().length+' mapped '+(stops().length===1?'stop':'stops')+'</p>';
   let previous=base()?.coordinates;
   const list=stops().map((s,i)=>{const a=point(previous),b=point(s.coordinates),leg=route?.legs?.[base()?i:i-1];previous=s.coordinates;
      return '<div class="map-stop-entry"><button type="button" class="map-stop '+(activeStop===s.id?'selected':'')+'" data-stop="'+esc(s.id)+'"><span class="map-stop-number" style="--pin:'+colors[((current?.day||s._day||1)-1)%colors.length]+'">'+(overview?s._day:i+1)+'</span><span class="map-stop-body"><small>'+esc(overview?'Day '+s._day+' · '+s.slot:s.slot)+(s.suggested_start?' · '+esc(s.suggested_start)+(s.planned_time?' planned':' suggested'):'')+'</small><strong>'+esc(s.name)+'</strong><span>'+esc(s.address||'')+'</span><small class="map-hours '+(s.opening_status==='weekly'?'known':'')+'">'+(s.opening_status==='weekly'?'Regular hours: '+esc((s.opening_windows||[]).map(w=>w.join('–')).join(', ')):s.opening_status==='closed'?'Regular hours indicate closed — verify before visiting':'Opening hours not confirmed')+'</small>'+(!overview&&a&&b?'<small class="map-leg">'+(leg?esc(km(leg.distance_m/1000)+' · '+minutes(leg.duration_s)+(leg.modes?' · '+leg.modes.join(' / '):'')):esc(km(distance(a,b))+' straight-line from previous stop'))+'</small>':'')+'</span></button>'+googleMapsPlaceLink(s,record.brief.destination)+'</div>'
   }).join('');
   q('[data-map="stops"]').innerHTML=(base()?'<div class="map-start"><span>⌂</span><div><small>Starting point</small><strong>'+esc(base().name)+'</strong>'+googleMapsPlaceLink(base(),record.brief.destination)+'</div></div>':'')+list+(!list?'<div class="map-empty">No located attractions for this day. Check the itinerary for flexible activities.</div>':'')+(current?.unlocated||[]).map(s=>'<div class="map-unlocated"><strong>'+esc(s.name)+'</strong><small>Location not verified · not included in route</small>'+googleMapsPlaceLink(s,record.brief.destination)+'</div>').join('');
   q('[data-map="unscheduled"]').textContent=data.unscheduled?.length?'Not scheduled: '+data.unscheduled.map(p=>p.name).join(', ')+'. These places could not fit available sightseeing slots.':'';
   canvas.classList.toggle('choosing-start',settingStart);q('[data-map="pick"]').textContent=settingStart?'Cancel selection':'Set start';q('[data-map="pick"]').disabled=!map;draw();renderMetrics();renderGoogle();if(refit)fit();
 }
 async function calculate(){
   if(busy||!day()||routePoints().length<2||routePoints().length>5||!config.modes?.[mode])return;
   const my=++serial;busy=true;route=null;message='';draw();renderMetrics();
   try{
     const result=await api('/api/map/route',{mode,points:routePoints(),departure_date:day().date,departure_time:'09:00',timezone:data.timezone||''});
     if(!destroyed&&serial===my){route=result;message=''}
   }catch(e){if(!destroyed&&serial===my)message='In-app directions are not available for these stops. Open Google Maps instead.'}
   finally{if(!destroyed&&serial===my){busy=false;render(true)}}
 }
 const click=e=>{
   const btn=e.target.closest('button');if(!btn||!holder.contains(btn))return;
   if(btn.hasAttribute('data-day')){dayIndex=Number(btn.dataset.day);settingStart=false;invalidate();save();render(true);q('[data-day="'+dayIndex+'"]')?.scrollIntoView({block:'nearest',inline:'nearest',behavior:'auto'});return}
   if(btn.dataset.mode){mode=btn.dataset.mode;invalidate();save();render();return}
   if(btn.dataset.stop){chooseStop(btn.dataset.stop);return}
   if(btn.dataset.map==='calculate')calculate();
   if(btn.dataset.map==='fit')fit();
   if(btn.dataset.map==='pick'&&map){settingStart=!settingStart;invalidate();render();btn.textContent=settingStart?'Cancel selection':'Set start'}
   if(btn.dataset.map==='expand'){expanded=!expanded;work.classList.toggle('map-expanded',expanded);btn.setAttribute('aria-expanded',String(expanded));btn.textContent=expanded?'Restore layout ↙':'Enlarge map ↗';requestAnimationFrame(()=>{map?.invalidateSize();fit()})}
 };
 const change=e=>{if(e.target!==baseSelect)return;baseId=baseSelect.value;settingStart=baseId==='custom'&&!custom;invalidate();save();render(true)};
 holder.addEventListener('click',click);holder.addEventListener('change',change);
 // Choosing Custom again lets users change a previously saved custom point.
 if(custom&&baseId==='custom')settingStart=false;
 const cleanup=()=>{if(destroyed)return;destroyed=true;serial++;resizeObserver?.disconnect();observer?.disconnect();map?.remove();holder.removeEventListener('click',click);holder.removeEventListener('change',change)};
 observer=new MutationObserver(()=>{if(!holder.isConnected)cleanup()});observer.observe(document.body,{childList:true,subtree:true});
 render(true);
 return cleanup;
}
