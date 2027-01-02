import test from 'node:test';
import assert from 'node:assert/strict';
import {
  coordinateQuery, googleMapsSearchUrl, googleMapsDirectionsUrl,
  googleMapsDayRoutes, googleMapsAnchor, googleMapsPlaceLink,
} from '../web/assets/google-maps.js';

const point = (latitude, longitude) => ({latitude, longitude});
const params = url => new URL(url).searchParams;
const journey = url => {
  const p = params(url);
  return [p.get('origin'), ...(p.get('waypoints')?.split('|') || []), p.get('destination')];
};

test('location links prefer valid provider coordinates, including zero', () => {
  const p = {name:'Hotel', coordinates:point(0, -73.2)};
  assert.equal(coordinateQuery(p), '0,-73.2');
  const url = new URL(googleMapsSearchUrl(p, 'London'));
  assert.equal(url.origin, 'https://www.google.com');
  assert.equal(url.pathname, '/maps/search/');
  assert.equal(url.searchParams.get('api'), '1');
  assert.equal(url.searchParams.get('query'), '0,-73.2');
  for (const invalid of [null, point(91, 0), point(0, -181), point(NaN, 1), point('0', 1)]) {
    assert.equal(coordinateQuery(invalid), '');
  }
});

test('unlocated places are searched by name and context, not a fabricated pin', () => {
  const p = {name:'Café & कला', address:'Market Road', coordinates:point(99, 20)};
  assert.equal(params(googleMapsSearchUrl(p, 'Jaipur')).get('query'), 'Café & कला, Market Road, Jaipur');
  assert.match(googleMapsPlaceLink(p, 'Jaipur'), /Search in Google Maps/);
  assert.equal(googleMapsSearchUrl({coordinates:point(0, 999)}), '');
  assert.equal(googleMapsSearchUrl(''), '');
});

test('a selected day follows hotel and attraction order', () => {
  const points = [point(51.5,-0.1),point(51.51,-0.11),point(51.52,-0.12),point(51.53,-0.13),point(51.54,-0.14)];
  for (const mode of ['walking','driving']) {
    const [link, ...remaining] = googleMapsDayRoutes(points, mode);
    assert.equal(remaining.length, 0);
    assert.deepEqual(journey(link.url), points.map(coordinateQuery));
    assert.equal(params(link.url).get('travelmode'), mode);
    assert.equal(params(link.url).get('api'), '1');
    assert.equal(new URL(link.url).pathname, '/maps/dir/');
  }
});

test('long routes use mobile-safe overlapping parts without omitting stops', () => {
  const points = Array.from({length:10}, (_,i) => point(i, i+10));
  const links = googleMapsDayRoutes(points, 'walking');
  assert.equal(links.length, 3);
  const joined = links.flatMap((link,i) => journey(link.url).slice(i ? 1 : 0));
  assert.deepEqual(joined, points.map(coordinateQuery));
  for (const link of links) assert.ok(journey(link.url).length <= 5);
  for (let i=1;i<links.length;i++) assert.equal(journey(links[i-1].url).at(-1), journey(links[i].url)[0]);
});

test('transit has directions for each consecutive pair, no unsupported waypoints', () => {
  const points = [point(1,2),point(3,4),point(5,6),point(7,8)];
  const links = googleMapsDayRoutes(points,'transit');
  assert.equal(links.length, 3);
  links.forEach((link,i) => {
    assert.equal(params(link.url).get('travelmode'),'transit');
    assert.equal(params(link.url).has('waypoints'), false);
    assert.deepEqual(journey(link.url),points.slice(i,i+2).map(coordinateQuery));
  });
  assert.equal(googleMapsDirectionsUrl('A','C','transit',['B']),'');
});

test('invalid or duplicate points do not create misleading routes', () => {
  const p=point(1,2), q=point(3,4);
  assert.deepEqual(googleMapsDayRoutes([p]),[]);
  assert.deepEqual(googleMapsDayRoutes([p,p]),[]);
  assert.deepEqual(googleMapsDayRoutes([p,point(300,2),q]),[]);
  assert.deepEqual(googleMapsDayRoutes([p,q],'unknown'),[]);
  assert.deepEqual(journey(googleMapsDayRoutes([p,p,q])[0].url), ['1,2','3,4']);
  const url=googleMapsDirectionsUrl('Indore, India','Bhopal, India','driving');
  assert.deepEqual(journey(url),['Indore, India','Bhopal, India']);
  assert.equal(googleMapsDirectionsUrl('A','B','walking',['C','D','E','F']),'');
});

test('Google links safely open a new tab and reject non-Maps destinations', () => {
  const link=googleMapsAnchor(googleMapsSearchUrl('A & B'),'<script>','');
  assert.match(link,/target="_blank" rel="noopener noreferrer"/);
  assert.match(link,/&lt;script&gt;/);
  assert.match(link,/api=1&amp;query=A\+%26\+B/);
  for (const url of ['javascript:alert(1)','https://example.org/maps/dir/?api=1','https://www.google.com.evil/maps/dir/?api=1','https://www.google.com/maps/dir/','https://www.google.com/accounts/?api=1','https://evil@www.google.com/maps/dir/?api=1']) {
    assert.equal(googleMapsAnchor(url,'Open'),'');
  }
});
