"use strict";
const $=id=>document.getElementById(id);
let state=null,busy=false,lastChange=null;
const orders=[["forage","Gather provisions","+9 food","Keep settlers fed"],["harvest","Cut timber","+8 wood","Collect building materials"],["explore","Scout new territory","−3 food / +1 territory","Reveal more of the map"],["build","Construct a home","−10 wood / +1 home","Make room for more settlers"],["trade","Trade with travelers","−4 wood / +6 food","Exchange timber for food"]];
function el(tag,text,cls){const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;}
function render(){if(!state)return;renderExecution();renderGuidance();$("stats").replaceChildren();for(const [k,label] of [["food","Food"],["wood","Timber"],["population","Settlers"],["homes","Homes"],["territory","Territory"]]){const n=el("div",undefined,"stat");n.append(el("strong",state[k]),el("span",label));$("stats").append(n)}
$("day").textContent="DAY "+(state.turn+1);$("world").replaceChildren();for(let i=0;i<15;i++){const visible=i<state.territory;const t=el("div",visible?(i===0?"⌂":i%3===0?"▲":"✦"):"·","tile"+(visible?"":" fog"));t.title=visible?"Surveyed territory "+(i+1):"Unexplored";$("world").append(t)}
$("orders").replaceChildren();for(const [key,title,cost,description] of orders){const b=el("button",undefined,"order");const info=el("span",undefined,"order-info");info.append(el("strong",title),el("small",description));b.append(info,el("small",cost,"order-cost"));if(key===recommend().key&&state.status==="active")b.classList.add("recommended");b.disabled=busy||state.status!=="active"||(key==="build"&&state.wood<10)||(key==="trade"&&state.wood<4)||(key==="explore"&&state.food<3);b.onclick=()=>move(key);$("orders").append(b)}
$("log").replaceChildren();if(!state.log.length)$("log").append(el("p","The expedition begins. Issue your first order."));for(const item of state.log){const e=el("div",undefined,"entry");e.append(el("strong","Day "+item.turn+" · "+item.event),el("p",item.description));if(item.execution){e.append(el("small",(item.execution.mode==="lakeshark"?"LAKESHARK · "+item.execution.source:"LOCAL FALLBACK")+" · Food "+(item.food>0?"+":"")+item.food+" / Timber "+(item.wood>0?"+":"")+item.wood,"event-evidence"));}$("log").append(e)}
if(state.status!=="active")$("notice").textContent=state.status==="won"?"Settlement established. Expedition successful.":"The settlement has fallen. Begin a new expedition.";
$("reset").disabled=busy;}
async function api(path,body){const r=await fetch(path,body===undefined?{cache:"no-store"}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||"Request failed");return d;}
async function move(action){if(busy)return;busy=true;$("notice").textContent=state.ai_configured?"LakeShark is resolving the next day. New scenarios may take longer to learn.":"Resolving the next day…";render();try{const before=state;state=await api("/api/action",{action,turn:state.turn});lastChange={before,action};$("notice").textContent=""}catch(e){$("notice").textContent=e.message;try{state=await api("/api/state")}catch(_){}}finally{busy=false;render()}}
$("reset").onclick=async()=>{if(!state||busy||!confirm("Start a new expedition and discard this save?"))return;busy=true;render();try{state=await api("/api/reset",{});lastChange=null;$("notice").textContent=""}catch(e){$("notice").textContent=e.message}finally{busy=false;render()}};
api("/api/state").then(s=>{state=s;render()}).catch(e=>{$("notice").textContent=e.message});

function renderExecution(){
 const x=state.execution, panel=$("execution"), live=x&&x.mode==="lakeshark";
 $("mode").textContent=live?"LakeShark · last event verified":state.ai_configured?(x?"LakeShark · last event used fallback":"LakeShark · configured, awaiting first event"):"LakeShark · not configured";
 panel.replaceChildren();
 panel.append(el("div",live?"LIVE EXECUTION":state.ai_configured?(x?"LOCAL FALLBACK":"CONFIGURED · NOT YET VERIFIED"):"LOCAL SIMULATION","signal"+(live?" live":"")));
 if(!x){panel.append(el("p","Choose an order to generate a world event. A successful LakeShark call will show real execution details here."));return;}
 if(!live){panel.append(el("p","Local event applied: "+x.reason));return;}
 const grid=el("div",undefined,"evidence-grid");
 for(const [label,value] of [["Source",x.source],["Latency",x.latency_ms===undefined?"Not returned":x.latency_ms+" ms"],["AI calls",x.provider_calls??"Not returned"],["Input tokens",x.input_tokens??"Not returned"],["Output tokens",x.output_tokens??"Not returned"]]){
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
 for(const [key,label,target] of [["homes","Homes",3],["territory","Regions",5],["population","Settlers",6]]){
   const item=el("div",undefined,"goal"),count=Math.min(state[key],target);
   item.append(el("strong",label+" "+count+" / "+target));
   const p=document.createElement("progress");p.max=target;p.value=count;p.setAttribute("aria-label",label);item.append(p);goals.append(item);
 }
 $("recommendation").textContent=r.title;$("advice").textContent=r.why;
 $("upkeep").textContent="Each order advances one day. Your people currently eat "+Math.ceil(state.population/2)+" food per day; world events may change your resources.";
 const result=$("turn-result");result.replaceChildren();
 if(lastChange){const before=lastChange.before;result.append(el("strong","Last order: "+orders.find(o=>o[0]===lastChange.action)[1]));const changes=["food","wood","population","homes","territory"].filter(k=>state[k]!==before[k]).map(k=>(state[k]-before[k]>0?"+":"")+(state[k]-before[k])+" "+({wood:"timber",population:"settlers",territory:"regions"}[k]||k));result.append(el("p",changes.length?changes.join(" · "):"No net resource change"));}
}
