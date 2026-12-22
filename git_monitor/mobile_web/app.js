"use strict";
const $=id=>document.getElementById(id);
let names=[];
const states=new Set(["IDLE","BUSY","OFFLINE","UNKNOWN"]);
const jobPattern=/^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/actions\/runs\/[1-9]\d*\/job\/[1-9]\d*$/;
let active=false, request=null, lastEvent=null, alerts=false, timer=null;
function text(tag,value,cls){const e=document.createElement(tag);e.textContent=String(value);if(cls)e.className=cls;return e;}
function elapsed(ts,server){if(!Number.isFinite(ts)||!Number.isFinite(server)||ts>server)return "";const s=Math.floor(server-ts);return Math.floor(s/3600)+"h "+Math.floor(s/60)%60+"m elapsed";}
function renderRows(data){
  const root=$("runners");root.replaceChildren();
  const rows=data&&Array.isArray(data.runners)?data.runners:[];
  if(rows.length)names=rows.map(r=>String(r.name));
  else if(data&&data.age_seconds===null)names=[]; // Explicit desktop access reset.
  for(const name of names){
    const row=data&&data.fresh?rows.find(r=>r.name===name):null;
    const state=row&&states.has(row.state)?row.state:"UNKNOWN";
    const card=document.createElement("article");card.className="runner "+state.toLowerCase();
    const line=document.createElement("div");line.className="line";const lamp=document.createElement("span");lamp.className="lamp";lamp.setAttribute("aria-hidden","true");
    line.append(lamp,text("span",name));card.append(line,text("div",state==="BUSY"&&row&&row.tag?row.tag:state,"state"));
    if(state==="BUSY"&&typeof row.url==="string"&&jobPattern.test(row.url)){
      if(row.process)card.append(text("div",row.process,"process"));
      const e=elapsed(row.started_at,data.server_time);if(e)card.append(text("div",e,"sub"));
      const link=text("a","Open job","job");link.href=row.url;link.target="_blank";link.rel="noopener noreferrer";card.append(link);
    }else if(state==="BUSY")card.append(text("p","Assignment not yet verified","sub"));
    root.append(card);
  }
}
function showPair(yes){active=!yes;$("pair").hidden=!yes;$("dashboard").hidden=yes;}
function render(data){
  showPair(false);renderRows(data);
  $("fresh").textContent=data.fresh?"Updated "+data.age_seconds+"s ago":"Status unavailable · no fresh desktop snapshot";
  const events=$("events");events.replaceChildren();
  const list=Array.isArray(data.completions)?data.completions:[];
  for(const item of list.slice(-12).reverse()){
    const li=text("li",(item.outcome==="success"?"Succeeded":"Failed")+" · "+new Date(item.at*1000).toLocaleTimeString([], {hour:"numeric",minute:"2-digit"}),item.outcome==="success"?"ok":"bad");events.append(li);
    if(alerts&&lastEvent!==null&&item.id>lastEvent&&"Notification" in window&&Notification.permission==="granted"){
      navigator.serviceWorker.ready.then(reg=>reg.showNotification("Git Monitor",{body:"Observed job "+(item.outcome==="success"?"completed successfully":"failure"),tag:"git-monitor-"+item.id})).catch(()=>{});
    }
  }
  if(!list.length)events.append(text("li","No completed tracked jobs observed yet.","sub"));
  if(list.length)lastEvent=Math.max(...list.map(e=>e.id));
}
async function refresh(){
  if(request)return;
  request=new AbortController();
  const timeout=setTimeout(()=>request&&request.abort(),7000);
  try{
    const res=await fetch("/api/status",{cache:"no-store",credentials:"same-origin",signal:request.signal});
    if(res.status===401){names=[];showPair(true);renderRows(null);return;}
    if(!res.ok)throw Error("unavailable");
    render(await res.json());
  }catch(e){
    renderRows(null);$("fresh").textContent="Monitor unreachable · status unknown";$("events").replaceChildren();
    if(!active)$("pair-error").textContent="Cannot reach the desktop monitor. Check Wi-Fi and HTTPS.";
  }finally{clearTimeout(timeout);request=null;}
}
$("pair-form").addEventListener("submit",async e=>{
  e.preventDefault();$("pair-error").textContent="";
  try{
    const res=await fetch("/api/pair",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code:$("code").value.trim()}),credentials:"same-origin",cache:"no-store"});
    if(!res.ok){$("pair-error").textContent=res.status===429?"Too many attempts. Try again in a minute.":"Pairing closed, expired, or code incorrect. Start pairing on the desktop.";return;}
    $("code").value="";showPair(false);refresh();
  }catch(e){$("pair-error").textContent="Could not reach the desktop monitor.";}
});
$("refresh").addEventListener("click",refresh);
$("logout").addEventListener("click",async()=>{try{const res=await fetch("/api/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}",credentials:"same-origin"});if(!res.ok)throw Error("disconnect unavailable");names=[];showPair(true);renderRows(null);$("events").replaceChildren();}catch(e){$("fresh").textContent="Could not forget this phone · retry when connected";}});
$("notify").addEventListener("click",async()=>{if(!("Notification" in window)){ $("notify").textContent="Alerts not supported";return; }alerts=(await Notification.requestPermission())==="granted";$("notify").textContent=alerts?"Open-app alerts enabled":"Alerts not enabled";});
renderRows(null);
if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js",{scope:"/"}).catch(()=>{});
refresh();timer=setInterval(()=>{if(!document.hidden)refresh();},10000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
