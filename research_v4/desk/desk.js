"use strict";
const el=id=>document.getElementById(id);
const D=JSON.parse(el('data').textContent), P=D.perf, main=el('main');
const esc=x=>String(x??'—').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;");
const n=(x,d=2)=>x==null?'—':Number(x).toFixed(d);
const k=x=>x==null?'—':x.toLocaleString('en-US');
const pct=(x,d=1)=>x==null?'—':n(100*x,d)+'%';
const sign=(x,d=2)=>x==null?'—':(x>0?'+':'')+n(x,d);
const ts=(x,sec=true)=>x==null?'—':new Date(x).toISOString().slice(5,sec?19:16).replace('T',' ');
const tag=(s,style='')=>`<span class="tag ${style}">${s}</span>`;
const line=(a,b)=>`<div class="line"><span>${a}</span><b>${b}</b></div>`;
const stats=rows=>`<div class="stats">${rows.map(([label,value,hint,cls=''])=>`<div class="stat ${cls}"><small>${label}</small><strong>${value}</strong><div class="hint">${hint}</div></div>`).join('')}</div>`;
const title=(over,h,p,b)=>`<div class="title"><div><div class="eyebrow">${over}</div><h1>${h}</h1><p>${p}</p></div>${b||''}</div>`;
const card=(content,cls='')=>`<section class="card ${cls}">${content}</section>`;
const grid=(a,b,cl='')=>`<div class="grid ${cl}">${a}${b}</div>`;
const tbl=(head,rows,selected=-1,cl='')=>`<div class="scroll ${cl}"><table><thead><tr>${head.map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${rows.map((r,i)=>`<tr class="${i===selected?'selected':''}">${r.map(c=>`<td>${c??'—'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const choices=(id,name,rows,val,cl='')=>`<select aria-label="${name}" id="${id}" class="${cl}">${rows.map(r=>{const [key,text]=Array.isArray(r)?r:[r,r];return `<option value="${esc(key)}" ${String(key)===String(val)?'selected':''}>${esc(text)}</option>`}).join('')}</select>`;
const bar=(val)=>`<div class="bar"><i style="width:${val*100}%"></i></div>`;
const odds=(o,u)=>sign(o,0)+' / '+sign(u,0);
const direction=x=>x==null?'Unavailable':(x>0?'↑ Up':x<0?'↓ Down':'Flat');
function split(a,b,c){
 if(a==null)return '<p>No eligible prior fit at this observation.</p>';
 return `<div class="stack"><i style="width:${100*a}%;background:#138372"></i><i style="width:${100*b}%;background:#aabcb9"></i><i style="width:${100*c}%;background:#476dcc"></i></div><div class="split">${['Up','Flat','Down'].map((x,i)=>`<div>${x}<b>${pct([a,b,c][i])}</b></div>`).join('')}</div>`;
}
let state=0, game=D.games.findIndex(x=>x.expected_move!=null&&x.bracket), filter='all', search='', strike=145;
const states=D.states;
const ready=states.filter(r=>r.status==='ready');
function upcoming(){
 const s=states[state];
 main.innerHTML=title('Simulation   /   07 Feb 2026','Upcoming slate','Historical matchups with simulated clocks. All tips share a synthetic timestamp.',tag('No live schedule','warn'))+
 stats([['Matchups',states.length,'One replay slate','dark'],['States ready',ready.length,pct(ready.length/states.length)+' of slate'],['Abstentions',states.length-ready.length,'Missing inputs or identity'],['Market release','Unknown','No release feed']])+
 grid(card(`<div class="flex"><h2>Matchup board</h2><span class="hint" id="matchCount"></span></div>
 <div class="controls"><input type="search" class="grow" id="find" aria-label="Find team" placeholder="Find a team" value="${esc(search)}">${choices('status','Readiness',[['all','All states'],['ready','Ready'],['abstain','Abstain']],filter)}</div><div id="board"></div>`),
 `<div id="stateCard"></div>`);
 function update(){
  const rows=states.map((r,i)=>[r,i]).filter(([r])=>(filter==='all'||r.status===filter)&&(r.team1+' '+r.team2).toLowerCase().includes(search.trim().toLowerCase()));
  if(rows.length&&!rows.some(([r,i])=>i===state))state=rows[0][1];
  el('matchCount').textContent=rows.length+' of '+states.length;
  const scroll=el('board').querySelector('.slate')?.scrollTop||0;
  el('board').innerHTML=rows.length?tbl(['Away at home','Pre-market','State'],rows.map(([r,i])=>[`<button class="link" data-id="${i}">${esc(r.team1)} <span class="muted">at</span> ${esc(r.team2)}</button>`,n(r.pre_model),r.status==='ready'?tag('Ready','ok'):tag('Abstain','warn')]),rows.findIndex(([r,i])=>state===i),'slate'):'<p>No matching teams. Clear the search or change the filter.</p>';
  if(rows.length)el('board').querySelector('.slate').scrollTop=scroll;
  const r=states[state], ok=r.status==='ready';
  el('stateCard').innerHTML=!rows.length?'':card(`<div class="flex"><small>Simulated state</small>${ok?tag('Ready','ok'):tag('Abstain','warn')}</div><h2>${esc(r.team1)} at ${esc(r.team2)}</h2>
  <p>${ok?esc(r.venue_city)+', '+esc(r.venue_state):esc(r.reason)}</p>
  <div class="big accent">${n(r.pre_model)}</div><small>Independent basketball total</small>
  <div class="gap"></div>${line('Tip · simulated',ts(r.tip_utc))}${line('Last receipt',ts(r.last_receipt))}${line('State as of',ts(r.asof))}${line('Data complete through',esc(r.complete))}${line('Basketball cutoff',esc(r.cutoff))}${line('Projection',esc(r.pre_version))}${line('Movement model',esc(r.model_version))}
  ${ok?'<div class="gap"></div><button class="primary" id="calc">Simulate an opening total →</button>':''}
  <details><summary>Input checks and version IDs</summary>${line('Game ID',esc(r.game_id))}${line('Boxes used / rejected',ok?r.boxes_used+' / '+r.boxes_rejected:'—')}${(r.ratings||[]).map(x=>line(esc(x.team)+' rating received',ts(x.received_utc))).join('')}
  ${['model','manifest','state'].map(key=>`<p>${key} SHA-256</p><code>${esc(r[key+'_sha256'])}</code>`).join('')}</details>`);
  if(ok && rows.length)el('calc').onclick=()=>{strike=Math.round(r.pre_model*2)/2;go('opening',true)};
 }
 el('board').onclick=e=>{const b=e.target.closest('[data-id]');if(b){state=+b.dataset.id;update();if(innerWidth<901)el('stateCard').scrollIntoView()}};
 el('find').oninput=e=>{search=e.target.value;update()};
 el('status').onchange=e=>{filter=e.target.value;update()};
 update();
}
function archivePicker(){
 return `<div class="controls tools">${choices('game','December game',D.games.map((r,i)=>[i,ts(r.observed,false)+'  ·  '+r.away+' at '+r.home]),game,'grow')}<button id="back" aria-label="Previous game" ${game===0?'disabled':''}>←</button><button id="next" aria-label="Next game" ${game===D.games.length-1?'disabled':''}>→</button></div>`;
}
function pickerEvents(render){
 el('game').onchange=e=>{game=+e.target.value;render()};
 el('back').onclick=()=>{game--;render()};
 el('next').onclick=()=>{game++;render()};
}
function opening(sim=false){
 main.innerHTML=title(sim?'February 2026   /   Simulation':'December 2026   /   Historical receipts',sim?'Opening calculator':'First observed total',sim?'Full G curve with an illustrative DraftKings distribution. No market record is used.':'DraftKings development archive. A receipt cannot establish the sportsbook’s original release time.',tag(sim?'Synthetic quote':'V3 reduced fit',sim?'warn':'info'))+
 `<div class="controls tools"><button id="history" class="${sim?'':'active'}">December archive</button><button id="simulate" class="${sim?'active':''}">February simulation</button></div>`;
 if(sim)calculator(); else archivedOpening();
 el('history').onclick=()=>opening(false); el('simulate').onclick=()=>opening(true);
}
function archivedOpening(){
 const g=D.games[game], m=g.expected_move, close=m==null?null:g.opening+m;
 main.innerHTML+=archivePicker()+stats([['First observed',g.opening,odds(g.price1,g.price2)+' • Over / Under','dark'],['Predicted close',n(close),'First-observation model'],['Expected move',sign(m),direction(m)+' · points'],['Change by 60 min',pct(g.p_60),'First observed change']])+
 grid(card(`<div class="flex"><h2 style="text-transform:capitalize">${esc(g.away)} at ${esc(g.home)}</h2>${tag('ESPN '+g.espn_id)}</div>
 ${line('DraftKings first receipt',ts(g.observed))}${line('Provider timestamp',ts(g.book_ts_utc))}${line('Prior heartbeat',ts(g.prev))}${line('Scheduled tip',ts(g.tip))}${line('Pre-market V3A total',n(g.pre_model)+' · '+ts(g.asof))}${line('Data quality',esc(g.quality)+' · '+n(g.age,1)+'s age · '+esc(g.status)+' identity')}${line('Prior poll 105–135s earlier',g.bracket?tag('Bracketed','ok'):tag('Unbracketed','warn'))}${line('Release / decision time','Unavailable / unavailable')}
 <div class="gap"></div><button id="tape" class="primary">Inspect four-book market →</button>`),card(`<h2>Closing direction</h2>${split(g.p_up,g.p_flat,g.p_down)}
 <div class="gap"></div>${line('1 / 2 / 3 point probabilities','Unavailable')}${line('Prediction interval','Unavailable')}
 <p>Forecast size and direction probabilities come from separate fits. The mean move can disagree with the most likely direction.</p>
 <p>${D.games.filter(x=>x.expected_move!==null).length} of ${D.games.length} first observations have a prior fit. Earlier observations stay blank. No December observation had timely inputs for full G.</p>`),'equal');
 pickerEvents(()=>opening());el('tape').onclick=()=>go('market');
}
function diagnostic(r,x){
 const m=r.curve.offset+r.curve.terms.reduce((v,[a,b,c])=>v+c*Math.max(-5,Math.min(5,a*x+b)),0);
 const bin=[-2,-1.25,-.75,-.25,.25,.75,1.25,2].filter(y=>m>=y).length;
 const pmf=D.dist[2*bin]; // February slate only
 const prob=f=>pmf.reduce((v,p,i)=>v+(f((i-30)/2)?p:0),0);
 const quant=q=>{let cumulative=0;return (pmf.findIndex(y=>(cumulative+=y)>=q)-30)/2};
 return {m,prob,quant};
}
function calculator(){
 if(!states[state].curve)state=states.indexOf(ready[0]);
 main.innerHTML+=`<div class="banner">Training-season illustration only. The diagnostic distribution includes development games from this season. These probabilities are unsuitable for validation.</div>
 <div class="controls tools">${choices('fixture','Simulated game',ready.map(r=>[states.indexOf(r),r.team1+' at '+r.team2]),state,'grow')}
 <label>Hypothetical DK total <input type="number" id="strike" min="80" max="250" step="0.5" value="${strike}"></label></div><div id="score" aria-live="polite"></div>`;
 function calculate(){
  const x=el('strike').valueAsNumber,r=states[state];
  if(!Number.isFinite(x)||x<80||x>250||!Number.isInteger(2*x)){el('score').innerHTML='<div class="banner">Enter a whole or half point from 80 to 250.</div>';return}
  strike=x;
  const {m,prob,quant}=diagnostic(r,x);
  el('score').innerHTML=stats([['Entered total',x,'Simulated • no prices','dark'],['Predicted close',n(m+x),'G · expanded D−4'],['Expected move',sign(m),direction(m)+' · points'],['Close P10 – P90',n(x+quant(.1),1)+' – '+n(x+quant(.9),1),'Empirical quantiles']])+
  grid(card(`<h2>Illustrative closing direction</h2>${split(prob(y=>y>0),prob(y=>y===0),prob(y=>y<0))}
  <div class="gap"></div>${line('Independent V3A total',n(r.pre_model))}${line('Simulated state',ts(r.asof))}${line('Hypothetical receipt','02-06 14:01:00')}${line('Release / decision time','Unavailable / unavailable')}`),
  card(`<h2>Probability by move size</h2>${tbl(['At least','Up','Down','Either'],[1,2,3].map(t=>[t+' pt',pct(prob(y=>y>=t)),pct(prob(y=>y<=-t)),pct(prob(y=>Math.abs(y)>=t))]))}
  <p>Each threshold includes larger moves. Tail estimates come from a pooled histogram on a half-point grid. Only the curve changes continuously with the opening total.</p><p>${esc(r.model_version)} · No original quote, acceptance evidence or decision record.</p>`),'equal');
 }
 el('strike').oninput=calculate;
 el('fixture').onchange=e=>{state=+e.target.value;calculate()};calculate();
}

const colors=['#007866','#4262c3','#ba6104','#a44386'];
function market(){
 const g=D.games[game], [terms,b64]=g.tape, raw=Uint8Array.from(atob(b64),c=>c.charCodeAt(0));
 const view=new DataView(raw.buffer), rows=[];
 for(let j=0;j<raw.length;j+=12){
  const sec=view.getUint32(j,true);
  rows.push({t:Date.parse(D.start)+1000*sec,books:D.books.map((b,i)=>{
   const code=raw[j+4+2*i], age=raw[j+5+2*i];
   return code===0?{why:'Absent'}:code>250?{why:D.quality[code-250]}:{v:terms[code-1],age};
  })});
 }
 let ix=rows.findIndex(x=>x.t===Date.parse(g.observed));
 if(ix<0)ix=0;
 main.innerHTML=title('December 2026   /   Recorded quotes','Four-book replay','Inspect one receipt at a time. Gaps over 135 seconds break the chart. Missing quotes stay blank.',tag('Archive only','info'))+
 archivePicker()+card(`<div class="flex"><h2>${esc(g.away)} at ${esc(g.home)}</h2><span class="hint">${k(rows.length)} snapshots · tip ${ts(g.tip)}</span></div>
 <div class="tags">${D.books.map((b,j)=>`<span><i class="dot" style="background:${colors[j]}"></i>${b}</span>`).join('')}</div>
 <div id="chart"></div><div class="controls"><button id="minus" aria-label="Earlier poll">−</button><input type="range" id="scrub" min="0" max="${rows.length-1}" value="${ix}" aria-label="Select receipt"><button id="plus" aria-label="Later poll">+</button><b id="time"></b></div>
 <div id="quotes"></div><p>Age is rounded to the nearest second. This view contains only snapshots with at least one recorded market. The chart uses the entire archived path, including later quotes.</p>`);
 const pts=terms.map(t=>t[0]),lo=Math.min(...pts)-.5,hi=Math.max(...pts)+.5;
 const x=t=>54+806*(t-rows[0].t)/Math.max(1,rows.at(-1).t-rows[0].t);
 const y=v=>196-169*(v-lo)/(hi-lo);
 const paths=D.books.map((b,j)=>{
  let d='',last=null;
  for(const r of rows){
   const p=r.books[j].v;
   if(!p){last=null;continue}
   d+=(last==null||r.t-last>135000?'M':'L')+x(r.t).toFixed(2)+' '+y(p[0]).toFixed(2)+'h.1';
   last=r.t;
  }
  return `<path d="${d}" stroke="${colors[j]}" stroke-linecap="round" stroke-width="2.5" opacity=".83" fill="none"/>`;
 }).join('');
 el('chart').innerHTML=`<svg role="img" aria-label="Recorded game totals by sportsbook" viewBox="0 0 888 236" class="chart">
 ${[lo,(lo+hi)/2,hi].map(p=>`<text x="1" y="${y(p)+4}">${n(p,1)}</text><path d="M54 ${y(p)}H860" stroke="#d6e4e1"/>`).join('')}
 ${paths}<path id="cursor" d="M0 12V202" stroke="#233" stroke-dasharray="5 3"/>
 <text x="54" y="225">${ts(rows[0].t,false)}</text><text x="860" text-anchor="end" y="225">${ts(rows.at(-1).t,false)}</text></svg>`;
 function draw(i){
  ix=Math.max(0,Math.min(rows.length-1,i));
  const r=rows[ix];
  el('scrub').value=ix;el('time').textContent=ts(r.t)+' UTC';
  el('minus').disabled=ix===0;el('plus').disabled=ix===rows.length-1;
  el('cursor').setAttribute('transform','translate('+x(r.t)+',0)');
  el('quotes').innerHTML=tbl(['Book','Total','Over','Under','Age','Quality'],r.books.map(({v,why,age},j)=>[D.books[j],v?.[0],sign(v?.[1],0),sign(v?.[2],0),v?age+'s':'—',v?tag('Valid','ok'):tag(esc(why),'warn')]));
 }
 el('minus').onclick=()=>draw(ix-1);el('plus').onclick=()=>draw(ix+1);el('scrub').oninput=e=>draw(+e.target.value);
 el('chart').onclick=e=>{
  const rect=el('chart').firstElementChild.getBoundingClientRect(),target=888*(e.clientX-rect.left)/rect.width;
  draw(rows.reduce((a,r,i)=>Math.abs(x(r.t)-target)<Math.abs(x(rows[a].t)-target)?i:a,0));
 };
 pickerEvents(market);draw(ix);
}
let archive='DraftKings|2026',side='both',cut=1,price='listed';
function performanceView(){
 const [book,year]=archive.split('|'), same=r=>r.book===book&&r.season==year;
 const base=P.comp.filter(r=>same(r)&&r.scope==='all_available'&&r.benchmark==='G');
 const team=P.teams.filter(same), test=team.find(r=>r.model==='team'),g=base.find(r=>r.model==='G');
 const selects=[...new Set(P.teams.map(r=>r.book+'|'+r.season))].map(x=>[x,x.replace('|',' · ')]);
 const selected=r=>same(r)&&r.threshold===cut&&r.side===side;
 const s=P.sides.find(r=>selected(r)&&r.model==='G'), t=P.teamSides.find(selected);
 const fmt=r=>pct(r,2);
 const prob=P.calibration.filter(r=>r.year==year&&r.book===book&&r.event==='abs2'&&r.band==='all');
 const vol=P.variance.find(same), matched=P.matched.find(same);
 main.innerHTML=title('Development   /   Seasons ending 2024–26','Opening line movement','DraftKings and ESPN BET archived opening totals. Predictions use prior seasons or lagged weeks. No fill or release timestamps.',tag('Paper only','warn'))+
 `<div class="controls tools">${choices('dataset','Archive',selects,archive)}${choices('cut','Minimum movement',[0,.5,1,1.5,2,3].map(x=>[x,'Forecast ≥ '+x+' pt']),cut)}${choices('side','Side',[['both','Both sides'],['over','Over'],['under','Under']],side)}</div>`+
 stats([['Archived openings',k(g.n),'Full sample · '+year,'dark'],['V3 direction',pct(g.sign_accuracy),'Changed lines only'],['Team adjustment',pct(test.accuracy),'Changed lines only'],['Error reduction',n(test.gain,3)+' pt','V3 minus adjusted MAE']])+
 grid(card(`<h2>Which model predicts the close?</h2><p>All openings. Lower mean absolute error (MAE) is better.</p>${tbl(['Forecast','MAE','Direction','Gain vs V3'],[['Unchanged',base.find(r=>r.model==='A')],['V3 expanded',g],...['weekly','team','delay14','delay21'].map((m,i)=>[['Weekly update','Weekly + teams','Teams · 14-day lag','Teams · 21-day lag'][i],team.find(r=>r.model===m)])].map(([name,r])=>[name,n(r.mae,3),pct(r.accuracy??r.sign_accuracy),sign(r.gain,3)]),3)}
 <p>Team adjustment uses prior misses for both schools with a seven-day embargo. Its 95% weekly bootstrap interval for error reduction is ${sign(test.week_lo,3)} to ${sign(test.week_hi,3)} points.</p>`),
 card(`<h2>Selected forecasts</h2><p>Magnitude ≥ ${cut} · ${esc(side)} · one hypothetical unit at archived prices.</p>${tbl(['Metric','V3','With teams'],[['Signals','games',k],['Direction on changes','accuracy_changed',pct],['Signed points vs close','signed_clv',sign],['Simulated ROI','roi',fmt],['Weekly 95% low','roi_lo',fmt],['Weekly 95% high','roi_hi',fmt]].map(([label,key,f])=>[label,f(s[key]),f(t[key])]))}
 <p>Each rule selects its own games. A higher direction score can coincide with a lower simulated return. Pushes refund the unit.</p>`),'equal')+
 card(`<h2>Same number of forecasts each week</h2>
 <p>Retrospective check for ${esc(book)} ${year}. For each week, take the strongest team forecasts up to the number of V3 signals at one point. This requires seeing the whole week. The filters above do not change this comparison.</p>
 ${tbl(['Rule','Signals','Mean edge vs close','Simulated ROI'],[['V3 · ≥ 1 pt',k(matched.n),sign(matched.G_clv),pct(matched.G_roi,2)],['Team ranking',k(matched.n),sign(matched.team_clv),pct(matched.team_roi,2)]])}
 <p>${k(matched.overlap)} games in common. Difference in signed points per signal, team minus V3, was ${sign(matched.clv_diff,3)}. The paired 95% weekly interval runs from ${sign(matched.clv_low,3)} to ${sign(matched.clv_high,3)}.</p>`)+
 grid(card(`<h2>Chance of a two-point move</h2><p>All openings · either direction · lower Brier score is better.</p>${tbl(['Estimate','Forecast','Actual','Brier'],[...prob,{...vol,method:'volatility'}].map(r=>[esc(r.method),pct(r.predicted),pct(r.observed),n(r.brier,3)]))}<p>Recent and volatility estimates use lagged weekly data. Calibration can change with the season.</p>`),
 card(`<h2>Did the original terms last?</h2><p>Separate December pilot · eight reduced-model signals ≥ 1 point.</p>${tbl(['Delay','Retained','Lost','Unknown','Retained + close'],P.latency.map(r=>[r.minutes+' min',r.exact,r.confirmed_loss,r.unresolved,r.retained_paired]))}<p>Each poll must show the original line and selected price. Gaps interrupt verification.</p>`),'equal')+
 card(`<div class="flex"><h2>What if the opening number slips?</h2>${choices('cost','Price assumption',[['listed','Listed prices'],['-110','All −110'],['-115','All −115'],['-120','All −120']],price)}</div><p>Fixed V3 selection at ≥ 1 point · DraftKings 2024 and 2026 combined · ${esc(side)}. Only the price and side filters affect this table. The entry total moves against each forecast.</p>
 ${tbl(['Points lost','Signals','Ahead of close','Mean edge','Simulated ROI','Weekly 95% interval'],P.drift.filter(r=>r.season==='pooled'&&r.side===side&&r.pricing===price).map(r=>[n(r.drift,1),k(r.n),pct(r.ahead),sign(r.clv),fmt(r.roi),fmt(r.week_lo)+' to '+fmt(r.week_hi)]))}
 <p>These are hypothetical entry terms. The archive cannot tell us how many minutes it would take to lose a point.</p>`)+
 card(`<details><summary>All prior-season model comparisons</summary>${tbl(['Model','Games','MAE','Change accuracy','Gain vs V3','Adjusted p'],base.map(r=>[esc(r.method),k(r.n),n(r.mae,3),pct(r.sign_accuracy),sign(r.gain,3),n(r.holm,4)]))}<p>Each comparison uses games available to both methods. Repeated searches make these results exploratory.</p></details>`);
 el('dataset').onchange=e=>{archive=e.target.value;performanceView()};
 el('side').onchange=e=>{side=e.target.value;performanceView()};
 el('cut').onchange=e=>{cut=+e.target.value;performanceView()};
 el('cost').onchange=e=>{price=e.target.value;performanceView()};
}
function health(){
 const h=D.health,s=h.summary;
 main.innerHTML=title('Private archive   /   09–21 Dec 2026','Collection health','Last archived heartbeat '+ts(D.end)+' UTC. Current host status is unknown.',tag('Activation blocked','warn'))+
 stats([['Poll coverage',pct(s.observed/s.slots,2),k(s.observed)+' of '+k(s.slots)+' slots','dark'],['Longest gap',n(s.max_gap_s/3600,2)+' h',s.gap_runs+' interruptions'],['Timely full states',h.availability.eligible_for_full_state+' / '+h.availability.rows,'December first receipts'],['Pricing speed',n(h.timing.reprice_p95_ms,3)+' ms','Simulation · 95th percentile']])+
 grid(card(`<h2>Two-minute coverage</h2><p>99% target · first and last dates are partial.</p>${tbl(['UTC date','Captured','Share','Missing'],h.dates.map(r=>[r.utc_date,`<div style="width:125px">${bar(r.capture)}</div>`,pct(r.capture),r.missed]))}`),
 card(`<h2>Book coverage</h2><p>${s.stable_mature} events with stable scheduled tips. A bounded first record requires a prior heartbeat within 180 seconds. Final quotes are five-minute proxies.</p>
 ${tbl(['Book','First valid','Final valid','Bounded + final'],h.coverage.map(r=>[esc(r.book),r.first_valid,r.last_good_300,r.first_bounded_and_last_300]))}
 <div class="gap"></div><h2>Before paper tracking</h2>
 ${line('Host, lock and quota','Unverified')}${line('Automatic restart and restore','Unverified')}${line('First box receipt','Dec 22 · after sample')}${line('2026–27 paper cohort','Inactive')}${line('Capital at risk','$0')}
 <p>The December reduced model has 189 paired forecasts. Its MAE gain is ${n(P.reduced.at(-1).gain,3)} points. The weekly interval includes zero.</p>`));
}
function go(view,sim=false){
 document.querySelectorAll('nav button').forEach(b=>{if(b.dataset.view===view)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
 ({upcoming,opening,market,performance:performanceView,health})[view](sim);
 window.scrollTo(0,0);
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>go(b.dataset.view));
go('performance');

