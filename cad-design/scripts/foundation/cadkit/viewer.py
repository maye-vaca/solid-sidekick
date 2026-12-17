"""Build an offline, interactive browser viewer from a folder of STL files.

Install: python -m pip install trimesh numpy
Run: python -m cadkit.viewer "C:\\path\\to\\stls" --units mm
Optional: --output "C:\\path\\viewer.html" --no-open

Reads .stl files directly inside the folder, including uppercase extensions.
Preserves all coordinates: parts exported in assembled positions appear as an
assembly; independently centered parts will overlap. No unit conversion is made.
The output HTML embeds every mesh and needs no server, internet or source files.
STL has no colors; standalone imports use a deterministic palette. Assemblies
created by cadkit use explicit component colors and metadata instead.
"""

import argparse
import json
from pathlib import Path
import sys
import webbrowser

import numpy as np
import trimesh

from .scene import display_color, packed_geometry


def load_components(folder):
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"STL folder does not exist or is not a directory: {folder}")
    paths = sorted(
        (path for path in folder.iterdir() if path.is_file() and path.suffix.lower() == ".stl"),
        key=lambda path: path.name.casefold(),
    )
    if not paths:
        raise ValueError(f"No STL files found directly inside: {folder}")
    components = []
    for path in paths:
        try:
            mesh = trimesh.load_mesh(path, file_type="stl", process=True)
        except (OSError, ValueError, TypeError, IndexError) as error:
            raise ValueError(f"Could not read STL '{path.name}': {error}") from error
        if not isinstance(mesh, trimesh.Trimesh) or mesh.is_empty or not len(mesh.faces):
            raise ValueError(f"STL contains no triangles: {path.name}")
        if not np.isfinite(mesh.vertices).all():
            raise ValueError(f"STL contains non-finite coordinates: {path.name}")
        if not np.isfinite(mesh.face_normals).all() or not np.any(mesh.area_faces > 0):
            raise ValueError(f"STL contains no usable triangle surfaces: {path.name}")
        components.append((path.name, mesh))
    return components


def viewer_data(components):
    packed = packed_geometry(components)
    return {key: packed[key] for key in ("parts", "extent", "bounds")}


THEME_CSS = r'''
:root{color-scheme:light;--canvas-color:#f0f3f6;--text:#17212e;--muted:#526174;
--surface:#fff;--control:#fff;--control-text:#24374a;--border:#788b9f;--divider:#d5dce3;
--hover:#e8f0f8;--selected:#e3effb;--selected-text:#174e83;--accent:#2467a4;
--error-background:#fff0ee;--error-text:#9b2424;--error-border:#be4646;--notice:#805000;
--measurement:#a65c00;--marker:#ffc45c;--shadow:#18283a0c}
:root[data-theme=dark]{color-scheme:dark;--canvas-color:#101923;--text:#edf3f7;--muted:#b9c9d3;
--surface:#172634;--control:#263e50;--control-text:#edf3f7;--border:#8da7b8;--divider:#354b5b;
--hover:#36536a;--selected:#305467;--selected-text:#edf3f7;--accent:#70d7e9;
--error-background:#5e2027;--error-text:#fff;--error-border:#ff9b9b;--notice:#ffd080;
--measurement:#ffd080;--marker:#ffd080;--shadow:#00000026}
.theme-control{display:inline-flex;align-items:center;gap:8px;min-height:36px;color:var(--control-text)}
.theme-control select{font:inherit;min-height:36px;max-width:100%;padding:5px 8px;
background:var(--control);color:var(--control-text);border:1px solid var(--border);border-radius:7px}
#theme-status{font-size:12px;color:var(--notice);overflow-wrap:anywhere;flex-basis:100%}
#theme-status:empty{display:none}
'''


