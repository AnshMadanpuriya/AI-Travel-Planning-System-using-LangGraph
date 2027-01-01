import assert from 'node:assert/strict';
import test from 'node:test';
import { missingTravelOption,availableSources } from '../web/assets/travel-results.js';

test('provider errors never become traveler-facing copy; exact retry fields survive',()=>{
  const original={agent:'Return',tool:'search_flights',status:'error',arguments:{origin:'London',destination:'Indore',departure_date:'2027-01-12',adults:1},result:{error:'Provider timed out. No data verified.',resolution:'Check credentials and quota'}};
  const view=missingTravelOption(original);
  assert.equal(view.title,'Return flight');
  const retry=new URL(view.href,'https://voyagegraph.example');
  assert.equal(retry.pathname,'/flights');
  assert.equal(retry.searchParams.get('origin'),'London');
  assert.equal(retry.searchParams.get('destination'),'Indore');
  assert.equal(retry.searchParams.get('departure'),'2027-01-12');
  assert.equal(retry.searchParams.get('travelers'),'1');
  assert.doesNotMatch(JSON.stringify(view),/timed out|credentials|quota|HTTP 404/);
});

test('route failure gives a neutral travel option, not an API diagnostic',()=>{
  const view=missingTravelOption({agent:'Route',tool:'get_driving_route',status:'error',result:{error:'OSRM HTTP 404. SerpApi unavailable.'}});
  assert.match(view.text,/driving route/);
  assert.doesNotMatch(JSON.stringify(view),/OSRM|HTTP|SerpApi/);
});

test('source tab shows successful sources and local budget provenance only',()=>{
  const rows=availableSources([
    {agent:'Route',status:'error',result:{error:'HTTP 404'}},
    {agent:'Outbound',status:'success',result:{source:'Google Flights',checked_at_utc:'2027-01-01T12:00:00Z'}},
    {agent:'Budget',status:'success',execution:'local_fallback',tool:'build_smart_trip_budget',result:{source:'Local budget calculation'}},
  ]);
  assert.equal(rows.length,2);
  assert.equal(rows[0].source,'Google Flights');
  assert.equal(rows[1].source,'Local budget calculation');
  assert.doesNotMatch(JSON.stringify(rows),/HTTP 404/);
});
