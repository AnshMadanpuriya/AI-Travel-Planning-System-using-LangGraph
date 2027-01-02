/** Universal Google Maps links; these are navigation URLs, not paid API requests. */
const ROOT = 'https://www.google.com/maps/';
const modes = new Set(['walking', 'driving', 'transit']);
const text = value => typeof value === 'string' ? value.trim().slice(0, 300) : '';
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

export function coordinateQuery(place) {
  const p = place?.coordinates ?? place;
  if (!p || !Number.isFinite(p.latitude) || !Number.isFinite(p.longitude) ||
      Math.abs(p.latitude) > 90 || Math.abs(p.longitude) > 180) return '';
  return p.latitude + ',' + p.longitude;
}

export function googleMapsSearchUrl(place, context = '') {
  const coords = coordinateQuery(place);
  const name = typeof place === 'string' ? text(place) : text(place?.name);
  const address = typeof place === 'string' ? '' : text(place?.address);
  // An unlocated provider result becomes a text search, never an invented pin.
  const query = coords || (name ? [...new Set([name, address, text(context)].filter(Boolean))].join(', ') : '');
  if (!query) return '';
  const url = value => ROOT + 'search/?' + new URLSearchParams({api:'1', query:value});
  const result = url(query);
  // Universal Maps URLs have a 2,048-character limit, including encoding.
  return result.length <= 2048 ? result : url(Array.from(query).slice(0,140).join(''));
}

function directionLocation(value) {
  return typeof value === 'string' ? text(value) : coordinateQuery(value);
}

export function googleMapsDirectionsUrl(origin, destination, mode = 'driving', waypoints = []) {
  const from = directionLocation(origin), to = directionLocation(destination);
  if (!from || !to || !modes.has(mode) || !Array.isArray(waypoints) ||
      waypoints.length > 3 || (mode === 'transit' && waypoints.length)) return '';
  const via = waypoints.map(directionLocation);
  if (via.some(p => !p) || (from === to && !via.length)) return '';
  const params = new URLSearchParams({api:'1', origin:from, destination:to, travelmode:mode});
  if (via.length) params.set('waypoints', via.join('|'));
  const url = ROOT + 'dir/?' + params;
  return url.length <= 2048 ? url : '';
}

/**
 * Keep the planned order. Mobile browsers allow at most three intermediate
 * waypoints, so longer journeys use overlapping parts. Transit uses one leg
 * per link to avoid Google ignoring intermediate public-transport stops.
 */
export function googleMapsDayRoutes(points, mode = 'walking') {
  if (!Array.isArray(points) || !modes.has(mode)) return [];
  const queries = points.map(coordinateQuery);
  if (queries.some(p => !p)) return [];
  const ordered = queries.filter((p, i) => i === 0 || p !== queries[i-1]);
  const stride = mode === 'transit' ? 1 : 4;
  const links = [];
  for (let start = 0; start < ordered.length - 1; start += stride) {
    const end = Math.min(start + stride, ordered.length - 1);
    const url = googleMapsDirectionsUrl(ordered[start], ordered[end], mode, ordered.slice(start+1, end));
    if (url) links.push({url, start: start+1, end: end+1});
  }
  return links;
}

export function googleMapsAnchor(url, label, {className = 'google-map-link', ariaLabel = ''} = {}) {
  // Only permit links to the intended first-party Maps URL endpoints.
  try {
    const u = new URL(url);
    if (u.origin !== 'https://www.google.com' || u.username || u.password ||
        !['/maps/search/', '/maps/dir/'].includes(u.pathname) || u.searchParams.get('api') !== '1') return '';
    return '<a class="'+escape(className)+'" href="'+escape(u.href)+'" target="_blank" rel="noopener noreferrer"'+
      (ariaLabel?' aria-label="'+escape(ariaLabel)+'"':'')+'>'+escape(label)+' <span aria-hidden="true">↗</span></a>';
  } catch { return ''; }
}

export function googleMapsPlaceLink(place, context = '') {
  const url = googleMapsSearchUrl(place, context);
  if (!url) return '';
  const label = coordinateQuery(place) ? 'Google Maps' : 'Search in Google Maps';
  const name = text(place?.name) || text(place) || 'location';
  return googleMapsAnchor(url, label, {ariaLabel:label+' — '+name+' (opens in a new tab)'});
}