THEME_SCRIPT = r'''
const viewerTheme=(()=>{
 const root=document.documentElement,system=matchMedia("(prefers-color-scheme: dark)");
 const framed=window.parent!==window,key="cadkit-viewer-theme",choices=["system","light","dark"];
 let preference="system",warning="",background=[];
 function controls(){
  const control=document.getElementById("theme"),status=document.getElementById("theme-status");
  if(control)control.value=preference;
  if(status)status.textContent=warning;
 }
 function apply(){
  const theme=preference==="system"?(system.matches?"dark":"light"):preference;
  const changed=root.dataset.theme!==theme;root.dataset.theme=theme;
  const color=getComputedStyle(root).getPropertyValue("--canvas-color").trim();
  background=color.match(/[a-f0-9]{2}/gi).map(value=>parseInt(value,16)/255);
  controls();
  if(changed)window.dispatchEvent(new Event("cad-theme-change"));
 }
 function setPreference(value,save=false){
  if(!choices.includes(value))throw Error("Invalid viewer theme");
  preference=value;
  if(save){
   try{localStorage.setItem(key,value);warning="";}
   catch(error){warning="Theme preference could not be saved; this choice is active for this page. "+error.message;}
  }
  apply();
 }
 if(!framed){
  try{
   const saved=localStorage.getItem(key);
   if(saved!==null){
    if(choices.includes(saved))preference=saved;
    else warning="Saved theme preference is invalid; using the system setting.";
   }
  }catch(error){warning="Theme preference storage is unavailable; choose a theme for this page. "+error.message;}
 }
 apply();
 system.addEventListener("change",()=>{if(preference==="system")apply();});
 document.addEventListener("DOMContentLoaded",()=>{
  controls();
  document.getElementById("theme").addEventListener("change",event=>setPreference(event.target.value,!framed));
 });
 return {setPreference,get current(){return root.dataset.theme;},
  get preference(){return preference;},get background(){return background;}};
})();
'''


THEME_CONTROL = r'''<div class="theme-control"><label for="theme">Theme</label><select id="theme">
<option value="system">System</option><option value="light">Light</option>
<option value="dark">Dark</option></select></div>'''


