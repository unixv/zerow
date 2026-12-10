"use strict";
const $=id=>document.getElementById(id);
let state=null,busy=false,lastChange=null,selectedRegion=0;
const orders=[["forage","Gather provisions","+9 food","Keep settlers fed"],["harvest","Cut timber","+8 wood","Collect building materials"],["explore","Scout new territory","−3 food / +1 territory","Reveal more of the map"],["build","Construct a home","−10 wood / +1 home","Make room for more settlers"],["trade","Trade with travelers","−4 wood / +6 food","Exchange timber for food"]];
function el(tag,text,cls){const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;}
function render(){if(!state)return;renderExecution();renderGuidance();$("stats").replaceChildren();for(const [k,label] of [["food","Food"],["wood","Timber"],["population","Settlers"],["homes","Homes"],["territory","Territory"]]){const n=el("div",undefined,"stat");n.append(el("strong",state[k]),el("span",label));$("stats").append(n)}
$("day").textContent="DAY "+(state.turn+1);renderMap();
$("orders").replaceChildren();for(const [key,title,cost,description] of orders){const b=el("button",undefined,"order");const info=el("span",undefined,"order-info"),reason=orderReason(key);info.append(el("strong",title),el("small",reason||description));b.append(info,el("small",orderPreview(key),"order-cost"));if(key===recommend().key&&state.status==="active")b.classList.add("recommended");b.disabled=busy||state.status!=="active"||!!reason;b.title=reason||cost+"; daily food consumption is included in the preview; events may change the result.";b.onclick=()=>move(key);$("orders").append(b)}
$("log").replaceChildren();if(!state.log.length)$("log").append(el("p","The expedition begins. Issue your first order."));for(const item of state.log){const e=el("div",undefined,"entry");e.append(el("strong","Day "+item.turn+" · "+item.event),el("p",item.description));if(item.execution){e.append(el("small",(item.execution.mode==="lakeshark"?"LAKESHARK · "+item.execution.source:"LOCAL FALLBACK")+" · Food "+(item.food>0?"+":"")+item.food+" / Timber "+(item.wood>0?"+":"")+item.wood,"event-evidence"));}$("log").append(e)}
if(state.status!=="active")$("notice").textContent=state.status==="won"?"Settlement established. Expedition successful.":"The settlement has fallen. Begin a new expedition.";
$("reset").disabled=busy;}
async function api(path,body){const r=await fetch(path,body===undefined?{cache:"no-store"}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||"Request failed");return d;}
async function move(action){if(busy)return;busy=true;const started=Date.now();$("notice").textContent="Resolving the next day…";render();const timer=setInterval(()=>{const seconds=Math.floor((Date.now()-started)/1000);$("notice").textContent="Resolving the next day… "+seconds+"s. "+(seconds>=12?"Waiting for world intelligence; your order is still being processed.":"Your order is being processed.");},1000);try{const before=state;state=await api("/api/action",{action,turn:state.turn});lastChange={before,action};$("notice").textContent=""}catch(e){$("notice").textContent=e.message;try{state=await api("/api/state")}catch(_){}}finally{clearInterval(timer);busy=false;render()}}
$("reset").onclick=async()=>{if(!state||busy||!confirm("Start a new expedition and discard this save?"))return;busy=true;render();try{state=await api("/api/reset",{});lastChange=null;$("notice").textContent=""}catch(e){$("notice").textContent=e.message}finally{busy=false;render()}};
api("/api/state").then(s=>{state=s;render()}).catch(e=>{$("notice").textContent=e.message});

function renderExecution(){
 const x=state.execution, panel=$("execution"), live=x&&x.mode==="lakeshark";
 $("mode").textContent=live?"LakeShark · last event verified":state.ai_configured?(x?"LakeShark · last event used fallback":"LakeShark · configured, awaiting first event"):"LakeShark · not configured";
 panel.replaceChildren();
 panel.append(el("div",live?"LIVE EXECUTION":state.ai_configured?(x?"LOCAL FALLBACK":"CONFIGURED · NOT YET VERIFIED"):"LOCAL SIMULATION","signal"+(live?" live":"")));
 if(!x){panel.append(el("p","Choose an order to generate a world event. A successful LakeShark call will show real execution details here."));return;}
 if(!live){panel.append(el("p",failureMessage(x)));if(x.request_id)panel.append(el("small","Request ID","run-label"),el("div",x.request_id,"run-id"));return;}
 const grid=el("div",undefined,"evidence-grid");
 for(const [label,value] of [["Source",x.source==="known"?"Reused knowledge":x.source],["Latency",x.latency_ms===undefined?"Not returned":x.latency_ms+" ms"],["Provider calls",x.provider_calls??"Not returned"],["Learning",x.learning?.status??"Not returned"],["Scoring version",x.scoring_version??"Not returned"],["Input tokens",x.input_tokens??"Not returned"],["Output tokens",x.output_tokens??"Not returned"]]){
   const cell=el("div");cell.append(el("small",label),el("strong",value));grid.append(cell);
 }
 panel.append(grid,el("small","Execution ID","run-label"),el("div",x.run_id,"run-id"));
}

