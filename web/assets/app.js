// Use the same content-based build version for the entrypoint and its dependency.
const assetVersion = new URL(import.meta.url).search;
const motionUrl = new URL('./home-motion.js', import.meta.url);
motionUrl.search = assetVersion;
const { initHero, initDestinationSuggestions, initHomeReveal } = await import(motionUrl.href);
const budgetUrl = new URL('./budget.js', import.meta.url);
budgetUrl.search = assetVersion;
const loadBudget = () => import(budgetUrl.href);
const mapUrl = new URL("./map-planner.js", import.meta.url);
mapUrl.search = assetVersion;
const loadMap = () => import(mapUrl.href);
const main = document.querySelector('#main');
const menu = document.querySelector('#menu-toggle');
menu.addEventListener('click', () => {
  const open = document.querySelector('#navigation').classList.toggle('open');
  menu.setAttribute('aria-expanded', String(open));
});
const catalogResponse = await fetch('/assets/destinations.json'+assetVersion,{cache:'no-cache'});
const destinations = await catalogResponse.json();
const categories = ['All','Domestic','International','Nature','Culture','Beaches'];
const inCategory = (d,f) => f==='All'||d.type===f||d.themes.includes(f);

const tools = [
  ['flights','✈','Flights','Find and compare flight search snapshots.'],
  ['stays','⌂','Stays','Compare accommodation rates and amenities.'],
  ['experiences','◎','Experiences','Discover attractions, parks and local restaurants.'],
  ['weather','☀','Weather','Check current conditions and available forecasts.'],
  ['routes','↝','Road routes','Estimate road distances and driving durations.'],
  ['plan','✦','Trip planner','Bring the whole journey together in one plan.'],
];
const esc = value => String(value ?? 'Not provided').replace(/[&<>"']/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
const photo = d => '/assets/photos/'+d.id+'.jpg';
const query = new URLSearchParams(location.search);
const path = location.pathname.replace(/\/$/, '') || '/';
const heroExtras = path==='/'
 ? await fetch('/assets/hero-photos.json'+assetVersion,{cache:'no-cache'}).then(r=>r.ok?r.json():[]).catch(()=>[])
 : [];

const textMoney = n => typeof n === 'number' && Number.isFinite(n) ? new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0}).format(n) : (n ?? 'Not provided');
const localDate = delta => {const d=new Date();d.setDate(d.getDate()+delta); return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const ymd = val => /^\d{4}-\d{2}-\d{2}$/.test(val || '') ? val : '';
const today = localDate(0);
const interestOptions = ['Nature','Local food','Culture','Beaches','History','Museums','Shopping','Photography'];
const sourceLink = url => {try {const parsed=new URL(url);return parsed.protocol==='https:'&&!parsed.username&&!parsed.password ? parsed.href : null}catch{return null}};
// Credits stay attached to the individual photograph, not a separate website page.
const photoInfoButton = (d, hero=false) => '<button type="button" class="photo-info-button" data-photo-info="'+esc(d.id)+'" '+(hero?'data-hero-credit ':'')+'aria-label="About this photo" aria-haspopup="dialog" title="About this photo"><span aria-hidden="true">i</span></button>';
function openPhotoInfo(id){
 const d=[...destinations,...heroExtras].find(photo=>photo.id===id);
 if(!d)return;
 let dialog=document.querySelector('#photo-info-dialog');
 if(!dialog){
  dialog=document.createElement('dialog');
  dialog.id='photo-info-dialog';
  dialog.className='photo-info-dialog';
  dialog.setAttribute('aria-labelledby','photo-info-title');
  document.body.append(dialog);
  dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()});
 }
 const source='https://commons.wikimedia.org/wiki/File:'+encodeURIComponent(d.file);
 const title=d.file.replace(/_/g,' ').replace(/\.[^.]+$/,'');
 dialog.innerHTML='<div class="photo-info-content"><button type="button" class="photo-info-close" aria-label="Close photo information" autofocus>×</button><h2 id="photo-info-title">'+esc(d.label||d.name)+'</h2><p>Photograph by <strong>'+esc(d.credit)+'</strong></p><p><a href="'+esc(source)+'" target="_blank" rel="noopener noreferrer">'+esc(title)+'</a> · <a href="'+esc(d.licenseUrl)+'" target="_blank" rel="noopener noreferrer">'+esc(d.license)+'</a></p><small>Wikimedia Commons · Resized and cropped for display.</small></div>';
 dialog.querySelector('.photo-info-close').addEventListener('click',()=>dialog.close());
 if(!dialog.open)dialog.showModal();
}
main.addEventListener('click',e=>{
 const trigger=e.target.closest('[data-photo-info]');
 if(trigger)openPhotoInfo(trigger.dataset.photoInfo);
});
const pageHead = (title,desc) => '<div class="page-head"><span class="breadcrumb"><a href="/">Home</a> / '+esc(title)+'</span><h1>'+esc(title)+'</h1><p>'+esc(desc)+'</p></div>';
function field(label,name,value='',type='text',attrs='') {return '<label class="field"><span>'+esc(label)+'</span><input name="'+name+'" type="'+type+'" value="'+esc(value)+'" '+attrs+'></label>'}
function selectField(label,name,options,value) {return '<label class="field"><span>'+esc(label)+'</span><select name="'+name+'">'+options.map(x=>'<option '+(x===value?'selected':'')+'>'+esc(x)+'</option>').join('')+'</select></label>'}
function card(d,selected="All"){return '<a class="destination-card" href="/destinations/'+esc(d.id)+'"><img src="'+photo(d)+'" alt="'+esc(d.name+' destination photograph')+'" loading="lazy" decoding="async"><span class="card-flag">'+esc(d.type)+'</span><div class="card-info"><div><span class="card-country">'+esc(d.country)+' · '+esc(d.themes.includes(selected)?selected:d.theme)+'</span><h3>'+esc(d.name)+'</h3><p>'+esc(d.tag)+'</p></div><span class="circle-arrow" aria-hidden="true">↗</span></div></a>'}
function filterCards() {
 const buttons = main.querySelectorAll('[data-filter]');
 const grid=main.querySelector('#destination-grid');
 const search=main.querySelector('#destination-search');
 const resultCount=main.querySelector('#destination-count');
 const clear=main.querySelector('#clear-destinations');
 let filter='All';
 const normalize=v=>String(v).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 function update(){
  const terms=normalize(search?.value||'').trim().split(/\s+/).filter(Boolean);
  const searchMatches=destinations.filter(d=>terms.every(t=>normalize([d.name,d.country,d.city,d.tag,d.type,...d.themes,...d.things,...d.aliases].join(' ')).includes(t)));
  buttons.forEach(b=>{const n=searchMatches.filter(d=>inCategory(d,b.dataset.filter)).length;const count=b.querySelector('.chip-count');if(count)count.textContent=n;const on=b.dataset.filter===filter;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on));});
  const matches=searchMatches.filter(d=>inCategory(d,filter));
  const list=path==='/'?matches.slice(0,5):matches;
  if(resultCount)resultCount.textContent=matches.length+' '+(matches.length===1?'destination':'destinations')+' found';
  if(clear)clear.hidden=!terms.length&&filter==='All';
  grid.innerHTML=list.length?list.map(d=>card(d,filter)).join(''):'<div class="destination-empty"><h3>No matching destinations</h3><p>Try another city, country or interest, or clear your filters.</p><button class="btn btn-secondary" type="button" id="reset-empty">Clear filters</button></div>';
  grid.querySelector('#reset-empty')?.addEventListener('click',reset);
 }
 function reset(){filter='All';if(search)search.value='';update();}
 buttons.forEach(b=>b.addEventListener('click',()=>{filter=b.dataset.filter;update()}));
 search?.addEventListener('input',update);clear?.addEventListener('click',reset);update();
}
function filters(){return '<div class="filter-row" role="group" aria-label="Destination categories">'+categories.map((f,i)=>'<button class="chip '+(!i?'active':'')+'" data-filter="'+f+'" aria-pressed="'+(!i)+'">'+f+' <span class="chip-count">'+destinations.filter(d=>inCategory(d,f)).length+'</span></button>').join('')+'</div>'}
function toolCards(){return tools.map(([id,icon,title,description])=>'<a class="tool-card" href="/'+id+'"><span class="tool-icon" aria-hidden="true">'+icon+'</span><h3>'+title+'</h3><p>'+description+'</p><span class="link-arrow">Explore tool ↗</span></a>').join('')}
function home(){
 // All 18 destination photos plus new alternate views, in a varied sequence.
 const sequence = [
  'vietnam','switzerland','london-night','maldives','jaipur','bali',
  'japan','agra','seychelles','ladakh','paris','andaman','london',
  'kerala','phuket','udaipur','alpine-valley','goa','kashmir','maldives-beach','varanasi'
 ];
 const labels = {vietnam:'Ha Long Bay',switzerland:'Swiss Alps',japan:'Mount Fuji'};
 const featured = sequence.map(id=>{
  const extra=heroExtras.find(x=>x.id===id);
  const d=destinations.find(x=>x.id===(extra?.destination||id));
  return d?{d,label:extra?.label||labels[id]||d.name,asset:id,credit:extra||d}:null;
 }).filter(Boolean);
 const first=featured[0];
 main.classList.add('home-page');
 main.innerHTML=`
 <div class="wrap home-top">
  <section class="hero cinematic-hero" aria-label="Featured travel destinations">
   <div class="hero-slides" aria-hidden="true">
    <div class="hero-slide is-active is-initial" data-hero-photo data-slide-asset="${esc(first.asset)}"><img src="/assets/photos/${esc(first.asset)}.jpg" alt="" fetchpriority="high" decoding="async"></div>
    <div class="hero-slide" data-hero-photo><img alt="" decoding="async"></div>
   </div>
   <div class="hero-shade" aria-hidden="true"></div>
   <div class="hero-copy">
    <span class="eyebrow">Explore with freedom</span>
    <h1>Every journey<br>begins with <em>you.</em></h1>
    <p>Find places you’ll love, compare live travel options and build a trip that feels entirely your own.</p>
    <div class="hero-actions"><a class="btn btn-accent" href="/plan">Create my itinerary ↗</a><a class="hero-explore" href="#home-discover">Explore destinations <span aria-hidden="true">↓</span></a></div>
   </div>
   <div class="hero-destination" aria-live="off">
    <span class="hero-destination-category" data-hero-category>${esc(first.d.country+' · '+first.d.theme)}</span>
    <div class="hero-destination-title"><strong data-hero-location>${esc(first.label)}</strong>${photoInfoButton(first.credit,true)}</div>
   </div>
  </section>
  <form class="quick-search home-search" action="/plan" method="get">
   ${field('From','origin','Indore','text','required maxlength="120"')}
   <div class="home-destination-field"><label class="field"><span>Where to?</span><input name="destination" required maxlength="120" placeholder="e.g. Jaipur, Bali" autocomplete="off" role="combobox" aria-autocomplete="list" aria-controls="home-destination-options" aria-expanded="false"></label><div id="home-destination-options" class="home-suggestions" role="listbox" aria-label="Suggested destinations" hidden></div></div>
   ${field('Departure','departure',localDate(7),'date','required min="'+today+'"')}
   <button class="btn" type="submit">Start planning ↗</button>
  </form>
  <div class="trust-row"><span>Source-backed searches</span><span>Flexible trip planning</span><span>No booking commitment</span></div>
 </div>
 <section class="section wrap home-discovery" id="home-discover" data-home-reveal>
  <div class="section-heading"><div><span class="eyebrow">Find your next escape</span><h2>Places worth exploring</h2><p>From weekend getaways to journeys across borders.</p></div><a class="link-arrow" href="/destinations">All destinations ↗</a></div>
  ${filters()}<div class="cards" id="destination-grid"></div>
 </section>
 <section class="soft-section home-feature"><div class="wrap feature-band" data-home-reveal>
  <div class="home-feature-photo"><img src="/assets/photos/kerala.jpg" alt="Houseboat on the Kerala backwaters" loading="lazy" decoding="async">${photoInfoButton(destinations.find(d=>d.id==='kerala'))}</div>
  <div><span class="eyebrow">Travel your way</span><h2>One plan. All the details.</h2><p>Tell us what matters, then explore available routes, stays, experiences and weather in one place.</p><div class="steps"><div class="step"><b>1</b><p>Choose your destination, dates and budget.</p></div><div class="step"><b>2</b><p>Compare evidence from independent live searches.</p></div><div class="step"><b>3</b><p>Refine your itinerary and save it for later.</p></div></div><a href="/plan" class="btn">Build a trip ↗</a></div>
 </div></section>
 <section class="section wrap home-tools" data-home-reveal><div class="section-heading"><div><h2>Everything for the journey</h2><p>Search one travel component or create an entire itinerary.</p></div></div><div class="grid-3">${toolCards()}</div></section>`;
 initHero(main.querySelector('.cinematic-hero'),featured);
 filterCards();
 initDestinationSuggestions(main.querySelector('.home-search'),destinations);
 initHomeReveal(main);
}

