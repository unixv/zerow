"use strict";
const $=id=>document.getElementById(id);
let state=null,busy=false;
const orders=[["forage","Gather provisions","+9 food"],["harvest","Cut timber","+8 wood"],["explore","Scout new territory","−3 food / +1 territory"],["build","Construct a home","−10 wood"],["trade","Trade with travelers","−4 wood / +6 food"]];
function el(tag,text,cls){const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;}
function render(){if(!state)return;renderExecution();$("stats").replaceChildren();for(const [k,label] of [["food","Food"],["wood","Timber"],["population","Settlers"],["homes","Homes"],["territory","Territory"]]){const n=el("div",undefined,"stat");n.append(el("strong",state[k]),el("span",label));$("stats").append(n)}
$("day").textContent="DAY "+(state.turn+1);$("world").replaceChildren();for(let i=0;i<15;i++){const visible=i<state.territory;const t=el("div",visible?(i===0?"⌂":i%3===0?"▲":"✦"):"·","tile"+(visible?"":" fog"));t.title=visible?"Surveyed territory "+(i+1):"Unexplored";$("world").append(t)}
$("orders").replaceChildren();for(const [key,title,cost] of orders){const b=el("button",undefined,"order");b.append(el("strong",title),el("small",cost));b.disabled=busy||state.status!=="active"||(key==="build"&&state.wood<10)||(key==="trade"&&state.wood<4)||(key==="explore"&&state.food<3);b.onclick=()=>move(key);$("orders").append(b)}
$("log").replaceChildren();if(!state.log.length)$("log").append(el("p","The expedition begins. Issue your first order."));for(const item of state.log){const e=el("div",undefined,"entry");e.append(el("strong","Day "+item.turn+" · "+item.event),el("p",item.description));if(item.execution){e.append(el("small",(item.execution.mode==="lakeshark"?"LAKESHARK · "+item.execution.source:"LOCAL FALLBACK")+" · Food "+(item.food>0?"+":"")+item.food+" / Timber "+(item.wood>0?"+":"")+item.wood,"event-evidence"));}$("log").append(e)}
if(state.status!=="active")$("notice").textContent=state.status==="won"?"Settlement established. Expedition successful.":"The settlement has fallen. Begin a new expedition.";
$("reset").disabled=busy;}
async function api(path,body){const r=await fetch(path,body===undefined?{cache:"no-store"}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(d.error||"Request failed");return d;}
async function move(action){if(busy)return;busy=true;$("notice").textContent="Resolving the next day…";render();try{state=await api("/api/action",{action,turn:state.turn});$("notice").textContent=""}catch(e){$("notice").textContent=e.message;try{state=await api("/api/state")}catch(_){}}finally{busy=false;render()}}
$("reset").onclick=async()=>{if(!state||busy||!confirm("Start a new expedition and discard this save?"))return;busy=true;render();try{state=await api("/api/reset",{});$("notice").textContent=""}catch(e){$("notice").textContent=e.message}finally{busy=false;render()}};
api("/api/state").then(s=>{state=s;render()}).catch(e=>{$("notice").textContent=e.message});

function renderExecution(){
 const x=state.execution, panel=$("execution"), live=x&&x.mode==="lakeshark";
 $("mode").textContent=live?"LAKESHARK · LAST TURN VERIFIED":state.ai_configured?"LAKESHARK · READY / LOCAL FALLBACK":"LOCAL SIMULATION";
 panel.replaceChildren();
 panel.append(el("div",live?"LIVE EXECUTION":state.ai_configured?"INTELLIGENCE LINK READY":"LOCAL SIMULATION","signal"+(live?" live":"")));
 if(!x){panel.append(el("p","Issue an order to see the actual execution evidence."));return;}
 if(!live){panel.append(el("p","Local event applied: "+x.reason));return;}
 const grid=el("div",undefined,"evidence-grid");
 for(const [label,value] of [["Source",x.source],["Latency",x.latency_ms===undefined?"Not returned":x.latency_ms+" ms"],["Input tokens",x.input_tokens??"Not returned"],["Output tokens",x.output_tokens??"Not returned"]]){
   const cell=el("div");cell.append(el("small",label),el("strong",value));grid.append(cell);
 }
 panel.append(grid,el("small","Execution ID","run-label"),el("div",x.run_id,"run-id"));
}
