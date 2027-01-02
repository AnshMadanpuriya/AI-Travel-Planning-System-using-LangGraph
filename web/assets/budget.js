/** Smart budget workspace; all money arithmetic is integer INR paise. */
const categories = [
  ['flights', 'Flights', '✈', '#197e84'], ['hotels', 'Stays', '⌂', '#5e9e94'],
  ['food', 'Food', '♨', '#e3a24d'], ['transport', 'Local transport', '↝', '#728ac6'],
  ['sightseeing', 'Sightseeing', '◎', '#a47bbb'], ['other', 'Other', '…', '#a2adb0'],
];
const categoryMap = Object.fromEntries(categories.map(c => [c[0], c[1]]));
const groupNames = {outbound:'Outbound flight',return:'Return flight',stays:'Accommodation'};
const allowanceNames = {food:'Food',transport:'Local transport',sightseeing:'Sightseeing',other:'Other / visa / insurance'};
const currencies = ['INR','USD','EUR','GBP','AED','THB','SGD','JPY','AUD','CAD','CHF','NZD','MYR','HKD','IDR','VND','KRW','NPR','LKR','SAR','ZAR','MXN','BRL','CNY','PHP','TRY'];
const escape = value => String(value ?? '').replace(/[&<>"']/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
const safeInt = (value, fallback=0) => Number.isSafeInteger(value) && value >= 0 ? value : fallback;
const money = p => new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:p%100?2:0,maximumFractionDigits:2}).format(p/100);
const dateToday = () => {const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const dateLabel = d => new Date(d+'T12:00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'});
const currencyChoices = selected => currencies.map(c=>'<option '+(c===selected?'selected ':'')+'value="'+c+'">'+c+'</option>').join('');
const asPaise = value => {
  if (!/^\d+(?:\.\d{1,2})?$/.test(String(value))) return null;
  const [whole, fraction=''] = String(value).split('.');
  const p = Number(whole)*100 + Number(fraction.padEnd(2,'0'));
  return Number.isSafeInteger(p)&&p<=1_000_000_000_00?p:null;
};

export function calculateBudget(snapshot, state={}) {
  const target=safeInt(snapshot.target_paise);
  const rp=state.reserve_percent;
  const reservePercent=Number.isInteger(rp)&&rp>=0&&rp<=50?rp:Number.isInteger(snapshot.reserve_percent)&&snapshot.reserve_percent>=0&&snapshot.reserve_percent<=50?snapshot.reserve_percent:10;
  const reserve=Math.floor(target*reservePercent/100);
  const allowance = key => safeInt(state.allowances?.[key],safeInt(snapshot.allowances_paise?.[key]));
  const chosen={};
  const groups=(Array.isArray(snapshot.groups)?snapshot.groups:[]).filter(g=>g&&Object.hasOwn(groupNames,g.id)).map(group=>{
    const options=Array.isArray(group.options)?group.options.filter(o=>o&&typeof o.id==='string'&&Number.isSafeInteger(o.amount_paise)&&o.amount_paise>=0):[];
    const selection=state.selected?.[group.id];
    const option=selection==='manual'?null:(options.find(o=>o.id===selection)||options.find(o=>o.id===group.selected_id)||options[0]||null);
    const amount=option?safeInt(option.amount_paise):allowance(group.id);
    chosen[group.id]={option,amount,group};
    return {...group,options,option,amount};
  });
  const plan={
    flights:(chosen.outbound?.amount||0)+(chosen.return?.amount||0),
    hotels:chosen.stays?.amount||0,
    ...Object.fromEntries(Object.keys(allowanceNames).map(key=>[key,allowance(key)])),
  };
  const expenses=(Array.isArray(state.expenses)?state.expenses:[]).slice(0,500).filter(e=>e&&Object.hasOwn(categoryMap,e.category)&&typeof e.date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(e.date)&&safeInt(e.amount_paise)>0&&e.amount_paise<=100_000_000_000);
  const actual=Object.fromEntries(categories.map(([key])=>[key,0]));
  for(const e of expenses)actual[e.category]+=e.amount_paise;
  const forecast=Object.fromEntries(categories.map(([key])=>[key,Math.max(plan[key]||0,actual[key])]));
  const sum = obj => Object.values(obj).reduce((a,b)=>a+b,0);
  const plannedTotal=sum(plan), actualTotal=sum(actual), projectedTotal=sum(forecast);
  const remaining=target-reserve-projectedTotal;
  const alternatives=groups.flatMap(g=>{
    const cheaper=[...g.options].sort((a,b)=>a.amount_paise-b.amount_paise).find(o=>o.amount_paise<g.amount);
    if(!cheaper)return [];
    const key=g.id==='stays'?'hotels':'flights';
    const revised=(plan[key]||0)-g.amount+cheaper.amount_paise;
    const saving=Math.max(plan[key]||0,actual[key])-Math.max(revised,actual[key]);
    return saving>0?[{group:g.id,option:cheaper,saving}]:[];
  });
  return {target,reservePercent,reserve,plan,actual,forecast,plannedTotal,actualTotal,projectedTotal,remaining,actualBalance:target-actualTotal,availableNow:target-reserve-actualTotal,groups,chosen,expenses,alternatives};
}