function destinationList(){
 main.innerHTML='<div class="wrap">'+pageHead('Explore destinations','Find the kind of journey that speaks to you.')+'<div class="destination-search-bar"><label class="field"><span>Find a destination</span><input type="search" id="destination-search" placeholder="Search cities, countries or interests" autocomplete="off"></label></div>'+filters()+'<div class="destination-results-top"><span id="destination-count" role="status"></span><button type="button" id="clear-destinations" class="clear-filters" hidden>Clear filters</button></div><div class="cards explore-cards" id="destination-grid"></div><div class="section"><p class="muted">These curated destinations are inspiration. Use the trip planner to search any city supported by travel providers.</p><a href="/plan" class="btn">Plan another destination ↗</a></div></div>';
 filterCards();
}
function destinationDetail(d){
 main.innerHTML='<div class="wrap"><div class="page-head" style="padding-bottom:0"><span class="breadcrumb"><a href="/">Home</a> / <a href="/destinations">Destinations</a> / '+esc(d.name)+'</span></div><div class="destination-hero"><img src="'+photo(d)+'" alt="'+esc(d.name+' photograph')+'"><div><span>'+esc(d.country+' · '+d.themes.join(' · '))+'</span><h1>'+esc(d.name)+'</h1><p>'+esc(d.description)+'</p></div>'+photoInfoButton(d)+'</div><div class="detail-grid"><div><div class="panel"><h2>Make it yours</h2><p class="muted">Ideas to shape your trip. Availability, admission and opening hours require live verification.</p><div class="grid-3">'+d.things.map(t=>'<div class="step-card"><h3>'+esc(t)+'</h3></div>').join('')+'</div></div><div class="panel"><h2>Explore before you go</h2><p class="muted">Search current providers for this destination.</p><div class="filter-row"><a class="btn btn-secondary" href="/experiences?destination='+encodeURIComponent(d.city)+'">Experiences</a><a class="btn btn-secondary" href="/stays?destination='+encodeURIComponent(d.city)+'">Stays</a><a class="btn btn-secondary" href="/weather?destination='+encodeURIComponent(d.city)+'">Weather</a></div></div></div><aside class="panel summary"><span class="eyebrow">Your itinerary</span><h2>Ready for '+esc(d.name)+'?</h2><p>Choose your preferred pace and travel dates, then fetch source-backed options.</p><a class="btn" href="/plan?destination='+encodeURIComponent(d.city)+'">Customize my trip ↗</a></aside></div></div>';
}
async function api(url,body) {
 const res=await fetch(url,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 let data;try{data=await res.json()}catch{throw new Error('The server returned an unreadable response.')}
 if(!res.ok){const detail=data.detail;throw new Error(typeof detail==='string'?detail:Array.isArray(detail)?detail.map(d=>d.msg).join('; '):'Request failed. Try again.')}
 return data;
}
function loading(target,text){target.innerHTML='<div class="loading" role="status"><span class="spinner" aria-hidden="true"></span><div><strong>'+esc(text)+'</strong><p class="muted" style="margin:5px 0 0">Provider checks run together; AI personalization may take a little longer.</p></div></div>'}
function error(target,msg){target.innerHTML='<div class="notice error" role="alert">'+esc(msg)+'</div>'}
function planPage(){
 const origin=query.get('origin')||'Indore',dest=query.get('destination')||'';
 const depart=ymd(query.get('departure'))||localDate(7);
 const endDate=new Date(depart+'T12:00:00');endDate.setDate(endDate.getDate()+4);
 const end=[endDate.getFullYear(),String(endDate.getMonth()+1).padStart(2,'0'),String(endDate.getDate()).padStart(2,'0')].join('-');
 main.innerHTML='<div class="wrap">'+pageHead('Design your trip','Set your dates and preferences. VoyageGraph checks available travel data and assembles your journey.')+'<div class="planner-layout"><form id="plan-form" class="panel"><div class="form-section"><h2>Where are you headed?</h2><div class="form-grid">'+field('Departure city','origin',origin,'text','required maxlength="120"')+field('Destination city','destination',dest,'text','required maxlength="120" placeholder="e.g. Jaipur"')+field('Departure','departure',depart,'date','required min="'+today+'"')+field('Return','return_date',end,'date','required min="'+today+'"')+field('Travelers (adults)','travelers',2,'number','required min="1" max="9"')+field('Total target budget (₹)','budget_inr',80000,'number','required min="1000" max="10000000" step="1000"')+field('Emergency reserve (%)','reserve_percent',10,'number','required min="0" max="50" step="1"')+'</div></div><div class="form-section"><h2>Your travel style</h2><p>Select interests and the pace that works for you.</p><div class="interest-select">'+interestOptions.map((v,i)=>'<input type="checkbox" id="interest-'+i+'" name="interests" value="'+esc(v)+'" '+(i<2?'checked':'')+'><label for="interest-'+i+'">'+esc(v)+'</label>').join('')+'</div><div class="form-grid">'+selectField('Travel pace','pace',['Balanced','Relaxed','Active'],'Balanced')+'<label class="field full"><span>Additional preferences</span><textarea name="notes" maxlength="1000" placeholder="E.g. accessible activities, vegetarian meals"></textarea></label><label class="check full"><input name="include_route" type="checkbox" disabled>Compare road distance (optional)</label><p class="full muted" id="route-status">Checking driving route availability…</p><label class="check full"><input name="ai_draft" type="checkbox" id="ai-draft">Personalize my itinerary with AI</label><p class="full muted" id="ai-status">Checking personalization availability…</p><button type="submit" class="btn full">Generate my trip ↗</button></div></div></form><aside class="panel summary" aria-label="Trip summary"><span class="eyebrow">Trip overview</span><h2 id="summary-destination">Your next journey</h2><div class="summary-line">Duration <strong id="summary-days">—</strong></div><div class="summary-line">Travelers <strong id="summary-travelers">2</strong></div><div class="summary-line">Target budget <strong id="summary-budget">₹80,000</strong></div><p style="margin-top:15px">Searches cover flights, hotels, weather, places, research and budget. Missing providers are clearly marked.</p></aside></div><section id="results" class="result-area" aria-live="polite"></section></div>';
 const form=main.querySelector('#plan-form'),result=main.querySelector('#results');
 const update=()=>{const f=new FormData(form);main.querySelector('#summary-destination').textContent=f.get('destination')||'Your next journey';const days=Math.round((Date.parse(f.get('return_date'))-Date.parse(f.get('departure')))/86400000)+1;main.querySelector('#summary-days').textContent=Number.isFinite(days)&&days>0?days+' days':'—';main.querySelector('#summary-travelers').textContent=f.get('travelers');main.querySelector('#summary-budget').textContent=textMoney(Number(f.get('budget_inr')))};
 form.addEventListener('input',update);update();
 api('/api/health').then(s=>{main.querySelector('#ai-draft').disabled=!s.providers.groq;main.querySelector('#ai-draft').checked=s.providers.groq;form.elements.include_route.disabled=!s.providers.osrm;main.querySelector('#route-status').textContent=s.providers.osrm?'Road routing is available; enable only for a driving trip.':'Driving routes are currently unavailable. You can still plan your trip.';main.querySelector('#ai-status').textContent=s.providers.groq?'AI personalization enabled; complete day cards are always available.':'AI personalization is currently unavailable. You can still create an itinerary.'}).catch(()=>{main.querySelector('#ai-status').textContent='Personalization availability could not be checked.';main.querySelector('#route-status').textContent='Driving route availability could not be checked.'});
 form.addEventListener('submit',async e=>{
  e.preventDefault();const f=new FormData(form),btn=form.querySelector('button[type=submit]');const body={origin:f.get('origin'),destination:f.get('destination'),departure:f.get('departure'),return_date:f.get('return_date'),travelers:Number(f.get('travelers')),budget_inr:Number(f.get('budget_inr')),reserve_percent:Number(f.get('reserve_percent')),interests:f.getAll('interests').join(', ')||'Sightseeing',pace:f.get('pace'),notes:f.get('notes'),include_route:f.has('include_route'),ai_draft:f.has('ai_draft')};
  btn.disabled=true;loading(result,'Checking your travel options…');result.scrollIntoView({behavior:'smooth',block:'start'});
  try{const record=await api('/api/plan',body);record.id=globalThis.crypto?.randomUUID?.()||String(Date.now());record.created_at=new Date().toISOString();record.refinements=[];showPlan(result,record)}catch(err){error(result,err.message)}finally{btn.disabled=false}
 });
}
function searchPage(kind){
 const [,icon,title,description]=tools.find(x=>x[0]===kind);
 let fields='';
 if(kind==='flights'||kind==='routes')fields+=field('Origin','origin',query.get('origin')||'Indore','text','required maxlength="120"');
 fields+=field(kind==='weather'?'City':'Destination','destination',query.get('destination')||(kind==='routes'?'Bhopal':'Goa'),'text','required maxlength="120"');
 if(kind==='flights'||kind==='stays')fields+=field(kind==='stays'?'Check-in':'Departure','departure',localDate(7),'date','required min="'+today+'"');
 if(kind==='stays')fields+=field('Check-out','return_date',localDate(11),'date','required min="'+today+'"');
 if(kind==='flights'||kind==='stays')fields+=field('Travelers (adults)','travelers',2,'number','required min="1" max="9"')+field(kind==='stays'?'Max nightly price (₹; 0 = any)':'Max fare (₹; 0 = any)','max_price',0,'number','min="0" max="10000000"');
 if(kind==='experiences')fields+=selectField('Category','category',['attractions','restaurants','parks','museums'],'attractions');
 main.innerHTML='<div class="wrap">'+pageHead(title,description)+'<div class="panel tool-search"><span class="tool-icon">'+icon+'</span><form id="search-form" class="form-grid">'+fields+'<button type="submit" class="btn full">Search live data ↗</button></form></div><section id="results" class="result-area" aria-live="polite"></section></div>';
 const form=main.querySelector('#search-form'),result=main.querySelector('#results');
 if(kind==='routes'){const btn=form.querySelector('button');btn.disabled=true;api('/api/health').then(s=>{btn.disabled=!s.providers.osrm;if(!s.providers.osrm)result.innerHTML='<div class="notice"><strong>Driving routes are currently unavailable</strong><p>You can still search flights, stays and other travel options.</p></div>'}).catch(()=>error(result,'Could not check driving route availability.'));}
 form.addEventListener('submit',async e=>{e.preventDefault();const f=new FormData(form),body=Object.fromEntries(f.entries()),btn=form.querySelector('button');if(body.travelers)body.travelers=Number(body.travelers);if(body.max_price)body.max_price=Number(body.max_price);btn.disabled=true;loading(result,'Searching travel options…');try{const data=await api('/api/search/'+kind,body);result.innerHTML='<h2>Search results</h2>'+data.evidence.map(renderAgent).join('');result.scrollIntoView({behavior:'smooth',block:'start'})}catch(err){error(result,err.message)}finally{btn.disabled=false}});
}
function source(data){return data.source?'<p class="source">'+esc(data.source)+' · Checked '+esc(data.checked_at_utc||'at search time')+'</p>':''}
function safeAnchor(url,label){const good=sourceLink(url);return good?'<a href="'+esc(good)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>':''}
function mapLink(lat,lon){return (typeof lat==='number'&&typeof lon==='number'&&Math.abs(lat)<=90&&Math.abs(lon)<=180)?safeAnchor('https://www.openstreetmap.org/?mlat='+lat+'&mlon='+lon+'#map=14/'+lat+'/'+lon,'View on map'):''}
function renderAgent(item){
 const d=item.result||{};let html='<h3 class="agent-header">'+esc(item.agent)+'</h3>';
 if(item.status!=='success')return html+providerIssue(item);
 html+=source(d);
 const card=(content)=>'<div class="result-card">'+content+'</div>';
 const note=d.verification_note||d.note;
 switch(item.tool){
 case 'search_flights':
  html+=(d.offers||[]).map(o=>card('<div class="result-row"><div><h3>'+esc((o.airlines||[]).join(', ')||'Airline not provided')+'</h3><p>'+esc(o.departure?.id)+' → '+esc(o.arrival?.id)+' · '+esc(o.stops)+' stops · '+esc(o.duration_minutes)+' min</p><p>'+esc(o.departure?.time)+' → '+esc(o.arrival?.time)+'</p></div><div class="price">'+esc(textMoney(o.price_inr))+'</div></div>')).join('')||'<p class="muted">No flight offers were returned.</p>';break;
 case 'search_hotels':
  html+=(d.hotels||[]).map(o=>card('<div class="result-row"><div><h3>'+esc(o.name)+'</h3><p>Rating: '+esc(o.rating)+' · Reviews: '+esc(o.reviews)+'</p><p>'+esc((o.amenities||[]).join(', ')||'Amenities not provided')+'</p></div><div><div class="price">'+esc(o.nightly_rate)+'</div><p>Per night · total '+esc(o.total_rate)+'</p></div></div>')).join('')||'<p class="muted">No stays returned.</p>';break;
 case 'search_local_places':
  html+=(d.places||[]).map(o=>card('<h3>'+esc(o.name)+'</h3><p>'+esc(o.address)+'</p><p>Rating: '+esc(o.rating)+' · Reviews: '+esc(o.reviews)+'</p>'+mapLink(o.coordinates?.latitude,o.coordinates?.longitude))).join('')||'<p class="muted">No matching places returned.</p>';break;
 case 'search_destination_guides':
  html+=(d.results||[]).map(o=>card('<h3>'+esc(o.title)+'</h3><p>'+esc(o.snippet)+'</p>'+safeAnchor(o.url,'Read source'))).join('')||'<p class="muted">No research results returned.</p>';break;
 case 'get_weather_forecast':
  html+=card('<h3>'+esc(d.location?.name)+', '+esc(d.location?.country)+'</h3><div class="price">'+esc(d.current?.temperature_2m)+' °C</div><p>Current temperature; forecasts may change.</p>');
  if(d.forecast?.length)html+='<table class="data-table"><thead><tr><th>Date</th><th>Low °C</th><th>High °C</th><th>Rain probability %</th></tr></thead><tbody>'+d.forecast.map(o=>'<tr><td>'+esc(o.date)+'</td><td>'+esc(o.min_c)+'</td><td>'+esc(o.max_c)+'</td><td>'+esc(o.precipitation_probability_percent)+'</td></tr>').join('')+'</tbody></table>';break;
 case 'get_driving_route':
  html+=card('<h3>'+esc(d.origin?.name)+' → '+esc(d.destination?.name)+'</h3><div class="metrics"><div class="metric"><small>Distance</small><strong>'+esc(d.distance_km)+' km</strong></div><div class="metric"><small>Estimated drive</small><strong>'+esc(d.duration_minutes)+' min</strong></div></div><p>Origin: '+mapLink(d.origin?.latitude,d.origin?.longitude)+' · Destination: '+mapLink(d.destination?.latitude,d.destination?.longitude)+'</p>');break;
 case 'create_itinerary':
  html+='<p class="muted">Planning skeleton; verify exact locations and timings.</p>'+(d.itinerary||[]).map(day=>'<details class="itinerary-day" '+(day.day===1?'open':'')+'><summary>Day '+esc(day.day)+' · '+esc(day.theme)+'</summary><p><strong>Morning:</strong> '+esc(day.morning)+'</p><p><strong>Afternoon:</strong> '+esc(day.afternoon)+'</p><p><strong>Evening:</strong> '+esc(day.evening)+'</p></details>').join('');break;
 case 'calculate_trip_budget':{
  const total=Number(d.on_trip_budget_inr)||0;html+=card('<h3>On-trip allowance</h3><div class="price">'+esc(textMoney(total))+'</div><p>65% of target budget allocated on-trip, rounded down. Intercity transport is excluded.</p>'+Object.entries(d.suggested_split_inr||{}).map(([k,v])=>'<div class="budget-line"><span>'+esc(k.replaceAll('_',' '))+'</span><div class="bar"><span style="width:'+Math.min(100,Math.max(0,total?100*Number(v)/total:0))+'%"></span></div><strong>'+esc(textMoney(v))+'</strong></div>').join(''));break;}
 default:html+=card('<pre class="draft-text">'+esc(JSON.stringify(d,null,2))+'</pre>');
 }
 return html+(note?'<p class="source">'+esc(note)+'</p>':'');
}
function savedTrips(){try{const data=JSON.parse(localStorage.getItem('voyagegraph.trips.v1')||'[]');return Array.isArray(data)?data:[]}catch{return []}}
function persistTrips(trips){try{localStorage.setItem('voyagegraph.trips.v1',JSON.stringify(trips));return true}catch{return false}}
function exportTrip(record){const blob=new Blob([JSON.stringify(record,null,2)],{type:'application/json'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='voyagegraph-trip.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}

function resolutionFor(item){
 const d=item.result||{},msg=String(d.error||'').toLowerCase();
 if(d.resolution)return d.resolution;
 if(/401|403|unauthoriz|invalid.*key|forbidden/.test(msg))return 'Check this provider API key and account permissions.';
 if(/429|quota|rate.limit/.test(msg))return 'Check provider quota or retry after the rate limit resets.';
 if(/forecast|16.day|date range/.test(msg)&&item.agent==='Weather')return 'Try again closer to the trip dates; forecasts are limited to the provider horizon.';
 if(/timed out|timeout/.test(msg))return 'Retry later or check the server connection to the provider.';
 if(/osrm/.test(msg))return 'Check the authorized OSRM endpoint, or leave road routing turned off.';
 return 'Check the server logs and provider configuration, then retry this search.';
}
function providerIssue(item){const d=item.result||{};return '<div class="provider-issue"><span class="issue-state '+(item.status==='skipped'?'skipped':'')+'">'+(item.status==='skipped'?'Not configured':'Unavailable')+'</span><div><strong>'+esc(item.agent)+'</strong><p>'+esc(d.error||'No verified data returned.')+'</p><small>'+esc(resolutionFor(item))+'</small></div></div>'}
function providerSummary(evidence){
 const issues=evidence.filter(x=>x.status!=='success');
 if(!issues.length)return '';
 const optional=issues.filter(x=>x.optional).length;
 return '<details class="provider-summary"><summary><span><strong>'+ (issues.length-optional?esc(issues.length-optional)+' checks need attention':'Optional road routing skipped')+'</strong><small>Available results are still shown. View specific reasons and fixes.</small></span><span aria-hidden="true">⌄</span></summary><div class="provider-issues">'+issues.map(providerIssue).join('')+'</div></details>';
}
function formatDayDate(date){const d=new Date(date+'T12:00:00');return Number.isNaN(d.getTime())?date:d.toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short'});}
function renderItinerary(record){
 const draft=record.draft;
 if(!draft||!Array.isArray(draft.days))return '<div class="notice">This trip was saved in an older format. Generate a new trip for complete day cards.</div>'+record.evidence.filter(x=>x.agent==='Itinerary').map(renderAgent).join('');
 const days=draft.days;
 return '<section class="journey"><div class="journey-heading"><div><span class="eyebrow">Day by day</span><h2>Your journey, at a glance</h2><p>'+esc(record.brief.pace)+' pace · '+esc(record.brief.interests)+'</p></div><div class="journey-count"><strong>'+days.length+'</strong><span>days planned</span></div></div><div class="journey-meta"><span class="itinerary-tag">'+(draft.ai_days?esc(draft.ai_days)+' days AI-personalized · '+esc(draft.fallback_days||0)+' exploration days suggested':'Suggested itinerary')+'</span><span>Travel days remain flexible. Check availability before visiting.</span></div><nav class="day-jumps" aria-label="Jump to itinerary day">'+days.map(d=>'<button type="button" data-day-jump="'+esc(d.day)+'">Day '+esc(d.day)+'</button>').join('')+'</nav><div class="journey-days">'+days.map(d=>'<article class="journey-day" id="journey-day-'+esc(d.day)+'"><header class="day-header"><div class="day-index"><small>DAY</small><strong>'+String(d.day).padStart(2,'0')+'</strong></div><div><span class="day-date">'+esc(formatDayDate(d.date))+'</span><h3>'+esc(d.title)+'</h3></div><span class="day-type">'+(d.personalized?'AI suggestion':d.day===1||d.day===days.length?'Travel day':'Suggested')+'</span></header><div class="day-activities">'+d.activities.map((a,i)=>'<div class="day-activity"><div class="day-slot"><span aria-hidden="true">'+['☀','◐','☾'][i]+'</span><small>'+esc(a.slot)+'</small></div><div class="activity-content"><h4>'+esc(a.title)+'</h4><p>'+esc(a.detail)+'</p>'+(a.place?'<div class="activity-source"><span class="found-tag">Found in '+esc(a.place.source)+'</span>'+ (a.place.address?'<span>'+esc(a.place.address)+'</span>':'')+mapLink(a.place.coordinates?.latitude,a.place.coordinates?.longitude)+'</div>':'')+'</div></div>').join('')+'</div></article>').join('')+'</div></section>';
}
function readableMarkdown(value){
 // Escape first: no HTML from the model is ever interpreted.
 return esc(value).split(/\r?\n/).map(line=>{
  if(/^\s*\|?\s*:?-{3,}/.test(line))return '';
  const t=line.replace(/^#{1,6}\s+(.+)$/,'<h4>$1</h4>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
  if(t.startsWith('<h4>'))return t;
  if(/^\|/.test(t))return '<div class="refine-row">'+t.split('|').filter(x=>x.trim()).map(x=>'<span>'+x.trim()+'</span>').join('')+'</div>';
  return t.trim()?'<p>'+t.replace(/^\s*[-*]\s+/,'• ').replace(/^&gt;\s*/,'')+'</p>':'';
 }).join('');
}

function showPlan(target,record){
 const b=record.brief,evidence=record.evidence||[],success=evidence.filter(x=>x.status==='success').length;
 const groups=[['Itinerary',['Itinerary']],['Flights & stays',['Outbound','Return','Stays']],['Explore & weather',['Places','Discovery','Weather']],['Smart budget',['Budget','Route']],['Map & routes',[]],['MCP evidence',[]]];
 const days=Math.round((Date.parse(b.return_date)-Date.parse(b.departure))/86400000)+1;
 target.innerHTML='<div class="result-head"><div><span class="eyebrow">Your travel plan</span><h2>'+esc(b.origin)+' → '+esc(b.destination)+'</h2><p class="muted">'+esc(b.departure)+' to '+esc(b.return_date)+'</p></div><div class="saved-actions"><button class="btn btn-secondary btn-sm" id="save-trip">Save trip</button><button class="btn btn-secondary btn-sm" id="export-trip">Export JSON</button></div></div><div id="save-status" role="status"></div><div class="metrics"><div class="metric"><small>Trip length</small><strong>'+esc(days)+' days</strong></div><div class="metric"><small>Target budget</small><strong>'+esc(textMoney(b.budget_inr))+'</strong></div><div class="metric"><small>Completed MCP checks</small><strong>'+success+' / '+evidence.length+'</strong></div></div>'+providerSummary(evidence)+(record.draft_error?'<div class="notice">'+esc(record.draft_error)+'</div>':'')+'<div class="result-tabs" role="group" aria-label="Trip result sections">'+groups.map(([name],i)=>'<button type="button" data-tab="'+i+'" class="'+(!i?'active':'')+'" aria-pressed="'+(!i)+'">'+name+'</button>').join('')+'</div><div id="tab-content"></div><div class="panel" style="margin-top:24px"><h2>Refine the plan</h2><p class="muted">Ask for a specific change to your itinerary.</p><div id="refinements"></div><form id="refine-form" class="form-grid"><label class="field full"><span>What would you change?</span><input required name="question" maxlength="600" placeholder="e.g. Make the second day more relaxed"></label><button type="submit" class="btn full">Ask the AI planner</button></form><div id="refine-status" aria-live="polite"></div></div>';
 const content=target.querySelector('#tab-content');
 let mapCleanup;
 const updateTab=i=>{mapCleanup?.();mapCleanup=null;target.querySelectorAll('[data-tab]').forEach(b=>{const on=Number(b.dataset.tab)===i;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on))});if(i===4){content.innerHTML='<div data-map-workspace></div>';const holder=content.querySelector('[data-map-workspace]');loading(holder,'Opening your map…');loadMap().then(async({mountMap})=>{if(holder.isConnected){const cleanup=await mountMap(holder,record,{api,persist:r=>{const saved=savedTrips();if(saved.some(x=>x.id===r.id))persistTrips([r,...saved.filter(x=>x.id!==r.id)].slice(0,30))}});if(holder.isConnected)mapCleanup=cleanup;else cleanup?.()}}).catch(()=>{if(holder.isConnected)error(holder,'Could not open your map. Please retry.')});return}if(i===5){content.innerHTML=evidence.map(x=>'<details class="trace-box"><summary>'+esc(x.agent)+' · '+esc(x.status)+' · '+esc(x.elapsed_seconds)+'s</summary><pre>'+esc(JSON.stringify(x,null,2))+'</pre></details>').join('');return}if(i===3){content.innerHTML='<div data-smart-budget></div>'+evidence.filter(x=>x.agent==='Route').map(renderAgent).join('');const holder=content.querySelector('[data-smart-budget]');loading(holder,'Opening your budget…');loadBudget().then(({mountBudget})=>{if(holder.isConnected)mountBudget(holder,record,{api,persist:r=>persistTrips([r,...savedTrips().filter(x=>x.id!==r.id)].slice(0,30))})}).catch(()=>{if(holder.isConnected)error(holder,'Could not open your budget. Please retry.')});return}if(i===0){content.innerHTML=(record.map_plan?'<div class="map-invitation"><div><strong>Explore this trip on a map</strong><span>Day-by-day stops, directions and travel time.</span></div><button type="button" class="btn btn-secondary btn-sm" data-open-map>Open map ↗</button></div>':'')+renderItinerary(record);content.querySelector('[data-open-map]')?.addEventListener('click',()=>updateTab(4));content.querySelectorAll('[data-day-jump]').forEach(btn=>btn.addEventListener('click',()=>document.getElementById('journey-day-'+btn.dataset.dayJump)?.scrollIntoView({behavior:'smooth',block:'start'})));return}content.innerHTML=evidence.filter(x=>groups[i][1].includes(x.agent)).map(renderAgent).join('')};
 target.querySelectorAll('[data-tab]').forEach(btn=>btn.addEventListener('click',()=>updateTab(Number(btn.dataset.tab))));updateTab(0);
 target.querySelector('#save-trip').addEventListener('click',()=>{const trips=savedTrips().filter(x=>x.id!==record.id);const ok=persistTrips([record,...trips].slice(0,30));target.querySelector('#save-status').innerHTML='<div class="notice '+(ok?'success':'error')+'">'+(ok?'Saved on this browser. You can remove it in My trips.':'Unable to save locally. Export JSON instead.')+'</div>'});
 target.querySelector('#export-trip').addEventListener('click',()=>exportTrip(record));
 const refinements=target.querySelector('#refinements');function renderRefinements(){refinements.innerHTML=(record.refinements||[]).map(x=>'<div class="result-card"><h3>'+esc(x.question)+'</h3><div class="draft-text">'+readableMarkdown(x.answer)+'</div></div>').join('')}renderRefinements();
 const refineForm=target.querySelector('#refine-form');refineForm.addEventListener('submit',async e=>{e.preventDefault();const status=target.querySelector('#refine-status'),btn=refineForm.querySelector('button');btn.disabled=true;loading(status,'Refining your plan…');const question=new FormData(refineForm).get('question');try{const brief=JSON.stringify(b);const data=await api('/api/refine',{brief,question});record.refinements=[...(record.refinements||[]),{question,answer:data.answer,evidence:data.tool_trace,partial:data.partial}];renderRefinements();status.innerHTML='';refineForm.reset()}catch(err){error(status,err.message)}finally{btn.disabled=false}});
}
function tripsPage(){
 main.innerHTML='<div class="wrap">'+pageHead('My trips','Your saved plans are stored locally in this browser, not in a shared account.')+'<div id="saved-list"></div><section id="results" class="result-area"></section></div>';
 const list=main.querySelector('#saved-list');function render(){const trips=savedTrips();list.innerHTML=trips.length?trips.map((r,i)=>'<div class="saved-row"><div><h3>'+esc(r.brief?.destination)+'</h3><p>'+esc(r.brief?.origin)+' · '+esc(r.brief?.departure)+' – '+esc(r.brief?.return_date)+'</p></div><div class="saved-actions"><button class="btn btn-secondary btn-sm" data-open="'+i+'">Open</button><button class="btn btn-secondary btn-sm" data-delete="'+i+'">Remove</button></div></div>').join(''):'<div class="empty"><h2>No saved trips yet</h2><p>Build a plan, then save it to this browser.</p><a class="btn" href="/plan">Create my first trip ↗</a></div>';list.querySelectorAll('[data-open]').forEach(btn=>btn.addEventListener('click',()=>{const result=main.querySelector('#results');showPlan(result,trips[Number(btn.dataset.open)]);result.scrollIntoView({behavior:'smooth'})}));list.querySelectorAll('[data-delete]').forEach(btn=>btn.addEventListener('click',()=>{if(persistTrips(trips.filter((_,i)=>i!==Number(btn.dataset.delete)))){main.querySelector('#results').innerHTML='';render()}}))}render();
}

document.querySelectorAll('nav>a').forEach(a=>{if(a.getAttribute('href')===path)a.classList.add('active')});
if(path==='/')home();else if(path==='/destinations')destinationList();else if(path.startsWith('/destinations/')){const d=destinations.find(x=>x.id===path.split('/')[2]);if(d)destinationDetail(d);else main.innerHTML='<div class="wrap empty">Destination not found.</div>'}else if(path==='/plan')planPage();else if(path==='/trips')tripsPage();else if(tools.some(t=>path==='/'+t[0]))searchPage(path.slice(1));else main.innerHTML='<div class="wrap empty">Page not found.</div>';

const heading=main.querySelector("h1");if(heading&&path!=="/")document.title=heading.textContent+" | VoyageGraph";
