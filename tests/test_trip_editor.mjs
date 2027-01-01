import test from 'node:test';
import assert from 'node:assert/strict';
import {initializeActivities,applyActivityChange} from '../web/assets/trip-editor.js';
const place={id:'p1',name:'Museum',coordinates:{latitude:51.5,longitude:-0.1},weekly_hours:{thursday:[[540,1020]],friday:[]}};
const record=()=>({draft:{days:[{day:1,date:'2027-01-07',title:'Day 1',activities:[{id:'a',title:'Museum',detail:'Visit',slot:'Morning',place},{id:'b',title:'Park',detail:'Walk',slot:'Afternoon'}]},{day:2,date:'2027-01-08',title:'Day 2',activities:[]}]},map_plan:{days:[],hotels:[]},evidence:[]});
test('reorder and move activities maintains identity and rebuilds map',()=>{
 const r=record();initializeActivities(r);
 assert.equal(applyActivityChange(r,{type:'move',id:'a',day:1,index:2}),true);
 assert.equal(r.draft.days[0].activities[1].id,'a');
 assert.equal(applyActivityChange(r,{type:'move',id:'a',day:2,index:0}),true);
 assert.equal(r.map_plan.days[0].stops.length,0);
 assert.equal(r.map_plan.days[1].stops[0].opening_status,'closed');
 assert.equal(r.map_plan.edited,true);
});
test('replace and remove location invalidates old route',()=>{
 const r=record();
 assert.equal(applyActivityChange(r,{type:'update',id:'a',day:1,activity:{title:'Cafe',detail:'Lunch',time:'11:00',place:null}}),true);
 assert.equal(r.map_plan.days[0].stops.length,0);
 assert.equal(r.map_plan.days[0].unlocated[0].name,'Cafe');
 assert.equal(applyActivityChange(r,{type:'remove',id:'a'}),true);
 assert.equal(r.draft.days[0].activities.length,1);
 assert.equal(applyActivityChange(r,{type:'add',day:2,activity:{title:'Gallery',detail:'Visit',time:'10:00',place}}),true);
 assert.equal(r.map_plan.days[1].stops[0].suggested_start,'10:00');
});
