import assert from 'node:assert/strict';
import test from 'node:test';
import {calculateBudget} from '../web/assets/budget.js';

const snapshot={
  version:1,target_paise:8_000_000,reserve_percent:10,
  allowances_paise:{outbound:1_260_000,return:1_260_000,stays:2_160_000,food:800_000,transport:640_000,sightseeing:560_000,other:0},
  groups:[
    {id:'outbound',selected_id:'a',options:[{id:'a',amount_paise:1_500_000},{id:'b',amount_paise:1_100_000}]},
    {id:'return',selected_id:'c',options:[{id:'c',amount_paise:1_300_000}]},
    {id:'stays',selected_id:'d',options:[{id:'d',amount_paise:2_000_000}]},
  ],
};

test('initial projection includes each item once and protects reserve',()=>{
  const m=calculateBudget(snapshot);
  assert.equal(m.plannedTotal,6_800_000);
  assert.equal(m.reserve,800_000);
  assert.equal(m.remaining,400_000);
  assert.equal(m.actualBalance,8_000_000);
});
test('over-budget and alternate option change the projection',()=>{
  let m=calculateBudget(snapshot,{reserve_percent:20});
  assert.equal(m.remaining,-400_000);
  assert.equal(m.alternatives[0].saving,400_000);
  m=calculateBudget(snapshot,{reserve_percent:20,selected:{outbound:'b'}});
  assert.equal(m.remaining,0);
});
test('expenses count against the plan, excess increases forecast',()=>{
  const m=calculateBudget(snapshot,{expenses:[{category:'food',amount_paise:100_000,date:'2026-12-31'},{category:'hotels',amount_paise:2_300_000,date:'2026-12-31'}]});
  assert.equal(m.actualTotal,2_400_000);
  assert.equal(m.projectedTotal,7_100_000);
  assert.equal(m.remaining,100_000);
  assert.equal(m.actualBalance,5_600_000);
});
test('manual zero value, missing option and editable reserve are handled',()=>{
  const m=calculateBudget(snapshot,{reserve_percent:0,selected:{outbound:'manual'},allowances:{outbound:0,food:0}});
  assert.equal(m.plan.flights,1_300_000);
  assert.equal(m.plan.food,0);
  assert.equal(m.reserve,0);
});