function categoryKind(model,key){
  if(key==='other'&&!model.plan.other)return 'Not yet allocated';
  if(key==='food'||key==='transport'||key==='sightseeing'||key==='other')return 'Editable allowance';
  const opts=key==='flights'?[model.chosen.outbound?.option,model.chosen.return?.option]:[model.chosen.stays?.option];
  if(opts.every(o=>!o))return 'No search price · allowance';
  if(opts.some(o=>!o))return 'Mixed · includes allowance';
  return opts.every(o=>o.kind==='search_price')?'Search price':'Search-based estimate';
}

export function mountBudget(container,record,{api,persist}){
  if(!record.budget?.version){
    container.innerHTML='<div class="notice"><strong>Smart budget is available for new plans.</strong><p>Generate a new trip to calculate your budget from current travel searches. Your previous trip remains saved.</p></div>';
    return;
  }
  const snapshot=record.budget;
  const state=record.budget_state||(record.budget_state={reserve_percent:snapshot.reserve_percent,selected:{},allowances:{},expenses:[]});
  state.selected=state.selected||{};state.allowances=state.allowances||{};state.expenses=Array.isArray(state.expenses)?state.expenses:[];
  container.innerHTML=`<section class="smart-budget" aria-label="Smart travel budget">
    <div class="budget-overview" data-budget-overview></div>
    <div class="budget-workspace">
      <section class="budget-card budget-breakdown"><div class="budget-section-head"><div><h3>Cost breakdown</h3><p>Search prices, planning allowances and recorded spending</p></div></div><div data-budget-breakdown></div></section>
      <section class="budget-card budget-settings"><div class="budget-section-head"><div><h3>Emergency reserve</h3><p>Keep part of your budget aside for unexpected costs.</p></div></div><div data-budget-reserve></div><div data-budget-alternatives></div></section>
    </div>
    <section class="budget-card"><div class="budget-section-head"><div><h3>Choose travel options</h3><p>Compare prices from your searches or enter your own amount.</p></div></div><div class="budget-options" data-budget-options></div><details class="budget-allowances"><summary>Adjust trip spending allowances</summary><p class="muted">These are total trip allowances you can edit; they are not provider quotes.</p><div class="budget-allowance-grid" data-budget-allowances></div></details></section>
    <section class="budget-card"><div class="budget-section-head"><div><h3>Daily expenses</h3><p>Record what you actually paid, including pre-trip purchases.</p></div><span class="budget-storage-note">Saved in this browser</span></div>
      <form class="budget-expense-form" data-expense-form>
        <label class="field"><span>Date</span><input name="date" type="date" value="${dateToday()}" max="${dateToday()}" required></label>
        <label class="field"><span>Category</span><select name="category">${categories.map(([k,label])=>'<option value="'+k+'">'+label+'</option>').join('')}</select></label>
        <label class="field"><span>Amount paid</span><input name="amount" type="number" min="0.01" max="1000000000" step="0.01" placeholder="0.00" required></label>
        <label class="field"><span>Currency</span><select name="currency">${currencyChoices('INR')}</select></label>
        <label class="field expense-description"><span>Description (optional)</span><input name="description" maxlength="100" placeholder="e.g. Airport transfer"></label>
        <button class="btn" type="submit">Add expense +</button>
      </form><div class="budget-action-status" data-expense-status role="status"></div>
      <h4>Daily recorded spending</h4><div data-budget-daily></div><div data-budget-ledger></div>
    </section>
    <section class="budget-card"><div class="budget-section-head"><div><h3>Currency converter</h3><p>Convert using the latest published reference rate or a past date.</p></div></div>
      <form class="budget-fx-form" data-fx-form>
        <label class="field"><span>Amount</span><input type="number" name="amount" min="0.01" max="1000000000" step="0.01" value="100" required></label>
        <label class="field"><span>From</span><select name="base">${currencyChoices('USD')}</select></label>
        <label class="field"><span>To</span><select name="quote">${currencyChoices('INR')}</select></label>
        <label class="field"><span>Rate date (optional)</span><input name="date" type="date" max="${dateToday()}"></label>
        <button type="submit" class="btn btn-secondary">Convert</button>
      </form><div data-fx-result class="budget-action-status" role="status"></div>
    </section>
    <div data-budget-saved class="budget-action-status" aria-live="polite"></div>
  </section>`;
  const root=container.querySelector('.smart-budget');
  const find = sel=>root.querySelector(sel);
  const setStatus = (selector,message,bad=false)=>{
    const node=find(selector);node.textContent=message;node.classList.toggle('budget-status-error',bad);
  };
  const commit=()=>{const ok=persist(record);setStatus('[data-budget-saved]',ok?'Budget changes saved on this browser.':'Unable to save locally. Export the trip to keep a copy.',!ok);};
  const render=()=>{
    const m=calculateBudget(snapshot,state);
    const over=m.remaining<0;
    const hasUnpriced=m.groups.some(g=>!g.option);
    const ratio=(amount)=>m.target?Math.min(100,Math.max(0,amount/m.target*100)):0;
    const reserveRatio=ratio(m.reserve), forecastRatio=Math.min(100-reserveRatio,ratio(m.projectedTotal));
    find('[data-budget-overview]').innerHTML='<div class="budget-hero-top"><div><span class="budget-kicker">TRIP BUDGET</span><h2 class="'+(over?'budget-over-limit':'')+'">'+escape(money(Math.abs(m.remaining)))+' <span>'+(over?'over budget':'remaining')+'</span></h2><p>Projected cost '+escape(money(m.projectedTotal))+' of '+escape(money(m.target))+' · remaining after reserve</p></div><span class="budget-status '+(over?'over':'within')+'">'+(over?'Over target':hasUnpriced?'Estimate only':'Within target')+'</span></div><div class="budget-capacity" role="img" aria-label="Projected cost '+escape(money(m.projectedTotal))+', reserve '+escape(money(m.reserve))+'"><span class="forecast" style="width:'+forecastRatio+'%"></span><span class="reserve" style="width:'+reserveRatio+'%"></span></div><div class="budget-capacity-legend"><span>Projected cost</span><span>Protected reserve</span><span>Unallocated</span></div><div class="budget-metrics">'+[['Planned cost',m.plannedTotal],['Recorded expenses',m.actualTotal],['Remaining after recorded spend',m.actualBalance],['Emergency reserve',m.reserve]].map(([label,num])=>'<div><small>'+label+'</small><strong>'+escape(money(num))+'</strong></div>').join('')+'</div><p class="budget-forecast-note">Projected cost includes recorded expenses against each category plan; spending above a category plan increases the projection. Search prices are not confirmed bookings. '+(hasUnpriced?'Some trip costs are editable allowances rather than verified prices. ':'')+'Add amounts for extras such as visa, insurance or shopping under Other if relevant.</p>';
    find('[data-budget-breakdown]').innerHTML='<div class="budget-category-head"><span>Category</span><span>Planned</span><span>Paid</span></div>'+categories.map(([k,label,icon,color])=>'<div class="budget-category-row"><div class="budget-category-name"><span class="budget-category-icon" style="background:'+color+'">'+icon+'</span><div><strong>'+label+'</strong><small>'+categoryKind(m,k)+'</small></div></div><strong>'+escape(money(m.plan[k]))+'</strong><span>'+escape(money(m.actual[k]))+'</span><div class="budget-category-progress"><span style="width:'+ratio(m.forecast[k])+'%;background:'+color+'"></span></div></div>').join('')+'<div class="budget-category-total"><strong>Total</strong><strong>'+escape(money(m.plannedTotal))+'</strong><strong>'+escape(money(m.actualTotal))+'</strong></div>';
    find('[data-budget-reserve]').innerHTML='<div class="budget-reserve-amount"><strong>'+escape(money(m.reserve))+'</strong><span>protected</span></div><label class="field"><span>Reserve (% of trip budget)</span><input type="number" min="0" max="50" step="1" value="'+m.reservePercent+'" data-reserve-percent></label><p class="muted">Available to spend after recorded expenses and reserve: <strong>'+escape(money(m.availableNow))+'</strong>. Changing the reserve does not reduce your planned costs.</p>';
    find('[data-budget-alternatives]').innerHTML=over?'<div class="budget-advice over"><h4>Bring the trip within budget</h4>'+(m.alternatives.length?m.alternatives.map(a=>'<div class="budget-alternative"><div><strong>'+escape(a.option.label)+'</strong><small>'+groupNames[a.group]+' · projected saving '+escape(money(a.saving))+'</small></div><button class="btn btn-secondary btn-sm" type="button" data-budget-alternative="'+escape(a.group)+'" data-option="'+escape(a.option.id)+'">Choose</button></div>').join(''):'<p>No cheaper priced option in these search results will reduce the current projection. Try different dates or stays, or revise optional allowances. Do not treat missing prices as savings.</p>')+'<p class="muted">Alternatives use returned search prices, not guaranteed savings.</p></div>':'<div class="budget-advice"><strong>Budget on track</strong><p>'+escape(money(m.remaining))+' left after projected costs and reserve. Unpriced categories are planning allowances, not proof of affordability.</p></div>';
    find('[data-budget-options]').innerHTML=m.groups.map(g=>{
      const opt=g.option, isManual=!opt;
      return '<article class="budget-option-card"><h4>'+groupNames[g.id]+'</h4><div class="budget-option-price">'+escape(money(g.amount))+'</div><label class="field"><span>Choose an option</span><select data-budget-group="'+escape(g.id)+'">'+g.options.map(o=>'<option value="'+escape(o.id)+'" '+(o.id===opt?.id?'selected':'')+'>'+escape(o.label+' · '+money(o.amount_paise))+'</option>').join('')+'<option value="manual" '+(isManual?'selected':'')+'>Enter a planning amount</option></select></label>'+(opt?'<div class="budget-option-detail"><span class="budget-option-status">'+(opt.kind==='search_price'?'Search price':'Search-based estimate')+'</span><p>'+escape(opt.detail)+'</p><p>Returned search price: <strong>'+escape(money(opt.quote_paise))+'</strong></p><p>'+escape(opt.basis)+'</p><small>'+escape(g.source)+' · Checked '+escape(g.checked_at_utc)+'</small></div>':'<label class="field"><span>Planning amount (₹)</span><input type="number" min="0" max="1000000000" step="0.01" data-budget-allowance="'+escape(g.id)+'" value="'+g.amount/100+'"></label><p class="muted">'+(g.options.length?'Your amount, not a verified search price.':'No usable price returned. This is an editable allowance, not a verified fare.')+'</p>')+'</article>';
    }).join('');
    find('[data-budget-allowances]').innerHTML=Object.entries(allowanceNames).map(([key,label])=>'<label class="field"><span>'+label+' (₹)</span><input type="number" min="0" max="1000000000" step="0.01" value="'+(m.plan[key]/100)+'" data-budget-allowance="'+key+'"></label>').join('');
    const groupByDay=new Map();
    [...m.expenses].sort((a,b)=>b.date.localeCompare(a.date)).forEach(e=>{if(!groupByDay.has(e.date))groupByDay.set(e.date,[]);groupByDay.get(e.date).push(e)});
    const totals=[...groupByDay].map(([day,entries])=>[day,entries.reduce((n,e)=>n+e.amount_paise,0)]);const peak=Math.max(1,...totals.map(t=>t[1]));
    find('[data-budget-daily]').innerHTML=totals.length?'<div class="budget-daily-chart">'+totals.map(([day,amount])=>'<div class="budget-daily-row"><span>'+escape(dateLabel(day))+'</span><div class="budget-daily-track" aria-hidden="true"><span style="width:'+Math.round(amount/peak*100)+'%"></span></div><strong>'+escape(money(amount))+'</strong></div>').join('')+'</div>':'<p class="muted">Record a paid expense to start tracking daily spending.</p>';
    find('[data-budget-ledger]').innerHTML=m.expenses.length?[...groupByDay].map(([day,entries])=>'<section class="budget-ledger-day"><div class="budget-ledger-heading"><strong>'+escape(dateLabel(day))+'</strong><strong>'+escape(money(entries.reduce((n,e)=>n+e.amount_paise,0)))+'</strong></div>'+entries.map(e=>'<div class="budget-expense-row"><div><strong>'+escape(e.description||categoryMap[e.category])+'</strong><small>'+escape(categoryMap[e.category])+(e.currency!=='INR'?' · '+escape(e.original_amount+' '+e.currency)+' · Reference rate '+escape(e.rate)+' on '+escape(e.rate_date):'')+'</small>'+(e.currency!=='INR'?'<small>'+escape(e.source)+' · Checked '+escape(e.checked_at_utc)+'</small>':'')+'</div><strong>'+escape(money(e.amount_paise))+'</strong><button type="button" class="budget-remove" data-remove-expense="'+escape(e.id)+'" aria-label="Remove expense">Remove</button></div>').join('')+'</section>').join(''):'<div class="budget-ledger-empty"><strong>No expenses recorded yet</strong><p>Add paid items to see daily spending and your actual remaining budget.</p></div>';
  };
  root.addEventListener('change',e=>{
    const el=e.target;
    if(el.matches('[data-reserve-percent]')){
      const n=Number(el.value);if(el.value===''||!Number.isInteger(n)||n<0||n>50){el.value=state.reserve_percent;return}
      state.reserve_percent=n;
    }else if(el.matches('[data-budget-group]')){
      state.selected[el.dataset.budgetGroup]=el.value;
    }else if(el.matches('[data-budget-allowance]')){
      const p=asPaise(el.value);if(p===null){render();setStatus('[data-budget-saved]','Enter a valid amount with up to two decimals.',true);return}
      state.allowances[el.dataset.budgetAllowance]=p;
    }else return;
    render();commit();
  });
  root.addEventListener('click',e=>{
    const alternative=e.target.closest('[data-budget-alternative]');
    if(alternative){state.selected[alternative.dataset.budgetAlternative]=alternative.dataset.option;render();commit();return}
    const remove=e.target.closest('[data-remove-expense]');
    if(remove){state.expenses=state.expenses.filter(x=>x.id!==remove.dataset.removeExpense);render();commit()}
  });
  const expenseForm=find('[data-expense-form]');
  expenseForm.addEventListener('submit',async e=>{
    e.preventDefault();const f=new FormData(expenseForm),btn=expenseForm.querySelector('button');
    if(state.expenses.length>=500){setStatus('[data-expense-status]','This browser-local trip supports up to 500 expenses. Export or remove old entries.',true);return}
    const amount=String(f.get('amount')),currency=String(f.get('currency')),day=String(f.get('date'));
    const p=asPaise(amount);if(!p||!day||day>dateToday()){setStatus('[data-expense-status]','Enter a positive amount and a date no later than today.',true);return;}
    btn.disabled=true;setStatus('[data-expense-status]',currency==='INR'?'Recording expense…':'Getting the reference exchange rate…');
    try{
      const conversion=await api('/api/budget/convert',{amount,base:currency,quote:'INR',rate_date:day});
      if(!safeInt(conversion.converted_paise)||conversion.converted_paise>1_000_000_000_00)throw new Error('Converted amount is outside the supported range.');
      state.expenses.push({id:globalThis.crypto?.randomUUID?.()||String(Date.now())+Math.random(),date:day,category:String(f.get('category')),description:String(f.get('description')||'').trim(),original_amount:amount,currency,amount_paise:conversion.converted_paise,rate:conversion.rate,rate_date:conversion.rate_date,checked_at_utc:conversion.checked_at_utc,source:conversion.source});
      render();commit();expenseForm.elements.amount.value='';expenseForm.elements.description.value='';
      setStatus('[data-expense-status]','Expense added: '+money(conversion.converted_paise)+(currency==='INR'?'':' (converted using the dated reference rate).'));
    }catch(err){setStatus('[data-expense-status]',err.message||'Expense could not be recorded.',true)}finally{btn.disabled=false}
  });
  const fxForm=find('[data-fx-form]');
  fxForm.addEventListener('submit',async e=>{
    e.preventDefault();const f=new FormData(fxForm),btn=fxForm.querySelector('button');btn.disabled=true;setStatus('[data-fx-result]','Checking exchange rate…');
    try{
      const data=await api('/api/budget/convert',{amount:f.get('amount'),base:f.get('base'),quote:f.get('quote'),rate_date:f.get('date')||null});
      find('[data-fx-result]').innerHTML='<div class="budget-fx-output"><strong>'+escape(data.original_amount)+' '+escape(data.base)+' = '+escape(data.converted_amount)+' '+escape(data.quote)+'</strong><small>1 '+escape(data.base)+' = '+escape(data.rate)+' '+escape(data.quote)+' · Rate date '+escape(data.rate_date)+'</small><small>'+escape(data.source)+' · Checked '+escape(data.checked_at_utc)+'</small><small>Reference rate only; exchange fees and actual paid amounts may differ.</small></div>';
      find('[data-fx-result]').classList.remove('budget-status-error');
    }catch(err){setStatus('[data-fx-result]',err.message||'Exchange rate unavailable.',true)}finally{btn.disabled=false}
  });
  render();
}