function recommend(){
 if(state.status==="won")return {key:null,title:"Settlement established!",why:"You met every objective."};
 if(state.status==="lost")return {key:null,title:"Your expedition ended",why:"Start again and keep food reserves high."};
 const upkeep=Math.ceil(state.population/2);
 if(state.food<upkeep+10)return {key:"forage",title:"Gather provisions",why:"Keep a food reserve before spending a day on other work."};
 if(state.homes<3)return state.wood>=10?{key:"build",title:"Construct a home",why:"More homes provide room for settlers and advance your objective."}:{key:"harvest",title:"Cut timber",why:"You need 10 timber to construct a home."};
 if(state.territory<5)return {key:"explore",title:"Scout new territory",why:"Reveal another region and advance your exploration objective."};
 if(state.population<6)return state.food<18?{key:"forage",title:"Gather provisions",why:"Population can grow every third day with at least 12 food and housing space."}:{key:"harvest",title:"Cut timber",why:"Keep working while your population grows every third day."};
 return {key:"forage",title:"Gather provisions",why:"Maintain your food reserve."};
}
function renderGuidance(){
 const r=recommend(),goals=$("goals");goals.replaceChildren();
 for(const [key,label,target] of [["homes","Homes",3],["territory","Territory",5],["population","Settlers",6]]){
   const item=el("div",undefined,"goal"),count=Math.min(state[key],target);
   item.append(el("strong",label+" "+count+" / "+target));
   const p=document.createElement("progress");p.max=target;p.value=count;p.setAttribute("aria-label",label);item.append(p);goals.append(item);
 }
 $("recommendation").textContent=r.title;$("advice").textContent=r.why;
 $("upkeep").textContent="Each order advances one day. Previews include food consumption and expected growth, before world events. Your settlers currently eat "+Math.ceil(state.population/2)+" food per day. Growth is checked every third day with at least 12 food after your order and space for newcomers (4 settlers per home).";
 const result=$("turn-result");result.replaceChildren();
 const latest=state.log[0];
 if(latest?.net){result.append(el("strong","Last order: "+(orders.find(o=>o[0]===latest.action)?.[1]||latest.action)));const changes=Object.entries(latest.net).filter(([,value])=>value!==0).map(([key,value])=>signed(value)+" "+({wood:"timber",population:"settlers",territory:"territory"}[key]||key));result.append(el("p",changes.length?changes.join(" · "):"No net resource change"));result.append(el("small","Food consumed: "+latest.upkeep+" · Event: "+signed(latest.food)+" food, "+signed(latest.wood)+" timber"));if(latest.net.population>0)result.append(el("p","A new settler arrived: sufficient provisions and housing allowed population growth."));if(latest.net.population<0)result.append(el("p","A settler was lost because food reserves reached zero."));}
}

function signed(value){return (value>0?"+":"")+value;}
function orderReason(key){return key==="build"&&state.wood<10?"Requires 10 timber":key==="trade"&&state.wood<4?"Requires 4 timber":key==="explore"&&state.food<3?"Requires 3 food before daily consumption":"";}
function orderPreview(key){
 const effects={forage:[9,0],harvest:[0,8],explore:[-3,0],build:[0,-10],trade:[6,-4]}[key];
 const grows=(state.turn+1)%3===0&&state.food+effects[0]>=12&&state.population<(state.homes+(key==="build"?1:0))*4;
 const remaining=Math.max(0,state.food+effects[0]-Math.ceil((state.population+(grows?1:0))/2)),food=remaining-state.food;
 return signed(food)+" food"+(effects[1]?" / "+signed(effects[1])+" timber":"")+(key==="explore"?" / +1 territory":key==="build"?" / +1 home":"")+" before events"+(remaining===0?" · starvation risk":"");
}
const terrainNames=["Settlement camp","River meadow","Pine woodland","Northern ridge","Open grassland"];
function renderMap(){
 const world=$("world");world.replaceChildren();selectedRegion=Math.min(selectedRegion,Math.max(0,state.territory-1));
 for(let i=0;i<15;i++){
  const visible=i<state.territory,t=el("button",undefined,"tile"+(visible?"":" fog")+(i===selectedRegion?" selected":""));
  t.type="button";t.disabled=!visible;
  const homes=visible&&i===0?state.homes:0;
  t.append(el("span",visible?(homes?"⌂":i%3===0?"▲":"✦"):"·","terrain-icon"));
  if(visible){t.append(el("small",homes?homes+" home"+(homes===1?"":"s"):"Surveyed"));t.setAttribute("aria-label","Territory "+(i+1)+": "+terrainNames[i%terrainNames.length]+(homes?", "+homes+" homes":""));t.setAttribute("aria-pressed",i===selectedRegion?"true":"false");t.onclick=()=>{selectedRegion=i;renderMap();};}
  else t.setAttribute("aria-label","Unexplored territory "+(i+1));
  world.append(t);
 }
 const info=$("region-detail");info.replaceChildren(el("strong","Territory "+(selectedRegion+1)+" · "+terrainNames[selectedRegion%terrainNames.length]),el("p",selectedRegion===0?"Your settlement houses "+state.population+" settlers across "+state.homes+" homes. Housing capacity: "+state.homes*4+" settlers.":"Surveyed land on the northern reach. Choose Scout new territory to reveal the next region."));
}
function failureMessage(x){
 const messages={upstream_timeout:"World intelligence took too long. A local event kept your expedition moving.",upstream_unreachable:"World intelligence could not be reached. A local event was applied.",upstream_http_error:"World intelligence returned an error. A local event was applied.",invalid_json:"World intelligence returned unreadable data. A local event was applied.",invalid_event:"World intelligence returned an event outside the game rules. A local event was applied.",unexpected_response_contract:"The world intelligence response did not match the game contract. A local event was applied.",adapter_error:"The world intelligence adapter encountered an error. A local event was applied."};
 return (messages[x.reason]||"Local event applied: "+x.reason)+(x.http_status?" HTTP "+x.http_status+".":"")+(x.upstream_code?" "+x.upstream_code+".":"");
}
