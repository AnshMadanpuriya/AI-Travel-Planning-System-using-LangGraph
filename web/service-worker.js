/* Versioned offline app shell; no credentialed API responses or external map tiles. */
const BUILD='__ASSET_VERSION__';
const CACHE='voyagegraph-shell-'+BUILD;
const assets=[
  'styles.css','app.js','home-motion.js','budget.js','map-planner.js','google-maps.js','trip-editor.js','studio.js','trip-pdf.js','travel-results.js',
  'destinations.json','hero-photos.json','vendor/leaflet/leaflet.js','vendor/leaflet/leaflet.css',
  'vendor/pdf/jspdf.umd.min.js','vendor/pdf/VoyageGraphPDFSans.ttf',
];
const shell='/trips';
self.addEventListener('install',event=>{
  event.waitUntil((async()=>{
    const cache=await caches.open(CACHE);
    await cache.addAll([shell,...assets.map(file=>'/assets/'+file+'?v='+BUILD)]);
    // Browser activates only after old pages finish, avoiding a mixed asset version.
  })());
});
self.addEventListener('activate',event=>{
  event.waitUntil((async()=>{
    for(const key of await caches.keys())if(key.startsWith('voyagegraph-shell-')&&key!==CACHE)await caches.delete(key);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch',event=>{
  const req=event.request,url=new URL(req.url);
  if(req.method!=='GET'||url.origin!==self.location.origin||url.pathname.startsWith('/api/')||url.pathname==='/service-worker.js')return;
  if(req.mode==='navigate'){
    // Never cache sign-in state or public share content. The cached page is
    // an empty, non-personalized shell that reads the local trip storage.
    event.respondWith(fetch(req).catch(async()=>{
      const cache=await caches.open(CACHE);
      return await cache.match(shell)||Response.error();
    }));return;
  }
  if(url.pathname.startsWith('/assets/')){
    event.respondWith((async()=>{
      const cache=await caches.open(CACHE),cached=await cache.match(req);
      if(cached)return cached;
      // Only versioned same-origin program files are pre-cached. Destination
      // photos can be viewed online without filling the device's offline cache.
      return fetch(req);
    })());
  }
});
