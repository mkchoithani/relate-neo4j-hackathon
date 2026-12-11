"""Write a single, self-contained HTML file: an interactive map of the call graph.
Click a node to light up its blast radius (everything that reaches it) and the
tests that cover it. No server, no CDN; open the file in any browser."""
from __future__ import annotations

import json

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Blast Radius · __TITLE__</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0f1115;--panel:#171a21;--line:#2a2f3a;--txt:#e6e8ee;--mut:#8b93a7;
--fn:#5b8def;--cls:#b07cf0;--test:#3fb37f;--hit:#f2994a;--sel:#ff5d5d}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--txt);display:flex;height:100vh}
#side{flex:0 0 340px;padding:18px;border-right:1px solid var(--line);background:var(--panel);overflow:auto}
h1{font-size:17px;margin:0 0 4px}p.m{color:var(--mut);margin:0 0 14px;font-size:13px}
input{width:100%;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--txt)}
.lg{display:flex;gap:12px;flex-wrap:wrap;margin:12px 0;font-size:12px;color:var(--mut)}
.lg i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}
#info h2{font-size:14px;margin:16px 0 6px;word-break:break-all}#info .k{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.04em;margin-top:12px}
#info ul{margin:4px 0;padding-left:16px}#info li{word-break:break-all;cursor:pointer}#info li:hover{color:var(--hit)}
.big{font-size:26px;font-weight:600}.row{display:flex;gap:18px}
canvas{flex:1;min-width:0;display:block;cursor:grab}
@media (max-width:820px){body{flex-direction:column}#side{flex:0 0 auto;max-height:48vh;border-right:0;border-bottom:1px solid var(--line)}canvas{min-height:0}}
</style></head><body>
<div id="side"><h1>Blast Radius</h1><p class="m">__TITLE__ · __N__ symbols · stored in Relate</p>
<input id="q" placeholder="Search a function or class…" autocomplete="off">
<div class="lg"><span><i style="background:var(--fn)"></i>function</span><span><i style="background:var(--cls)"></i>class</span>
<span><i style="background:var(--test)"></i>test</span><span><i style="background:var(--hit)"></i>affected</span><span><i style="background:var(--sel)"></i>selected</span></div>
<div id="info"><p class="m">Click a node to see what breaks if it changes, and which tests to run.</p></div></div>
<canvas id="c"></canvas>
<script>
const G=__DATA__;
let seed=42;const rnd=()=>{seed=(seed*1664525+1013904223)%4294967296;return seed/4294967296};  // same layout every time
const byId=new Map(G.nodes.map((n,i)=>[n.id,Object.assign(n,{i,x:Math.cos(i)*300*rnd(),y:Math.sin(i)*300*rnd(),vx:0,vy:0})]));
const E=G.edges.filter(e=>byId.has(e.s)&&byId.has(e.t)).map(e=>({...e,a:byId.get(e.s),b:byId.get(e.t)}));
const inbound=new Map();E.filter(e=>e.type==='CALLS').forEach(e=>(inbound.get(e.t)||inbound.set(e.t,[]).get(e.t)).push(e.s));
const methods=new Map();E.filter(e=>e.type==='HAS_METHOD').forEach(e=>(methods.get(e.s)||methods.set(e.s,[]).get(e.s)).push(e.t));
const cv=document.getElementById('c'),cx=cv.getContext('2d');let W,H,sc=1,ox=0,oy=0,sel=null,hit=new Map();
function size(){W=cv.width=cv.clientWidth*devicePixelRatio;H=cv.height=cv.clientHeight*devicePixelRatio}addEventListener('resize',size);size();
function radius(id){const seeds=[id,...(methods.get(id)||[])],d=new Map();let fr=seeds.map(s=>[s,0]);seeds.forEach(s=>d.set(s,0));
 while(fr.length){const [n,k]=fr.shift();(inbound.get(n)||[]).forEach(c=>{if(!d.has(c)){d.set(c,k+1);fr.push([c,k+1])}})}seeds.forEach(s=>d.delete(s));return d}
function pick(n){sel=n;hit=radius(n.id);const fns=[...hit].filter(([k])=>!byId.get(k).is_test).sort((a,b)=>a[1]-b[1]),ts=[...hit].filter(([k])=>byId.get(k).is_test);
 const mods=new Set(fns.map(([k])=>byId.get(k).module));const li=a=>a.map(([k,d])=>`<li data-id="${k}">${k} <span style="color:var(--mut)">· ${d} hop${d>1?'s':''}</span></li>`).join('');
 document.getElementById('info').innerHTML=`<h2>${n.id}</h2><div style="color:var(--mut);font-size:12px">${n.path}:${n.line}</div>${n.doc?`<p>${n.doc}</p>`:''}
 <div class="row" style="margin-top:12px"><div><div class="big">${fns.length}</div><div class="k" style="margin:0">dependents</div></div><div><div class="big">${mods.size}</div><div class="k" style="margin:0">modules</div></div><div><div class="big" style="color:${ts.length?'var(--test)':'var(--sel)'}">${ts.length}</div><div class="k" style="margin:0">tests</div></div></div>
 ${fns.length?`<div class="k">Affected code</div><ul>${li(fns)}</ul>`:''}<div class="k">Tests to run</div>${ts.length?`<ul>${li(ts)}</ul>`:'<p style="color:var(--sel)">No test reaches this. Changing it is a blind spot.</p>'}`;
 document.querySelectorAll('#info li').forEach(el=>el.onclick=()=>pick(byId.get(el.dataset.id)))}
function step(){const N=G.nodes;for(const a of N){a.vx-=a.x*0.0009;a.vy-=a.y*0.0009}
 for(let i=0;i<N.length;i++)for(let j=i+1;j<N.length;j++){const a=N[i],b=N[j];let dx=a.x-b.x,dy=a.y-b.y,d2=dx*dx+dy*dy+.01;if(d2>90000)continue;const f=900/d2;a.vx+=dx*f;a.vy+=dy*f;b.vx-=dx*f;b.vy-=dy*f}
 for(const e of E){const dx=e.b.x-e.a.x,dy=e.b.y-e.a.y,d=Math.sqrt(dx*dx+dy*dy)||1,f=(d-60)*0.004;e.a.vx+=dx/d*f*d/60;e.a.vy+=dy/d*f*d/60;e.b.vx-=dx/d*f*d/60;e.b.vy-=dy/d*f*d/60}
 for(const a of N){a.vx*=.82;a.vy*=.82;a.x+=a.vx;a.y+=a.vy}}
const T=(x,y)=>[(x*sc+ox)*devicePixelRatio+W/2,(y*sc+oy)*devicePixelRatio+H/2];
function draw(){cx.clearRect(0,0,W,H);const s=getComputedStyle(document.body),col=v=>s.getPropertyValue(v);
 for(const e of E){const lit=sel&&(hit.has(e.a.id)||e.a===sel)&&(hit.has(e.b.id)||e.b===sel||(methods.get(sel.id)||[]).includes(e.b.id));cx.strokeStyle=lit?col('--hit'):col('--line');cx.lineWidth=lit?2:1;cx.globalAlpha=sel&&!lit?.35:1;
  const [x1,y1]=T(e.a.x,e.a.y),[x2,y2]=T(e.b.x,e.b.y);cx.beginPath();cx.moveTo(x1,y1);cx.lineTo(x2,y2);cx.stroke();
  if(e.type==='CALLS'){const an=Math.atan2(y2-y1,x2-x1),r=7*devicePixelRatio,hx=x2-Math.cos(an)*r,hy=y2-Math.sin(an)*r;cx.beginPath();cx.moveTo(hx,hy);cx.lineTo(hx-Math.cos(an-.4)*7,hy-Math.sin(an-.4)*7);cx.lineTo(hx-Math.cos(an+.4)*7,hy-Math.sin(an+.4)*7);cx.fillStyle=cx.strokeStyle;cx.fill()}}
 cx.globalAlpha=1;cx.font=`${11*devicePixelRatio}px system-ui`;
 for(const n of G.nodes){const [x,y]=T(n.x,n.y);const c=n===sel?'--sel':hit.has(n.id)?(n.is_test?'--test':'--hit'):n.is_test?'--test':n.is_class?'--cls':'--fn';
  cx.globalAlpha=sel&&n!==sel&&!hit.has(n.id)?.35:1;cx.fillStyle=col(c);cx.beginPath();cx.arc(x,y,(n===sel?8:5)*devicePixelRatio,0,7);cx.fill();
  if(sc>.7||n===sel||hit.has(n.id)){cx.fillStyle=col('--txt');cx.fillText(n.is_class?n.name:(n.id.split('.').slice(-2).join('.')),x+8*devicePixelRatio,y+4*devicePixelRatio)}}
 cx.globalAlpha=1}
function fit(){const N=G.nodes;if(!N.length)return;let x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;for(const n of N){x0=Math.min(x0,n.x);x1=Math.max(x1,n.x);y0=Math.min(y0,n.y);y1=Math.max(y1,n.y)}
 sc=Math.min(cv.clientWidth/(x1-x0+160),cv.clientHeight/(y1-y0+80),2);ox=-(x0+x1)/2*sc;oy=-(y0+y1)/2*sc}
let userMoved=false;for(let t=0;t<600;t++)step();fit();  // settle the layout before the first frame
(function loop(){draw();requestAnimationFrame(loop)})();
let drag=null;cv.onmousedown=e=>{userMoved=true;drag={x:e.clientX,y:e.clientY,ox,oy,moved:false}};
addEventListener('mousemove',e=>{if(!drag)return;ox=drag.ox+(e.clientX-drag.x);oy=drag.oy+(e.clientY-drag.y);if(Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y)>3)drag.moved=true});
addEventListener('mouseup',e=>{if(drag&&!drag.moved){const r=cv.getBoundingClientRect();let best=null,bd=1e9;for(const n of G.nodes){const [x,y]=T(n.x,n.y),dx=x/devicePixelRatio-(e.clientX-r.left),dy=y/devicePixelRatio-(e.clientY-r.top),d=dx*dx+dy*dy;if(d<bd){bd=d;best=n}}
 if(best&&bd<200)pick(best);else{sel=null;hit=new Map()}}drag=null});
cv.onwheel=e=>{e.preventDefault();userMoved=true;sc*=e.deltaY<0?1.1:1/1.1};
function fromHash(){const q=decodeURIComponent(location.hash.slice(1));if(!q)return;const n=G.nodes.find(n=>n.id===q)||G.nodes.find(n=>n.id.endsWith('.'+q));if(n){document.getElementById('q').value=q;pick(n)}}
addEventListener('hashchange',fromHash);fromHash();
document.getElementById('q').oninput=e=>{const q=e.target.value.toLowerCase();if(!q)return;const n=G.nodes.find(n=>n.id.toLowerCase().endsWith(q))||G.nodes.find(n=>n.id.toLowerCase().includes(q));if(n){pick(n);userMoved=true;ox=-n.x*sc;oy=-n.y*sc}};
</script></body></html>"""


def render(data: dict, title: str) -> str:
    return (TEMPLATE.replace("__TITLE__", title).replace("__N__", str(len(data["nodes"])))
            .replace("__DATA__", json.dumps(data).replace("</", "<\\/")))