HTML = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>STL component viewer</title>
<style>
__THEME_CSS__
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--canvas-color);color:var(--text);font:14px/1.5 system-ui}
header{padding:18px 24px 12px;display:flex;flex-wrap:wrap;gap:0 20px;align-items:flex-start}
.heading{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;
gap:8px 20px;flex-basis:100%;min-width:0}
h1{font-size:21px;line-height:1.3;margin:0;min-width:0;flex:1}
p{margin:6px 0;color:var(--muted)}.caveat{flex-basis:100%;font-size:12px}
button,input,select{font:inherit}
button{background:var(--control);color:var(--control-text);border:1px solid var(--border);border-radius:7px;
padding:7px 10px;min-height:36px;cursor:pointer}button:hover{background:var(--hover)}
button:disabled{opacity:.55;cursor:not-allowed}
button[aria-pressed=true],button[aria-expanded=true]{background:var(--selected);border-color:var(--accent);color:var(--selected-text)}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
input[type=checkbox]{width:24px;height:24px;accent-color:var(--accent)}
input[type=number],select{background:var(--control);color:var(--control-text);border:1px solid var(--border);border-radius:5px}
summary{cursor:pointer;min-height:36px;padding:7px 0;width:fit-content;color:var(--control-text)}
details{min-width:0}header details[open]{flex-basis:100%}
#assumptions,header h1,#model-details p{overflow-wrap:anywhere}
.embedded header{padding:6px 16px}
.embedded .caveat,.embedded .theme-control,.embedded #theme-status{display:none}
.embedded .heading{display:contents}
#navigation-controls{margin:0}#navigation-controls .actions{max-width:650px}
.skip{position:absolute;top:-100px;left:12px;background:var(--surface);color:var(--text);padding:10px;z-index:2}
.skip:focus{top:8px}.sr-only,.embedded header h1{position:absolute;width:1px;height:1px;padding:0;margin:-1px;
overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
details .collapse-label{display:none}details[open] .expand-label{display:none}
details[open] .collapse-label{display:inline}
.toolbar{grid-area:controls;display:flex;flex-wrap:wrap;align-items:flex-start;gap:7px;
padding:12px 14px;background:var(--surface);border:1px solid var(--divider);border-radius:12px;
box-shadow:0 4px 20px var(--shadow)}
.toolbar details[open]{flex-basis:100%;order:1}
#toggle-components{margin-left:auto}
main{display:grid;grid-template-columns:minmax(0,1fr);
grid-template-areas:"model" "controls";gap:12px;padding:0 24px 20px}
main.components-open{grid-template-columns:minmax(0,1fr) 280px;
grid-template-areas:"model components" "controls components"}
.viewport{grid-area:model;height:clamp(320px,calc(100dvh - 250px),900px);min-width:0;
background:var(--canvas-color);border:1px solid var(--divider);border-radius:12px;overflow:hidden}
canvas{width:100%;height:100%;display:block;touch-action:none}
.viewport:focus-within{outline:3px solid var(--accent);outline-offset:3px}
.embedded .viewport{height:clamp(320px,calc(100dvh - 145px),900px)}
/* The spanning sidebar must not size the model and controls rows. */
aside{grid-area:components;display:flex;flex-direction:column;min-height:0;contain:size;
min-width:0;overflow:auto;background:var(--surface);
border:1px solid var(--divider);border-radius:12px;padding:14px}
aside h2{font-size:14px;margin:0 0 8px;color:var(--control-text)}
#search{background:var(--control);color:var(--text);border:1px solid var(--border);border-radius:6px;
padding:8px;width:100%}.actions{display:flex;flex-wrap:wrap;gap:6px;margin:9px 0}
#search::placeholder{color:var(--muted);opacity:1}
.actions button{padding:6px;font-size:13px}#components{overflow:auto;flex:1;min-height:100px}
.part{display:flex;align-items:center;gap:7px;border-radius:4px;padding:3px}
.part[hidden]{display:none}.part.selected{background:var(--selected)}.part input{flex:none}.part button{border:0;background:none;
padding:6px 2px;text-align:left;overflow-wrap:anywhere;min-width:0;flex:1}
.swatch{width:10px;height:10px;border:1px solid var(--border);flex:none}
#selected,#status,#filterStatus{font-size:12px;overflow-wrap:anywhere}#selected{margin:10px 0 0}
#error{background:var(--error-background);color:var(--error-text);border:1px solid var(--error-border);
padding:14px 20px;margin:0 16px 12px;border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
@media(max-width:850px){header{padding:16px 12px 8px}
main,main.components-open{grid-template-columns:minmax(0,1fr);grid-template-areas:"model" "controls" "components";
padding:0 10px 12px}
.viewport,.embedded .viewport{height:clamp(300px,55dvh,600px)}
aside,.embedded aside{height:320px;max-height:none}.toolbar{padding:10px}}
@media(forced-colors:active){button,#search,.viewport,aside{border-color:CanvasText}
:focus-visible{outline-color:Highlight}.part.selected{outline:2px solid Highlight}}
</style><script>__THEME_SCRIPT__</script></head><body>
<a class="skip" href="#model-main">Skip to model</a>
<header><div class="heading"><h1 id="model-title">Model viewer</h1>__THEME_CONTROL__</div>
<p id="theme-status" role="status"></p>
<p class="caveat">Concept preview only; physical fit and fabrication safety are not verified.</p>
<details id="model-details"><summary>Model details</summary>
<p id="summary">Loading meshes...</p>
<p id="conventions"></p></details>
<details id="assumptions-section" hidden><summary>Assumptions / limitations
<span class="expand-label"> - Read more</span><span class="collapse-label"> - Collapse</span></summary>
<p id="assumptions"></p></details></header>
<div id="error" role="alert" hidden></div>
<main id="model-main" tabindex="-1"><div class="viewport"><canvas id="view" tabindex="0" role="img"
aria-label="Interactive 3D model" aria-describedby="canvas-help">3D model preview.
Component names, dimensions and materials are available in the Components panel.</canvas></div>
<p id="canvas-help" class="sr-only">Drag to orbit. Move two fingers together or Shift/right-drag to pan.
Pinch or scroll to zoom. Lift and touch again to switch between two-finger pan and pinch.
Arrow keys orbit. Shift and arrows pan. Plus and minus zoom.
Home fits visible components. Equivalent buttons are under Move / zoom.</p>
<div class="toolbar" role="group" aria-label="Model view controls">
<button id="iso">Assembly / isometric</button><button id="top">Top</button>
<button id="front">Front</button><button id="side">Side</button>
<button id="under">Underside</button><button id="fit">Fit visible</button>
<details id="navigation-controls"><summary>Move / zoom</summary>
<p id="view-help">Drag to orbit, move two fingers together or Shift/right-drag to pan,
pinch or scroll to zoom, or use these buttons. Lift and touch again to switch between two-finger pan and pinch.
On the model, arrow keys orbit, Shift + arrows pan, + / - zoom, and Home fits.</p>
<div class="actions" role="group" aria-label="Move and zoom model">
<button data-camera="left">Orbit left</button><button data-camera="right">Orbit right</button>
<button data-camera="up">Orbit up</button><button data-camera="down">Orbit down</button>
<button data-camera="pan-left">Pan left</button><button data-camera="pan-right">Pan right</button>
<button data-camera="pan-up">Pan up</button><button data-camera="pan-down">Pan down</button>
<button data-camera="in">Zoom in</button><button data-camera="out">Zoom out</button>
</div></details>
<button id="toggle-components" aria-expanded="false" aria-controls="component-panel">Components</button>
</div>
<aside id="component-panel" aria-labelledby="components-title" hidden>
<h2 id="components-title">Components</h2><input id="search" type="search" placeholder="Filter filenames"
aria-label="Filter component filenames">
<div class="actions"><button id="showAll">Show all</button><button id="hideAll">Hide all</button>
<button id="isolate">Isolate selected</button><button id="focus">Fit selected</button></div>
<p id="filterStatus" role="status"></p><div id="components"></div>
<p id="selected" role="status">Select a filename to highlight a component.</p>
<p id="status" role="status"></p></aside></main>
<script id="model" type="application/json">__MODEL__</script>
<script>
"use strict";
const el=id=>document.getElementById(id);
function showError(message){el("error").hidden=false;el("error").textContent=message;}
window.addEventListener("error",event=>showError(event.message));
const model=JSON.parse(el("model").textContent);
document.body.classList.toggle("embedded",!!model.reviewFrame);
el("model-title").textContent=model.title||"Model viewer";
function setComponentPanel(open){
el("component-panel").hidden=!open;
el("model-main").classList.toggle("components-open",open);
el("toggle-components").setAttribute("aria-expanded",String(open));}
el("toggle-components").onclick=()=>setComponentPanel(el("component-panel").hidden);
el("component-panel").addEventListener("keydown",event=>{
if(event.key!=="Escape")return;
event.preventDefault();setComponentPanel(false);el("toggle-components").focus();});
const parts=model.parts.map(part=>({...part,visible:true}));
const canvas=el("view"),gl=canvas.getContext("webgl",{antialias:true});
if(!gl){showError("WebGL is unavailable. Open this HTML in Edge or Chrome with hardware graphics enabled.");
throw Error("WebGL unavailable");}
canvas.addEventListener("webglcontextlost",event=>{
event.preventDefault();showError("The graphics context was lost. Reload this page to restore the viewer.");});
function shader(type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);
if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;}
const program=gl.createProgram();
gl.attachShader(program,shader(gl.VERTEX_SHADER,`
attribute vec3 position;attribute vec3 normal;
uniform vec3 center;uniform vec4 rotation;uniform vec2 scale;uniform vec2 pan;
uniform float depthRange;varying float light;
void main(){vec3 q=position-center;float along=q.x*rotation.y+q.y*rotation.x;
float u=q.x*rotation.x-q.y*rotation.y;
float up=q.z*rotation.z-along*rotation.w;
float depth=along*rotation.z+q.z*rotation.w;
gl_Position=vec4(u*scale.x+pan.x,up*scale.y+pan.y,-depth/depthRange,1.);
float na=normal.x*rotation.y+normal.y*rotation.x;
vec3 n=vec3(normal.x*rotation.x-normal.y*rotation.y,
normal.z*rotation.z-na*rotation.w,na*rotation.z+normal.z*rotation.w);
light=.48+.52*abs(dot(n,normalize(vec3(.3,.5,.81))));}`));
gl.attachShader(program,shader(gl.FRAGMENT_SHADER,`
precision mediump float;uniform vec3 color;varying float light;
void main(){gl_FragColor=vec4(color*light,1.);}`));
gl.linkProgram(program);
if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
gl.useProgram(program);gl.enable(gl.DEPTH_TEST);
const uniforms=Object.fromEntries(["center","rotation","scale","pan","depthRange","color"]
.map(name=>[name,gl.getUniformLocation(program,name)]));
for(const part of parts){
const decoded=atob(part.vertices),bytes=new Uint8Array(decoded.length);
for(let i=0;i<decoded.length;i++)bytes[i]=decoded.charCodeAt(i);
part.buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,part.buffer);
gl.bufferData(gl.ARRAY_BUFFER,bytes,gl.STATIC_DRAW);
part.count=bytes.byteLength/24;delete part.vertices;
if(gl.getError()!==gl.NO_ERROR)throw Error("Could not upload mesh: "+part.name);}
const attributes=[["position",0],["normal",12]].map(([name,offset])=>({
location:gl.getAttribLocation(program,name),offset}));
for(const attribute of attributes)gl.enableVertexAttribArray(attribute.location);
let yaw=Math.PI-.5,pitch=.85,center=[0,0,0],span=1,zoom=1,pan=[0,0],selected=-1;
const pointers=new Map();
function boundsFor(indices){const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
for(const index of indices)for(let axis=0;axis<3;axis++){
low[axis]=Math.min(low[axis],parts[index].bounds[0][axis]);
high[axis]=Math.max(high[axis],parts[index].bounds[1][axis]);}return[low,high];}
function fit(indices){
if(!indices.length){draw();return;}
const [low,high]=boundsFor(indices);center=low.map((v,i)=>(v+high[i])/2);
span=Math.max(1e-7,Math.hypot(...high.map((v,i)=>v-low[i]))*1.12);
zoom=1;pan=[0,0];draw();}
function visibleIndices(){return parts.flatMap((p,i)=>p.visible?[i]:[]);}
function draw(){
const width=canvas.clientWidth,height=canvas.clientHeight;if(!width||!height)return;
const ratio=Math.min(devicePixelRatio||1,2);
const targetWidth=Math.round(width*ratio),targetHeight=Math.round(height*ratio);
if(canvas.width!==targetWidth||canvas.height!==targetHeight){
canvas.width=targetWidth;canvas.height=targetHeight;}
gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(...viewerTheme.background,1);
gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
const scale=Math.min(width,height)/span*zoom;
gl.uniform3fv(uniforms.center,center);
gl.uniform4f(uniforms.rotation,Math.cos(yaw),Math.sin(yaw),Math.cos(pitch),Math.sin(pitch));
gl.uniform2f(uniforms.scale,2*scale/width,2*scale/height);
gl.uniform2f(uniforms.pan,2*pan[0]/width,-2*pan[1]/height);
gl.uniform1f(uniforms.depthRange,4+Math.hypot(...center)+span);
for(let index=0;index<parts.length;index++){
const part=parts[index];if(!part.visible)continue;
gl.bindBuffer(gl.ARRAY_BUFFER,part.buffer);
for(const attribute of attributes)gl.vertexAttribPointer(attribute.location,3,gl.FLOAT,false,24,attribute.offset);
let color=part.color.match(/[a-f0-9]{2}/gi).map(v=>parseInt(v,16)/255);
if(index===selected)color=color.map(v=>.6*v+.4);
gl.uniform3fv(uniforms.color,color);gl.drawArrays(gl.TRIANGLES,0,part.count);}
const count=visibleIndices().length;
const status=count+" / "+parts.length+" components visible"+
(count?"":". Use Show all to restore the assembly.")+".";
if(el("status").textContent!==status)el("status").textContent=status;}
function selection(index){
selected=index;for(let i=0;i<parts.length;i++){
parts[i].row.classList.toggle("selected",i===index);
parts[i].button.setAttribute("aria-pressed",String(i===index));}
if(index<0){el("selected").textContent="Select a filename to highlight a component.";return;}
const part=parts[index],size=part.bounds[1].map((v,i)=>(v-part.bounds[0][i])*model.extent.reduce((a,b)=>Math.max(a,b)));
el("selected").textContent=part.name+" | Size ("+(model.units||"unspecified units")+"): "+
size.map(v=>v.toPrecision(6)).join(" x ")+(part.material?" | Material: "+part.material:"")+
(part.notes?" | "+part.notes:"");}
function select(index){selection(index);draw();}
for(let index=0;index<parts.length;index++){
const part=parts[index],row=document.createElement("div");row.className="part";
const checkbox=document.createElement("input");checkbox.type="checkbox";checkbox.checked=true;
checkbox.setAttribute("aria-label","Show "+part.name);
checkbox.onchange=()=>{part.visible=checkbox.checked;draw();};
const swatch=document.createElement("span");swatch.className="swatch";swatch.style.background=part.color;
swatch.setAttribute("aria-hidden","true");
const button=document.createElement("button");button.textContent=part.name;button.title=part.name;
button.setAttribute("aria-pressed","false");
button.onclick=()=>select(index);row.append(checkbox,swatch,button);el("components").append(row);
part.row=row;part.checkbox=checkbox;part.button=button;}
function setVisibility(test){for(let i=0;i<parts.length;i++){
parts[i].visible=test(i);parts[i].checkbox.checked=parts[i].visible;}draw();}
el("showAll").onclick=()=>{setVisibility(()=>true);fit(visibleIndices());};
el("hideAll").onclick=()=>setVisibility(()=>false);
el("isolate").onclick=()=>{if(selected<0){el("selected").textContent="Select a filename first.";return;}
setVisibility(i=>i===selected);fit([selected]);};
el("focus").onclick=()=>{if(selected<0){el("selected").textContent="Select a filename first.";return;}
parts[selected].visible=true;parts[selected].checkbox.checked=true;fit([selected]);};
el("fit").onclick=()=>fit(visibleIndices());
for(const [id,a,b] of [["iso",Math.PI-.5,.85],["top",Math.PI,Math.PI/2],
["front",Math.PI,0],["side",Math.PI/2,0],["under",Math.PI,-Math.PI/2]]){
el(id).onclick=()=>{if(id==="iso")setVisibility(()=>true);yaw=a;pitch=b;fit(visibleIndices());};}
el("search").oninput=()=>{
const query=el("search").value.toLocaleLowerCase();let count=0;
for(const part of parts){const match=part.name.toLocaleLowerCase().includes(query);
part.row.hidden=!match;if(match)count++;}
el("filterStatus").textContent=count+" filenames listed. Filtering does not hide geometry.";};
canvas.oncontextmenu=event=>event.preventDefault();
let twoPointer=null,gestureFrame=null;
function pairState(){
const pair=[...pointers.entries()].slice(0,2);if(pair.length<2)return null;
const [[a,p],[b,q]]=pair;
return {ids:[a,b],contacts:[p,q],x:(p.x+q.x)/2,y:(p.y+q.y)/2,distance:Math.hypot(q.x-p.x,q.y-p.y)};}
function resetTwoPointer(){
const pair=pairState();
if(!pair){twoPointer=null;return;}
if(!twoPointer||pair.ids.some((id,i)=>id!==twoPointer.ids[i]))
twoPointer={...pair,pan:[...pan],zoom,mode:null};}
function applyTwoPointer(force=false){
if(gestureFrame!==null){cancelAnimationFrame(gestureFrame);gestureFrame=null;}
resetTwoPointer();if(!twoPointer)return;
const current=pairState(),start=twoPointer;
if(start.distance===0||current.distance===0){
twoPointer={...current,pan:[...pan],zoom,mode:null};return;}
const dx=current.x-start.x,dy=current.y-start.y;
// Classify a batched contact pair, then lock intent so pan wobble cannot zoom.
if(!start.mode){
if(Math.abs(current.distance-start.distance)<6&&Math.hypot(dx,dy)<6)return;
// Browsers can deliver the two moving contacts in different animation frames.
const bothMoved=current.contacts.every((p,i)=>Math.hypot(
p.x-start.contacts[i].x,p.y-start.contacts[i].y)>=6);
if(!bothMoved&&!force){
start.waitingSince??=performance.now();
if(performance.now()-start.waitingSince<60){
gestureFrame=requestAnimationFrame(()=>applyTwoPointer());return;}
}
if(Math.abs(current.distance-start.distance)>=6)start.mode="zoom";
else if(Math.hypot(dx,dy)>=6)start.mode="pan";
}
if(start.mode==="pan")pan=[start.pan[0]+dx,start.pan[1]+dy];
else if(start.mode==="zoom")zoom=Math.max(.02,Math.min(500,start.zoom*current.distance/start.distance));
draw();}
function startPointer(event,orbit=true){
if(event.button!==0&&event.button!==2)return;event.preventDefault();
canvas.focus({preventScroll:true});
pointers.set(event.pointerId,{x:event.clientX,y:event.clientY,pan:event.shiftKey||event.button===2,orbit});
resetTwoPointer();
canvas.setPointerCapture(event.pointerId);}
canvas.onpointerdown=event=>startPointer(event);
canvas.onpointermove=event=>{
const drag=pointers.get(event.pointerId);if(!drag)return;event.preventDefault();
const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
pointers.set(event.pointerId,{...drag,x:event.clientX,y:event.clientY});
if(pointers.size>=2){
if([...pointers.keys()].slice(0,2).includes(event.pointerId)&&gestureFrame===null)
gestureFrame=requestAnimationFrame(()=>applyTwoPointer());
return;
}else if(drag.pan){pan[0]+=dx;pan[1]+=dy;}else if(drag.orbit){yaw+=dx*.008;
pitch=Math.max(-Math.PI/2,Math.min(Math.PI/2,pitch+dy*.008));}
draw();};
for(const event of ["pointerup","pointercancel","lostpointercapture"])
canvas.addEventListener(event,e=>{
if(!pointers.has(e.pointerId))return;applyTwoPointer(true);
pointers.delete(e.pointerId);resetTwoPointer();draw();});
window.addEventListener("blur",()=>{
if(gestureFrame!==null)cancelAnimationFrame(gestureFrame);
gestureFrame=null;twoPointer=null;pointers.clear();draw();});
canvas.addEventListener("wheel",event=>{event.preventDefault();
zoom=Math.max(.02,Math.min(500,zoom*Math.exp(-event.deltaY*.001)));draw();},{passive:false});
function moveCamera(action){
const orbit={left:[-.15,0],right:[.15,0],up:[0,.15],down:[0,-.15]}[action];
const shift={"pan-left":[-20,0],"pan-right":[20,0],"pan-up":[0,-20],"pan-down":[0,20]}[action];
if(orbit){yaw+=orbit[0];pitch=Math.max(-Math.PI/2,Math.min(Math.PI/2,pitch+orbit[1]));}
if(shift){pan[0]+=shift[0];pan[1]+=shift[1];}
if(action==="in"||action==="out")zoom=Math.max(.02,Math.min(500,zoom*(action==="in"?1.2:1/1.2)));
draw();}
document.querySelectorAll("[data-camera]").forEach(button=>button.onclick=()=>moveCamera(button.dataset.camera));
canvas.onkeydown=event=>{
const direction={ArrowLeft:"left",ArrowRight:"right",ArrowUp:"up",ArrowDown:"down"}[event.key];
if(direction){event.preventDefault();moveCamera((event.shiftKey?"pan-":"")+direction);}
else if(["+","=","-","_"].includes(event.key)){event.preventDefault();moveCamera(["+","="].includes(event.key)?"in":"out");}
else if(event.key==="Home"){event.preventDefault();fit(visibleIndices());}
};
el("summary").textContent=(model.title||"STL component viewer")+" / "+parts.length+" components / "+
parts.reduce((sum,p)=>sum+p.triangles,0).toLocaleString()+" triangles. "+
(model.explicitMetadata?"Colors and materials supplied by the assembly.":"Display colors are assigned; STL does not store colors.");
document.title=model.title||"STL component viewer";
el("conventions").textContent=model.coordinateSystem||"Original coordinates preserved; no unit conversion applied.";
el("assumptions").textContent=(model.assumptions||[]).join(" | ");
el("assumptions-section").hidden=!(model.assumptions||[]).length;
el("search").dispatchEvent(new Event("input"));
window.addEventListener("cad-theme-change",()=>draw());
new ResizeObserver(draw).observe(canvas);fit(visibleIndices());
</script></body></html>'''.replace("__THEME_CSS__", THEME_CSS).replace(
    "__THEME_SCRIPT__", THEME_SCRIPT).replace("__THEME_CONTROL__", THEME_CONTROL)


def write_mesh_viewer(components, output, *, title="STL component viewer", units="unspecified",
                      metadata=None, coordinate_system="", assumptions=()):
    if units not in ("mm", "in", "unspecified"):
        raise ValueError("Viewer units must be mm, in, or unspecified")
    data = viewer_data(components)
    if metadata is not None:
        for record in data["parts"]:
            info = metadata[record["name"]]
            record.update(color=info["color"], material=info["material"], notes=info["notes"])
            record.update({key: info[key] for key in ("physical_instance_id", "part_id", "region_id") if key in info})
    data.update(title=title, units=units, explicitMetadata=metadata is not None,
                coordinateSystem=coordinate_system, assumptions=list(assumptions))
    target = Path(output).expanduser().resolve()
    if target.suffix.lower() not in (".html", ".htm"):
        raise ValueError("Viewer output must have an .html or .htm extension")
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False)
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(HTML.replace("__MODEL__", payload), encoding="utf-8")
    return target


def write_viewer(folder, output=None, *, units="unspecified"):
    folder = Path(folder).expanduser().resolve()
    components = load_components(folder)
    target = (folder.parent / f"{folder.name}_viewer.html" if output is None
              else Path(output).expanduser().resolve())
    target = write_mesh_viewer(components, target, units=units)
    return target, len(components)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="Folder containing STL files (not recursive)")
    parser.add_argument("--output", type=Path, help="Output HTML path; default: beside the STL folder")
    parser.add_argument("--no-open", action="store_true", help="Write the viewer without opening a browser")
    parser.add_argument("--units", choices=("mm", "in", "unspecified"), default="unspecified",
                        help="Label the STL coordinates; no scaling is performed")
    args = parser.parse_args()
    try:
        path, count = write_viewer(args.folder, args.output, units=args.units)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Created viewer for {count} STL files: {path}")
    if not args.no_open and not webbrowser.open(path.as_uri()):
        print(f"Browser did not open. Open this file manually: {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
