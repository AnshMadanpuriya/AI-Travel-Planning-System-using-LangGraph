/** Download a paginated, text-based PDF entirely on device, including offline. */
const base = new URL('./vendor/pdf/',import.meta.url),version=new URL(import.meta.url).search;
const asset=name=>{const u=new URL(name,base);u.search=version;return u.href};
let ready;
const money=n=>Number.isFinite(n)?new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0}).format(n):'Not calculated';
function bytes64(buffer){
  const bytes=new Uint8Array(buffer);let binary='';
  for(let offset=0;offset<bytes.length;offset+=8192)binary+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
  return btoa(binary);
}
async function loadPdf(){
  if(!ready)ready=Promise.all([
    globalThis.jspdf?.jsPDF?Promise.resolve():new Promise((resolve,reject)=>{
      const s=document.createElement('script');s.src=asset('jspdf.umd.min.js');s.onload=resolve;s.onerror=()=>{s.remove();reject(new Error('PDF exporter not available offline yet.'))};document.head.append(s)
    }),
    fetch(asset('VoyageGraphPDFSans.ttf')).then(r=>{if(!r.ok)throw new Error('PDF font unavailable.');return r.arrayBuffer()}).then(bytes64)
  ]).then(([,font])=>({Pdf:globalThis.jspdf.jsPDF,font})).catch(e=>{ready=null;throw e});
  return ready;
}
export async function downloadTripPdf(record, model){
  const {Pdf,font}=await loadPdf();
  const doc=new Pdf({unit:'mm',format:'a4',compress:true});
  doc.addFileToVFS('VoyageGraphPDFSans.ttf',font);
  doc.addFont('VoyageGraphPDFSans.ttf','VoyageGraphPDFSans','normal');
  doc.setFont('VoyageGraphPDFSans','normal');
  doc.setProperties({title:record.brief.destination+' travel itinerary',subject:'VoyageGraph saved trip',creator:'VoyageGraph'});
  const W=210,H=297,left=18,width=W-36;
  let y=0;
  const normalize=v=>String(v??'').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g,'');
  // This bundled font covers Latin, Greek, Cyrillic and currency symbols.
  // Keep a clear fallback instead of dropping unsupported glyphs silently.
  const unsupported=Array.from(JSON.stringify({brief:record.brief,draft:record.draft})).some(c=>c.codePointAt(0)>0x024f&&!(c.codePointAt(0)>=0x0370&&c.codePointAt(0)<=0x052f)&&!(c.codePointAt(0)>=0x2000&&c.codePointAt(0)<=0x25ff));
  if(unsupported)throw new Error('Some text needs additional fonts. Use Print / Save PDF to preserve every script.');
  function page(){
    doc.setFillColor(16,63,67);doc.rect(0,0,W,25,'F');
    doc.setTextColor(255,255,255);doc.setFontSize(11);doc.text('VOYAGEGRAPH  /  TRAVEL STUDIO',left,15);
    doc.setTextColor(20,48,52);y=34;
  }
  function next(){doc.addPage();page()}
  function line(text,size=10,color=[48,70,74],indent=0,gap=1.6){
    doc.setFontSize(size);doc.setTextColor(...color);
    const lines=doc.splitTextToSize(normalize(text),width-indent);
    const h=size*0.3528*1.38;
    for(const textLine of lines){if(y+h>H-18)next();doc.setFontSize(size);doc.setTextColor(...color);doc.text(textLine,left+indent,y);y+=h}
    y+=gap;
  }
  page();
  line(record.brief.origin+' → '+record.brief.destination,24,[16,63,67],0,3);
  line(record.brief.departure+' – '+record.brief.return_date+'  |  '+(record.brief.travelers||1)+' travelers',11);
  if(record.brief.budget_inr)line('Target budget: '+money(record.brief.budget_inr),11);
  if(model){
    line('Projected cost: '+money(model.projectedTotal/100)+'  |  Recorded: '+money(model.actualTotal/100),10);
    line('Remaining after reserve: '+money(model.remaining/100),10);
  }
  y+=3;
  for(const day of record.draft?.days||[]){
    if(y>H-52)next();
    doc.setDrawColor(192,213,209);doc.line(left,y,W-left,y);y+=7;
    line('DAY '+day.day+'  /  '+day.date,10,[8,117,115],0,1);
    line(day.title,15,[16,63,67],0,2);
    if(!day.activities.length)line('No planned activities.',10);
    for(const [i,a] of day.activities.entries()){
      if(y>H-31)next();
      line((i+1)+'. '+(a.time||a.slot)+' · '+a.title,11,[16,63,67],0,1);
      if(a.detail)line(a.detail,10,[48,70,74],4,1.5);
      if(a.place?.name)line('Location: '+a.place.name+(a.place.address?' · '+a.place.address:''),9,[67,92,96],4,2);
    }
    y+=4;
  }
  line('Travel dates and estimates are planning information, not confirmed bookings. Check current opening hours, transport and weather before travel.',9,[67,92,96]);
  const total=doc.getNumberOfPages();
  for(let n=1;n<=total;n++){
    doc.setPage(n);doc.setFontSize(8);doc.setTextColor(85,105,108);
    doc.text('VoyageGraph  ·  Saved itinerary',left,H-8);doc.text(n+' / '+total,W-left,H-8,{align:'right'});
  }
  const name=String(record.brief.destination||'trip').replace(/[^a-zA-Z0-9_-]/g,'-').slice(0,70)||'trip';
  doc.save('voyagegraph-'+name+'-itinerary.pdf');
}

const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function printTrip(record){
  const existing=document.getElementById('vg-print');existing?.remove();
  const section=document.createElement('section');section.id='vg-print';
  section.innerHTML='<h1>VoyageGraph · '+esc(record.brief.destination)+'</h1><p>'+esc(record.brief.origin)+' → '+esc(record.brief.destination)+' · '+esc(record.brief.departure)+' – '+esc(record.brief.return_date)+'</p>'+(record.draft?.days||[]).map(d=>'<section><h2>Day '+d.day+' · '+esc(d.date)+' · '+esc(d.title)+'</h2>'+d.activities.map(a=>'<article><h3>'+esc(a.time||a.slot)+' · '+esc(a.title)+'</h3><p>'+esc(a.detail||'')+'</p>'+(a.place?.name?'<small>'+esc(a.place.name)+' · '+esc(a.place.address||'')+'</small>':'')+'</article>').join('')+'</section>').join('')+'<p>Check availability and travel conditions before visiting.</p>';
  document.body.append(section);window.print();section.remove();
}
