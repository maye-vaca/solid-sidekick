"""Offline current/prior review, using the existing lightweight renderer."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

import numpy as np
import trimesh

from .revision import canonical, sha256, validate_snapshot, verify_export
from .scene import packed_geometry, script_json
from .viewer import HTML, THEME_CONTROL, THEME_CSS, THEME_SCRIPT


BRIDGE = r'''
<style>
#mesh-inspection{max-width:680px}
#mesh-inspection p{font-size:12px;line-height:1.5}
#mesh-inspection-points{white-space:pre-line;overflow-wrap:anywhere}
.mesh-inspection-overlay{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.mesh-section-controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.mesh-section-controls input[type=number]{width:14ch;max-width:100%}
.mesh-section-controls select,.mesh-section-controls input[type=number]{min-height:36px;font:inherit}
#mesh-section-profile{display:block;width:100%;height:180px;border:1px solid var(--border);
border-radius:8px;background:var(--canvas-color)}
#mesh-section-error{color:var(--error-text)}
</style>
<script>
let quiet=false,initialized=false,lastAnnounced=null;
const inspection={enabled:false,points:[],cursor:null,gesture:null,meshes:new Map()};
let meshHighlight=null;
const inspectionTools=document.createElement("details");
inspectionTools.id="mesh-inspection";
inspectionTools.innerHTML=`<summary>Inspect mesh (approximate)</summary>
<p id="mesh-inspection-help">Enable picking, then click/tap a visible mesh surface.
Arrow keys move the crosshair; Enter picks; Escape exits picking.
Turn picking off to orbit by dragging. Shift/right-drag or moving two fingers together pans;
pinch zooms without picking. Lift and touch again to switch between two-finger pan and pinch.</p>
<div class="actions"><button id="mesh-inspection-toggle" aria-pressed="false">Enable mesh picking</button>
<button id="mesh-inspection-pick" disabled>Pick at crosshair</button>
<button id="mesh-inspection-clear">Clear measurements</button></div>
<p>Approximate mesh-derived world coordinates in mm, not sourced or nominal dimensions.
Distance is straight point-to-point, not minimum clearance or fit verification.
Markers are overlays and may appear through surfaces. Measurements reset on Apply or reload.</p>
<p id="mesh-inspection-points">No mesh points picked.</p>
<p id="mesh-inspection-result" role="status">Pick A, then B for a straight-line distance.</p>
<details id="mesh-section"><summary>Mesh section</summary>
<div class="mesh-section-controls">
<label><input id="mesh-section-enabled" type="checkbox"> Show section lines</label>
<label>Plane normal <select id="mesh-section-axis">
<option value="0">X (YZ section)</option><option value="1">Y (XZ section)</option>
<option value="2" selected>Z (XY section)</option></select></label>
<label>World offset (mm) <input id="mesh-section-offset" type="number" step="any" required></label>
<button id="mesh-section-update">Update section</button></div>
<p>Approximate plane intersections with visible triangles, not a cut solid or sourced dimensions.
Coplanar faces are omitted; closed loops, area and watertightness are not established.
Section lines are overlays and may appear through surfaces.</p>
<p id="mesh-section-error" role="status"></p>
<div id="mesh-section-output" hidden>
<p id="mesh-section-stats" role="status"></p>
<svg id="mesh-section-profile" role="img" aria-labelledby="mesh-section-title mesh-section-description"
viewBox="0 0 1 1"><title id="mesh-section-title">Mesh section profile</title>
<desc id="mesh-section-description"></desc>
<path id="mesh-section-path" fill="none" stroke="var(--accent)" stroke-width="2"
vector-effect="non-scaling-stroke"/></svg></div></details>`;
el("navigation-controls").after(inspectionTools);
function sectionMidpoint(axis){
 const bounds=boundsFor(parts.map((p,i)=>i));
 return (bounds[0][axis]+bounds[1][axis])/2*model.reviewFrame.scale_mm+model.reviewFrame.origin_mm[axis];
}
const meshSection={enabled:false,axis:2,offset_mm:sectionMidpoint(2),segments:[],stamp:null};
el("mesh-section-offset").value=meshSection.offset_mm;
canvas.setAttribute("aria-describedby",canvas.getAttribute("aria-describedby")+" mesh-inspection-help");
const inspectionOverlay=document.createElementNS("http://www.w3.org/2000/svg","svg");
inspectionOverlay.setAttribute("class","mesh-inspection-overlay");
inspectionOverlay.setAttribute("aria-hidden","true");
inspectionOverlay.innerHTML=`<path id="mesh-section-overlay" stroke="var(--accent)" stroke-width="2" fill="none"/>
<path id="mesh-inspection-cross" stroke="var(--accent)" stroke-width="2" fill="none"/>
<line id="mesh-inspection-line" stroke="var(--measurement)" stroke-width="2"/>
<g id="mesh-inspection-a"><circle r="5" fill="var(--marker)" stroke="#101923" stroke-width="2"/>
<text x="9" y="-9" fill="white" stroke="#101923" stroke-width="3" paint-order="stroke">A</text></g>
<g id="mesh-inspection-b"><circle r="5" fill="var(--marker)" stroke="#101923" stroke-width="2"/>
<text x="9" y="-9" fill="white" stroke="#101923" stroke-width="3" paint-order="stroke">B</text></g>`;
canvas.parentElement.style.position="relative";
canvas.after(inspectionOverlay);
function inspectionProject(point){
 const q=point.map((v,i)=>v-center[i]),along=q[0]*Math.sin(yaw)+q[1]*Math.cos(yaw);
 const scale=Math.min(canvas.clientWidth,canvas.clientHeight)/span*zoom;
 return [canvas.clientWidth/2+(q[0]*Math.cos(yaw)-q[1]*Math.sin(yaw))*scale+pan[0],
 canvas.clientHeight/2-(q[2]*Math.cos(pitch)-along*Math.sin(pitch))*scale+pan[1],
 along*Math.cos(pitch)+q[2]*Math.sin(pitch)];
}
function inspectionCursor(x,y){
 inspection.cursor=[Math.max(0,Math.min(canvas.clientWidth,x)),
 Math.max(0,Math.min(canvas.clientHeight,y))];
}
function inspectionMesh(index){
 if(!inspection.meshes.has(index)){
 const raw=atob(model.parts[index].vertices);
 inspection.meshes.set(index,new Float32Array(Uint8Array.from(raw,c=>c.charCodeAt(0)).buffer));
 }
 return inspection.meshes.get(index);
}
function sectionGeometry(){
 const {axis,offset_mm}=meshSection,f=model.reviewFrame,epsilon=2**-23;
 const stamp=JSON.stringify([axis,offset_mm,parts.map(p=>p.visible)]);
 if(stamp===meshSection.stamp)return;
 const offset=(offset_mm-f.origin_mm[axis])/f.scale_mm,segments=[],seen=new Set();
 let coplanar=0;
 for(let index=0;index<parts.length;index++){
 if(!parts[index].visible)continue;
 const vertices=inspectionMesh(index);
 for(let i=0;i<vertices.length;i+=18){
 const triangle=[0,6,12].map(start=>Array.from(vertices.subarray(i+start,i+start+3)));
 const distances=triangle.map(p=>p[axis]-offset);
 if(distances.every(d=>Math.abs(d)<=epsilon)){coplanar++;continue;}
 const points=[];
 function add(point){
 point[axis]=offset;
 if(!points.some(p=>Math.hypot(...point.map((v,a)=>v-p[a]))<=epsilon))points.push(point);
 }
 for(let a=0;a<3;a++){
 const b=(a+1)%3,da=distances[a],db=distances[b];
 if(Math.abs(da)<=epsilon)add([...triangle[a]]);
 if(da>epsilon&&db<-epsilon||da<-epsilon&&db>epsilon){
 const t=da/(da-db);
 add(triangle[a].map((v,k)=>v+t*(triangle[b][k]-v)));
 }
 }
 if(points.length!==2)continue;
 const key=index+":"+points.map(p=>p.map(v=>Math.round(v/epsilon)).join(",")).sort().join(";");
 if(!seen.has(key)){seen.add(key);segments.push(points);}
 }
 }
 meshSection.segments=segments;meshSection.stamp=stamp;
 const axes=[[1,2],[0,2],[0,1]][axis],names=["X","Y","Z"];
 const plane=names[axis]+" = "+offset_mm+" mm",tolerance=(epsilon*f.scale_mm).toPrecision(3);
 const prefix="Approximate "+plane+" / "+segments.length+" line segments"+
 " / plane tolerance about "+tolerance+" mm / "+coplanar+" coplanar triangles omitted.";
 el("mesh-section-title").textContent="Mesh section "+plane;
 const path=el("mesh-section-path"),profile=el("mesh-section-profile");
 if(!segments.length){
 path.setAttribute("d","");profile.setAttribute("viewBox","0 0 1 1");
 el("mesh-section-stats").textContent=prefix+" No line intersection with visible meshes.";
 }else{
 const low=[Infinity,Infinity],high=[-Infinity,-Infinity];
 for(const pair of segments)for(const point of pair)for(let i=0;i<2;i++){
 low[i]=Math.min(low[i],point[axes[i]]);high[i]=Math.max(high[i],point[axes[i]]);}
 const padding=Math.max(...high.map((v,i)=>v-low[i]),epsilon)*.06;
 profile.setAttribute("viewBox",`${low[0]-padding} ${-high[1]-padding} ${
 high[0]-low[0]+2*padding} ${high[1]-low[1]+2*padding}`);
 path.setAttribute("d",segments.map(pair=>pair.map((p,i)=>(i?"L ":"M ")+p[axes[0]]+" "+(-p[axes[1]])).join(" ")).join(" "));
 el("mesh-section-stats").textContent=prefix+" "+axes.map((a,i)=>names[a]+" range "+
 Number((low[i]*f.scale_mm+f.origin_mm[a]).toPrecision(15))+" to "+
 Number((high[i]*f.scale_mm+f.origin_mm[a]).toPrecision(15))+" mm; span "+
 ((high[i]-low[i])*f.scale_mm).toPrecision(7)+" mm").join(" / ")+".";
 }
 el("mesh-section-description").textContent=el("mesh-section-stats").textContent;
}
function drawSection(){
 el("mesh-section-output").hidden=!meshSection.enabled;
 const overlay=el("mesh-section-overlay");
 if(!meshSection.enabled){overlay.setAttribute("d","");return;}
 sectionGeometry();
 overlay.setAttribute("d",meshSection.segments.map(pair=>pair.map((point,i)=>{
 const p=inspectionProject(point);return (i?"L ":"M ")+p[0]+" "+p[1];
 }).join(" ")).join(" "));
}
function updateSection(){
 const enabled=el("mesh-section-enabled").checked;
 const offset=el("mesh-section-offset").valueAsNumber;
 if(enabled&&!Number.isFinite(offset)){
 el("mesh-section-error").textContent="Enter a finite world offset in mm. Last section retained.";
 el("mesh-section-enabled").checked=meshSection.enabled;return;
 }
 el("mesh-section-error").textContent="";
 meshSection.enabled=enabled;
 if(enabled){meshSection.axis=Number(el("mesh-section-axis").value);meshSection.offset_mm=offset;}
 draw();
}
el("mesh-section-enabled").onchange=updateSection;
el("mesh-section-offset").onchange=updateSection;
el("mesh-section-axis").onchange=()=>{
 el("mesh-section-offset").value=sectionMidpoint(Number(el("mesh-section-axis").value));updateSection();
};
el("mesh-section-update").onclick=updateSection;
function drawInspection(){
 const width=canvas.clientWidth,height=canvas.clientHeight;
 if(!width||!height)return;
 inspectionOverlay.setAttribute("viewBox",`0 0 ${width} ${height}`);
 inspectionCursor(...(inspection.cursor||[width/2,height/2]));
 const [x,y]=inspection.cursor,cross=el("mesh-inspection-cross");
 cross.setAttribute("visibility",inspection.enabled?"visible":"hidden");
 cross.setAttribute("d",`M ${x-8} ${y} h 16 M ${x} ${y-8} v 16`);
 const projected=inspection.points.map(p=>inspectionProject(p.point));
 const visible=inspection.points.map((p,i)=>parts[p.part].visible&&
 Math.abs(projected[i][2])<=4+Math.hypot(...center));
 for(const [i,id] of ["a","b"].entries()){
 const marker=el("mesh-inspection-"+id),point=projected[i];
 marker.setAttribute("visibility",visible[i]?"visible":"hidden");
 if(point)marker.setAttribute("transform",`translate(${point[0]} ${point[1]})`);
 }
 const line=el("mesh-inspection-line");
 line.setAttribute("visibility",visible.length===2&&visible.every(Boolean)?"visible":"hidden");
 if(projected.length===2)for(const [i,suffix] of ["1","2"].entries()){
 line.setAttribute("x"+suffix,projected[i][0]);line.setAttribute("y"+suffix,projected[i][1]);}
 el("mesh-inspection-points").textContent=inspection.points.map((p,i)=>{
 const part=parts[p.part],name=part.physical_instance_id||part.name;
 return (i?"B":"A")+": "+name+(part.region_id?" / surface "+part.region_id:"")+
 (part.visible?"":" (component hidden)")+" | XYZ mm: "+
 p.world.map(v=>Number(v.toPrecision(15)).toString()).join(", ");
 }).join("\n")||"No mesh points picked.";
 drawSection();
}
function pickInspection(x,y){
 if(!inspection.enabled)return;
 let hit=null;
 for(let index=0;index<parts.length;index++){
 if(!parts[index].visible)continue;
 const vertices=inspectionMesh(index);
 for(let i=0;i<vertices.length;i+=18){
 const points=[0,6,12].map(offset=>Array.from(vertices.subarray(i+offset,i+offset+3)));
 const [a,b,c]=points.map(inspectionProject);
 const denominator=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
 if(Math.abs(denominator)<1e-12)continue;
 const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/denominator;
 const v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/denominator,w=1-u-v;
 if(Math.min(u,v,w)<-1e-7)continue;
 const depth=u*a[2]+v*b[2]+w*c[2];
 if(Math.abs(depth)>4+Math.hypot(...center)||hit&&depth<=hit.depth)continue;
 const point=[0,1,2].map(axis=>u*points[0][axis]+v*points[1][axis]+w*points[2][axis]);
 hit={part:index,point,depth,
 world:point.map((value,axis)=>value*model.reviewFrame.scale_mm+model.reviewFrame.origin_mm[axis])};
 }
 }
 if(!hit){el("mesh-inspection-result").textContent="No visible mesh surface at this point; measurements unchanged.";return;}
 if(inspection.points.length===2)inspection.points=[];
 inspection.points.push(hit);
 const distance=inspection.points.length===2?
 Math.hypot(...hit.point.map((v,i)=>v-inspection.points[0].point[i]))*model.reviewFrame.scale_mm:null;
 el("mesh-inspection-result").textContent=distance===null?"A picked. Pick B for a straight-line distance.":
 "Approximate mesh distance A to B: "+distance.toPrecision(7)+" mm. Next pick starts a new pair.";
 draw();
}
function cancelInspectionGesture(){
 const gesture=inspection.gesture;inspection.gesture=null;
 if(gesture&&canvas.hasPointerCapture(gesture.id))canvas.releasePointerCapture(gesture.id);
}
function setInspectionEnabled(enabled){
 inspection.enabled=enabled;cancelInspectionGesture();
 for(const [id,pointer] of pointers)if(!pointer.orbit){
 pointers.delete(id);if(canvas.hasPointerCapture(id))canvas.releasePointerCapture(id);
 }
 el("mesh-inspection-toggle").setAttribute("aria-pressed",String(enabled));
 el("mesh-inspection-toggle").textContent=enabled?"Disable mesh picking":"Enable mesh picking";
 el("mesh-inspection-pick").disabled=!enabled;
 canvas.style.cursor=enabled?"crosshair":"";
 draw();
}
el("mesh-inspection-toggle").onclick=()=>setInspectionEnabled(!inspection.enabled);
el("mesh-inspection-pick").onclick=()=>pickInspection(...inspection.cursor);
el("mesh-inspection-clear").onclick=()=>{
 inspection.points=[];
 el("mesh-inspection-result").textContent="Measurements cleared. Pick A, then B for a straight-line distance.";
 draw();
};
canvas.addEventListener("pointerdown",event=>{
 if(!inspection.enabled)return;
 if(inspection.gesture){
 const gesture=inspection.gesture;gesture.moved=true;
 if(event.pointerType==="touch"&&gesture.type==="touch"){
 // Promote the captured pick contact into a pinch, never a pick or one-finger orbit.
 inspection.gesture=null;
 pointers.set(gesture.id,{x:gesture.lastX,y:gesture.lastY,pan:false,orbit:false});
 startPointer(event,false);announce();
 }
 event.preventDefault();event.stopImmediatePropagation();return;
 }
 if(pointers.size){
 if(event.pointerType==="touch"&&[...pointers.values()].some(p=>!p.orbit)){
 startPointer(event,false);announce();
 }
 event.preventDefault();event.stopImmediatePropagation();return;
 }
 if(event.button!==0||event.shiftKey)return;
 event.preventDefault();event.stopImmediatePropagation();canvas.focus({preventScroll:true});
 const rect=canvas.getBoundingClientRect();
 inspectionCursor(event.clientX-rect.left,event.clientY-rect.top);
 inspection.gesture={id:event.pointerId,type:event.pointerType,x:event.clientX,y:event.clientY,
 lastX:event.clientX,lastY:event.clientY,moved:false};
 canvas.setPointerCapture(event.pointerId);draw();
},true);
canvas.addEventListener("pointermove",event=>{
 const gesture=inspection.gesture;if(!gesture||gesture.id!==event.pointerId)return;
 event.preventDefault();event.stopImmediatePropagation();
 if(Math.hypot(event.clientX-gesture.x,event.clientY-gesture.y)>4)gesture.moved=true;
 gesture.lastX=event.clientX;gesture.lastY=event.clientY;
 const rect=canvas.getBoundingClientRect();
 inspectionCursor(event.clientX-rect.left,event.clientY-rect.top);draw();
},true);
for(const name of ["pointerup","pointercancel","lostpointercapture"])
 canvas.addEventListener(name,event=>{
 const gesture=inspection.gesture;if(!gesture||gesture.id!==event.pointerId)return;
 event.stopImmediatePropagation();inspection.gesture=null;
 if(name==="pointerup"&&!gesture.moved)pickInspection(...inspection.cursor);
 if(canvas.hasPointerCapture(event.pointerId))canvas.releasePointerCapture(event.pointerId);
 announce();
 },true);
window.addEventListener("blur",()=>{cancelInspectionGesture();draw();});
canvas.addEventListener("keydown",event=>{
 if(!inspection.enabled)return;
 const direction={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,-10],ArrowDown:[0,10]}[event.key];
 if(direction&&!event.shiftKey){
 event.preventDefault();event.stopImmediatePropagation();
 inspectionCursor(inspection.cursor[0]+direction[0],inspection.cursor[1]+direction[1]);draw();
 }else if(event.key==="Enter"||event.key==="Escape"){
 event.preventDefault();event.stopImmediatePropagation();
 if(event.key==="Enter")pickInspection(...inspection.cursor);else setInspectionEnabled(false);
 }
},true);
function reviewState(){const f=model.reviewFrame;return {
 camera:{yaw,pitch,center_mm:center.map((v,i)=>v*f.scale_mm+f.origin_mm[i]),
 span_mm:span*f.scale_mm,zoom,pan:[...pan]},
 visibility:Object.fromEntries(parts.map(p=>[p.name,p.visible])),
 selected:selected<0?null:parts[selected].name,interacting:pointers.size>0||!!inspection.gesture};}
function drawMeshHighlight(){
 if(!meshHighlight||!canvas.clientWidth||!canvas.clientHeight)return;
 gl.depthFunc(gl.LEQUAL);
 try{
 gl.uniform3fv(uniforms.color,meshHighlight.color);
 for(let index=0;index<parts.length;index++){
 const part=parts[index];if(!part.visible)continue;
 gl.bindBuffer(gl.ARRAY_BUFFER,part.buffer);
 for(const attribute of attributes)gl.vertexAttribPointer(attribute.location,3,gl.FLOAT,false,24,attribute.offset);
 for(const [first,count] of meshHighlight.ranges[index])gl.drawArrays(gl.TRIANGLES,first*3,count*3);
 }
 }finally{gl.depthFunc(gl.LESS);}
}
const originalDraw=draw;
function announce(){
 if(!initialized||quiet)return;
 const state=reviewState(),serialized=JSON.stringify(state);
 if(serialized===lastAnnounced)return;
 lastAnnounced=serialized;
 parent.postMessage({kind:"cad-review-state",revision:model.reviewIdentity,state},"*");
}
draw=function(){originalDraw();drawMeshHighlight();drawInspection();announce();};
window.addEventListener("message",e=>{
 if(e.source!==parent||e.data?.revision!==model.reviewIdentity)return;
 if(e.data.kind==="cad-review-theme"){viewerTheme.setPreference(e.data.theme);return;}
 if(e.data.kind==="cad-review-highlight"){meshHighlight=e.data.highlight;draw();return;}
 if(e.data.kind!=="cad-review-apply")return;
 const s=e.data.state,f=model.reviewFrame;quiet=true;
 try{if(s.camera){const c=s.camera;yaw=c.yaw;pitch=c.pitch;
 center=c.center_mm.map((v,i)=>(v-f.origin_mm[i])/f.scale_mm);
 span=c.span_mm/f.scale_mm;zoom=c.zoom;pan=[...c.pan];}
 for(let i=0;i<parts.length;i++){
 parts[i].visible=s.visibility?.[parts[i].name]??true;
 parts[i].checkbox.checked=parts[i].visible;}
 selection(parts.findIndex(p=>p.name===s.selected));draw();initialized=true;
 lastAnnounced=JSON.stringify(reviewState());
 }finally{quiet=false;}
});
for(const name of ["pointerdown","pointerup","pointercancel","lostpointercapture"])
 canvas.addEventListener(name,announce);
new ResizeObserver(draw).observe(canvas);
drawInspection();
parent.postMessage({kind:"cad-review-ready",revision:model.reviewIdentity},"*");
</script>
'''


PAGE = r'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CAD revision review</title>
<style>
__THEME_CSS__
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--canvas-color);color:var(--text);font:14px/1.5 system-ui}
header{padding:18px 24px 12px;display:flex;flex-wrap:wrap;gap:6px 20px;align-items:flex-start}
h1{font-size:21px;line-height:1.3;margin:0;overflow-wrap:anywhere;min-width:0}
p{margin:6px 0;overflow-wrap:anywhere}.muted{color:var(--muted)}
header>.heading,header>p,header>details[open],#comparison-controls{flex-basis:100%}
header>.muted{font-size:12px;margin:0}
.heading,.toolbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.heading{justify-content:space-between}
.toolbar{padding:4px 10px;background:var(--surface);border:1px solid var(--divider);border-radius:10px}
button,input,summary{font:inherit}button,summary,.compare-option{min-height:36px}
button{background:var(--control);color:var(--control-text);border:1px solid var(--border);border-radius:7px;
padding:7px 12px;cursor:pointer}button:hover{background:var(--hover)}
button:disabled{opacity:.55;cursor:not-allowed}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
summary{cursor:pointer;padding:7px 0;width:fit-content;color:var(--control-text)}
details{min-width:0}details[open]{margin-bottom:8px}
.compare-option{display:inline-flex;align-items:center;gap:8px}
input[type=checkbox]{width:24px;height:24px;accent-color:var(--accent)}
input[type=file]{display:block;width:100%;max-width:100%;padding:8px 0}
.update-actions label{min-width:0;max-width:100%}
.update-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.badge{font-size:12px;color:var(--muted);background:var(--surface);border:1px solid var(--border);
border-radius:99px;padding:4px 10px}
#message{color:var(--notice);white-space:pre-wrap}#message:empty,#storage-status:empty{margin:0}
.views{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;padding:12px 16px}
.views.comparing{grid-template-columns:repeat(2,minmax(0,1fr))}
.views section{min-width:0}iframe{display:block;width:100%;height:max(620px,calc(100dvh - 190px));
border:1px solid var(--divider);border-radius:12px;background:var(--canvas-color)}
h2{font-size:12px;font-weight:600;color:var(--muted);margin:0 0 8px}
.skip{position:absolute;top:-100px;left:12px;background:var(--surface);color:var(--text);padding:10px;z-index:2}
.skip:focus{top:8px}
@media(max-width:900px){.views.comparing{grid-template-columns:minmax(0,1fr)}}
@media(max-width:480px){header{padding:16px 12px 10px}.views{padding:10px 8px}}
@media(forced-colors:active){button,iframe,.badge{border-color:CanvasText}:focus-visible{outline-color:Highlight}}
</style><script>__THEME_SCRIPT__</script></head><body><a class="skip" href="#model-views">Skip to model</a>
<header><div class="heading"><h1 id="review-title">CAD revision review</h1>
<span class="badge">Unchecked snapshot / mm</span>__THEME_CONTROL__</div>
<p id="theme-status" role="status"></p>
<p class="muted">Concept preview. Fit and fabrication safety are not verified.</p>
<div class="toolbar"><label class="compare-option">
<input id="show-comparison" type="checkbox" aria-controls="comparison-controls previous-panel" disabled>
Compare revisions</label><span id="comparison-hint" class="muted"></span></div>
<div id="comparison-controls" class="toolbar" role="group" aria-label="Comparison views" hidden>
<button id="front">Compare front</button><button id="top">Compare top</button>
<button id="side">Compare side</button><button id="iso">Compare isometric</button>
</div>
<details id="mesh-difference"><summary>Approximate visual highlighting</summary>
<label class="compare-option"><input id="mesh-difference-enabled" type="checkbox" disabled>
Highlight unmatched mesh triangles (approximate)</label>
<p class="muted">Visual aid only: triangles are matched by physical instance ID and coordinates within
the reported tolerance, regardless of vertex order. Remeshing or component-ID changes can highlight
unchanged shape. Matches do not prove semantic feature integrity or preservation.
Colors/materials and sourced dimensions are not compared. No geometric cut or Boolean difference is computed.</p>
<p class="muted">Current unmatched triangles: amber. Prior unmatched triangles: magenta in
Compare revisions. Turning highlights on does not reveal hidden components or change the camera.</p>
<p id="mesh-difference-status" role="status">No prior revision available.</p></details>
<details id="review-details"><summary>Review details and updates</summary>
<p id="identity"></p><p id="prior-identity"></p><p id="deliverable"></p>
<p class="muted">This is an exported snapshot, not live validation or fabrication approval.
Load a newer review-state.json, then choose Apply. Loading alone does not change the model.</p>
<div class="update-actions"><label>Load newer review
<input id="load" type="file" accept=".json"></label>
<button id="apply" disabled>Apply newer revision</button></div></details>
<p id="storage-status" role="status"></p>
<p id="message" role="status"></p></header>
<main id="model-views" class="views" tabindex="-1"><section aria-labelledby="current-label"><h2 id="current-label">Current model</h2>
<iframe id="current" name="current" sandbox="allow-scripts" title="Current revision"></iframe></section>
<section id="previous-panel" aria-labelledby="previous-label" hidden><h2 id="previous-label">Prior reference</h2>
<iframe id="previous" name="previous" sandbox="allow-scripts" title="Prior revision"></iframe></section></main>
<script id="review-data" type="application/json">__PACKET__</script>
<script id="renderer" type="application/json">__RENDERER__</script>
<script id="bridge" type="application/json">__BRIDGE__</script>
<script>
"use strict";
const el=id=>document.getElementById(id),frames=["current","previous"];
let active=null,pending=null,view=null,interacting=new Set(),blocked=false,lastSeen=null,comparing=false;
const meshDifference={enabled:false,result:null};
const key="cad-review-ui:"+location.href.split("#")[0];
let uiStorage=null;
function notice(s){el("message").textContent=s;}
const safeJSON=x=>JSON.stringify(x).replaceAll("<","\\u003c").replaceAll(">","\\u003e").replaceAll("&","\\u0026");
async function decode(packet){
 if(packet.schema_version!==1||typeof packet.payload!=="string")throw Error("Invalid review packet");
 const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(packet.payload));
 const hash=Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
 if(hash!==packet.sha256)throw Error("Review payload hash mismatch");
 const data=JSON.parse(packet.payload);
 if(data.schema_version!==1||!data.current?.snapshot?.identity||!data.frame?.scale_mm)throw Error("Invalid review state");
 const vector=x=>Array.isArray(x)&&x.length===3&&x.every(Number.isFinite);
 const bounds=x=>Array.isArray(x)&&x.length===2&&x.every(vector);
 if(!vector(data.frame.origin_mm)||!bounds(data.frame.bounds_mm)||!Number.isFinite(data.frame.scale_mm)||data.frame.scale_mm<=0)throw Error("Invalid comparison frame");
 for(const d of [data.current,data.previous].filter(Boolean)){
 if(d.scene.coordinate_system!==data.current.scene.coordinate_system)throw Error("Incompatible coordinate frames");
 const identity=d.snapshot.identity,brief=d.snapshot.brief;
 const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==="object"?
 Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):x;
 if(identity.id!==brief.revision.id||!Array.isArray(brief.revision.ancestors))throw Error("Invalid revision identity");
 const briefBytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(d.brief_json));
 const briefHash=Array.from(new Uint8Array(briefBytes),v=>v.toString(16).padStart(2,"0")).join("");
 if(briefHash!==identity.brief_sha256||JSON.stringify(canonical(JSON.parse(d.brief_json)))!==JSON.stringify(canonical(brief)))throw Error("Brief identity hash mismatch");
 if(!Number.isFinite(d.scene.scale_mm)||d.scene.scale_mm<=0)throw Error("Invalid geometry scale");
 if(!vector(d.scene.origin_mm)||!bounds(d.scene.bounds_mm)||!Array.isArray(d.scene.parts)||!d.scene.parts.length)throw Error("Invalid scene bounds");
 const ids=new Set();
 for(const p of d.scene.parts){
 if(typeof p.vertices!=="string"||!p.name||ids.has(p.name))throw Error("Invalid review mesh");
 ids.add(p.name);const raw=atob(p.vertices);
 if(!Number.isInteger(p.triangles)||p.triangles<=0||raw.length!==p.triangles*72)throw Error("Invalid mesh byte count");
 const values=new Float32Array(Uint8Array.from(raw,c=>c.charCodeAt(0)).buffer);
 if(!values.every(Number.isFinite)||!p.bounds.flat().every(Number.isFinite))throw Error("Nonfinite review geometry");
 }
 }
 if(data.previous&&!data.current.snapshot.brief.revision.ancestors.includes(data.previous.snapshot.identity.id))throw Error("Review reference is not a prior ancestor");
 const scenes=[data.current,data.previous].filter(Boolean).map(d=>d.scene);
 const low=[0,1,2].map(a=>Math.min(...scenes.map(s=>s.bounds_mm[0][a])));
 const high=[0,1,2].map(a=>Math.max(...scenes.map(s=>s.bounds_mm[1][a])));
 if(low.some((x,a)=>x!==data.frame.bounds_mm[0][a]||(x+high[a])/2!==data.frame.origin_mm[a])||
 high.some((x,a)=>x!==data.frame.bounds_mm[1][a])||Math.max(...high.map((x,a)=>x-low[a]))!==data.frame.scale_mm)throw Error("Comparison frame does not match review geometry");
 return data;
}
function disableUIStorage(error,operation){
 uiStorage=null;
 const expected=["SecurityError","QuotaExceededError"].includes(error.name);
 el("storage-status").textContent=(expected?"UI state storage is unavailable":
 "UI state storage "+operation+" failed: "+error.message)+
 ". Controls still work for this open page; UI preferences and last-shown revision protection cannot survive reload.";
}
function restoreUI(){
 let raw;
 try{uiStorage=window.sessionStorage;raw=uiStorage.getItem(key);}
 catch(error){disableUIStorage(error,"read");return null;}
 try{return JSON.parse(raw);}
 catch(error){el("storage-status").textContent="Saved UI state is invalid: "+error.message;return null;}
}
function persist(){
 if(!uiStorage)return;
 try{uiStorage.setItem(key,JSON.stringify({view,identity:active.current.snapshot.identity,
 ancestors:active.current.snapshot.brief.revision.ancestors,comparing}));}
 catch(error){disableUIStorage(error,"save");}
}
function send(id){if(view&&active[id])el(id).contentWindow.postMessage({
 kind:"cad-review-apply",revision:active[id].snapshot.identity.brief_sha256,state:view},"*");}
function sendTheme(id){
 if(active?.[id])el(id).contentWindow.postMessage({kind:"cad-review-theme",
 revision:active[id].snapshot.identity.brief_sha256,theme:viewerTheme.current},"*");
}
window.addEventListener("cad-theme-change",()=>frames.forEach(sendTheme));
function sendHighlights(id){
 if(!active[id])return;
 el(id).contentWindow.postMessage({kind:"cad-review-highlight",
 revision:active[id].snapshot.identity.brief_sha256,
 highlight:meshDifference.enabled?{ranges:meshDifference.result[id].ranges,
 color:id==="current"?[1,.7,.25]:[.95,.5,.85]}:null},"*");
}
function comparisonLayout(){
 const available=!!active?.previous&&!blocked;
 el("show-comparison").disabled=!available;
 el("show-comparison").checked=available&&comparing;
 el("comparison-hint").textContent=available?"":"No prior revision available";
 const visible=available&&comparing;
 el("model-views").classList.toggle("comparing",visible);
 el("previous-panel").hidden=!visible;
 el("comparison-controls").hidden=!visible;
 el("mesh-difference-enabled").disabled=!available;
 el("mesh-difference-enabled").checked=available&&meshDifference.enabled;
 if(!meshDifference.enabled)el("mesh-difference-status").textContent=
 available?"Highlights off. No feature-change or preservation claim is made.":"No prior revision available.";
}
function meshVertices(part){
 const raw=atob(part.vertices);
 return new Float32Array(Uint8Array.from(raw,c=>c.charCodeAt(0)).buffer);
}
function* comparisonTriangles(descriptor,frame,tolerance){
 const scene=descriptor.scene;
 for(let part=0;part<scene.parts.length;part++){
 const record=scene.parts[part],vertices=meshVertices(record);
 for(let start=0;start<vertices.length;start+=18){
 const points=[0,6,12].map(offset=>[0,1,2].map(a=>(
 vertices[start+offset+a]*scene.scale_mm+scene.origin_mm[a]-frame.origin_mm[a])/frame.scale_mm));
 if(!points.flat().every(Number.isFinite))throw Error("Nonfinite mesh comparison coordinates");
 const cell=[0,1,2].map(a=>Math.floor(points.reduce((sum,p)=>sum+p[a]/3,0)/tolerance));
 if(!cell.every(Number.isSafeInteger))throw Error("Mesh comparison coordinate range is unsupported");
 yield {part,face:start/18,points,cell,id:record.physical_instance_id||record.name,used:false};
 }
 }
}
function compareMeshTriangles(data){
 if(!data.previous)throw Error("A prior revision is required for mesh highlighting");
 const tolerance=2**-20,groups=new Map(),prior=[];
 const result={tolerance_mm:tolerance*data.frame.scale_mm,
 current:{ranges:data.current.scene.parts.map(()=>[]),count:0},
 previous:{ranges:data.previous.scene.parts.map(()=>[]),count:0}};
 for(const triangle of comparisonTriangles(data.previous,data.frame,tolerance)){
 if(!groups.has(triangle.id))groups.set(triangle.id,new Map());
 const group=groups.get(triangle.id),key=triangle.cell.join(",");
 if(!group.has(key))group.set(key,[]);
 group.get(key).push(triangle);prior.push(triangle);
 }
 const permutations=[[0,1,2],[0,2,1],[1,0,2],[1,2,0],[2,0,1],[2,1,0]];
 function matches(a,b){
 return permutations.some(order=>a.every((point,i)=>point.reduce(
 (sum,v,axis)=>sum+(v-b[order[i]][axis])**2,0)<=tolerance**2));
 }
 function unmatched(side,triangle){
 const ranges=result[side].ranges[triangle.part],last=ranges[ranges.length-1];
 if(last&&last[0]+last[1]===triangle.face)last[1]++;else ranges.push([triangle.face,1]);
 result[side].count++;
 }
 for(const triangle of comparisonTriangles(data.current,data.frame,tolerance)){
 const group=groups.get(triangle.id);let matched=null;
 if(group){
 // Neighbor cells avoid false mismatches at spatial-hash boundaries.
 search:for(let x=-1;x<=1;x++)for(let y=-1;y<=1;y++)for(let z=-1;z<=1;z++){
 const key=triangle.cell.map((v,i)=>v+[x,y,z][i]).join(",");
 for(const candidate of group.get(key)||[]){
 if(!candidate.used&&matches(triangle.points,candidate.points)){matched=candidate;break search;}
 }
 }
 }
 if(matched)matched.used=true;else unmatched("current",triangle);
 }
 for(const triangle of prior)if(!triangle.used)unmatched("previous",triangle);
 return result;
}
el("mesh-difference-enabled").onchange=()=>{
 try{
 if(el("mesh-difference-enabled").checked){
 if(!meshDifference.result)meshDifference.result=compareMeshTriangles(active);
 meshDifference.enabled=true;
 const result=meshDifference.result;
 el("mesh-difference-status").textContent="Unmatched triangles: current "+result.current.count+
 ", prior "+result.previous.count+" / approximate coordinate tolerance "+
 result.tolerance_mm.toPrecision(4)+" mm. Remeshing or ID changes may explain highlights.";
 }else{meshDifference.enabled=false;comparisonLayout();}
 frames.forEach(sendHighlights);
 }catch(e){
 meshDifference.enabled=false;el("mesh-difference-enabled").checked=false;
 el("mesh-difference-status").textContent="Mesh highlighting failed: "+e.message;
 notice("Mesh highlighting failed; geometry and pending revision unchanged: "+e.message);
 frames.forEach(sendHighlights);
 }
};
function modelFor(d,frame){
 const s=d.scene;
 const parts=s.parts.map(p=>{
 const v=meshVertices(p);
 for(let i=0;i<v.length;i+=6)for(let a=0;a<3;a++)v[i+a]=(v[i+a]*s.scale_mm+s.origin_mm[a]-frame.origin_mm[a])/frame.scale_mm;
 const out=new Uint8Array(v.buffer);let binary="";
 for(let i=0;i<out.length;i+=8192)binary+=String.fromCharCode(...out.subarray(i,i+8192));
 return {...p,vertices:btoa(binary),bounds:p.bounds.map(b=>b.map((x,a)=>(x*s.scale_mm+s.origin_mm[a]-frame.origin_mm[a])/frame.scale_mm))};
 });
 return {parts,extent:[frame.scale_mm,frame.scale_mm,frame.scale_mm],title:s.title,units:"mm",
 coordinateSystem:s.coordinate_system,assumptions:s.assumptions,explicitMetadata:true,reviewFrame:frame,
 reviewIdentity:d.snapshot.identity.brief_sha256};
}
function resetCamera(preset="iso"){
 if(blocked){notice("Older snapshot remains blocked. Load a newer descendant review first.");return;}
 const [yaw,pitch]=({front:[Math.PI,0],top:[Math.PI,Math.PI/2],side:[Math.PI/2,0],iso:[Math.PI-.5,.85]})[preset];
 view={...(view||{}),camera:{yaw,pitch,center_mm:[...active.frame.origin_mm],
 span_mm:Math.hypot(...active.frame.bounds_mm[1].map((x,i)=>x-active.frame.bounds_mm[0][i]))*1.12,
 zoom:1,pan:[0,0]}};
 frames.forEach(send);persist();
}
function render(data){
 active=data;blocked=false;interacting.clear();
 meshDifference.enabled=false;meshDifference.result=null;
 const identity=data.current.snapshot.identity;
 lastSeen=identity;
 el("review-title").textContent=data.current.scene.title;
 document.title=data.current.scene.title+" / CAD review";
 el("identity").textContent="Current revision: "+identity.id+" / "+identity.brief_sha256.slice(0,12)+" / unchecked at export";
 const prior=data.previous;
 el("prior-identity").textContent=prior?"Prior reference: "+prior.snapshot.identity.id+" / "+
 prior.snapshot.identity.brief_sha256.slice(0,12)+" / "+prior.validation:"No prior revision supplied.";
 const deliverable=data.current.snapshot.brief.deliverable;
 el("deliverable").textContent=deliverable?"Immediate deliverable: "+deliverable.target+
 " | Outputs: "+deliverable.outputs.join(", ")+" | Sequence: "+deliverable.sequence.join(" -> "):"";
 if(!view)resetCamera();
 const renderer=JSON.parse(el("renderer").textContent),bridge=JSON.parse(el("bridge").textContent);
 for(const id of frames){
 const d=data[id];
 el(id+"-label").textContent=d?(id==="current"?"Current model":"Prior reference: "+d.snapshot.identity.id):"Prior reference unavailable";
 if(d)el(id).srcdoc=renderer.replace("__MODEL__",safeJSON(modelFor(d,data.frame))).replace("</body>",bridge+"</body>");
 else el(id).srcdoc="<p style='font:16px system-ui'>No prior tracked revision supplied.</p>";
 }
 comparisonLayout();persist();
}
window.addEventListener("message",e=>{
 const id=frames.find(id=>el(id).contentWindow===e.source);if(!id||!active||blocked)return;
 if(e.data?.revision!==active[id]?.snapshot.identity.brief_sha256)return;
 if(e.data?.kind==="cad-review-ready"){sendTheme(id);send(id);sendHighlights(id);return;}
 if(e.data?.kind!=="cad-review-state")return;
 const state=e.data.state;
 if(state.interacting)interacting.add(id);else interacting.delete(id);
 view={...state,visibility:{...(view?.visibility||{}),...state.visibility}};
 frames.filter(other=>other!==id).forEach(send);persist();
});
function admit(data){
 const old=active.current.snapshot.identity,newId=data.current.snapshot.identity;
 const ancestors=data.current.snapshot.brief.revision.ancestors;
 if(data.current.scene.coordinate_system!==active.current.scene.coordinate_system)throw Error("Incoming coordinate frame changed; comparison refused");
 if(newId.id===old.id||!ancestors.includes(old.id))throw Error("Incoming review is not a newer descendant");
 const recovery=blocked&&newId.id===lastSeen?.id&&newId.brief_sha256===lastSeen.brief_sha256;
 if(lastSeen&&!recovery&&!ancestors.includes(lastSeen.id))throw Error("Incoming review is older than or incompatible with the last shown revision");
}
function stage(data){
 const newId=data.current.snapshot.identity;
 admit(data);
 pending=data;el("apply").disabled=false;el("review-details").open=true;
 notice("New revision "+newId.id+" is waiting. Apply when ready; the displayed snapshot has not changed.");
 return {status:"pending",revision:newId};
}
async function load(packet){
 try{return stage(await decode(packet));
 }catch(e){notice("Incoming review rejected; displayed snapshot unchanged: "+e.message);throw e;}
}
async function loadHandoff(result){
 try{
 if(result?.event!=="cadkit.revision_handoff"||result.status!=="verified"||
    !["passed","geometry_passed_browser_not_run"].includes(result.validation_status)||
    typeof result.review_packet_json!=="string"||!result.revision)
    throw Error("Expected verify --include-packet handoff");
 const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(result.review_packet_json));
 const hash=Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
 if(hash!==result.review_packet_sha256)throw Error("Checked packet changed");
 const data=await decode(JSON.parse(result.review_packet_json)),identity=data.current.snapshot.identity;
 if(["schema_version","id","parent_id","brief_sha256"].some(k=>identity[k]!==result.revision[k]))
    throw Error("Packet identity differs from checked handoff");
 return stage(data);
 }catch(e){notice("Incoming review rejected; displayed snapshot unchanged: "+e.message);throw e;}
}
function apply(){
 if(!pending)return {status:"no_pending_revision"};
 if(interacting.size){notice("Update deferred until pointer interaction ends.");return {status:"interaction_active"};}
 admit(pending);
 const data=pending;pending=null;render(data);el("apply").disabled=true;
 notice("Applied "+data.current.snapshot.identity.id+"; camera and matching component visibility retained.");
 return {status:"applied"};
}
window.cadReview={load,loadHandoff,apply,preset:resetCamera,getState:()=>({revision:active?.current.snapshot.identity,
 view,pending:pending?.current.snapshot.identity,blocked,interacting:[...interacting]})};
el("show-comparison").onchange=()=>{comparing=el("show-comparison").checked;comparisonLayout();persist();};
el("apply").onclick=apply;
el("load").onchange=async()=>{
 try{await load(JSON.parse(await el("load").files[0].text()));}catch(e){notice("Review load failed: "+e.message);}
};
for(const id of ["front","top","side","iso"])el(id).onclick=()=>resetCamera(id);
(async()=>{
 try{
 const data=await decode(JSON.parse(el("review-data").textContent));active=data;
 const saved=restoreUI();
 if(saved){
 lastSeen=saved.identity;
 view=saved.view;
 comparing=saved.comparing===true;
 if(saved.identity.brief_sha256!==data.current.snapshot.identity.brief_sha256){
 if(!data.current.snapshot.brief.revision.ancestors.includes(saved.identity.id)){
 blocked=true;el("identity").textContent="Blocked stale/unrelated snapshot "+data.current.snapshot.identity.id+"; last shown "+saved.identity.id;
 notice("An older or incompatible file was reloaded. Load a newer descendant review; old geometry was not restored.");return;}
 notice("New embedded revision loaded; camera and matching visibility retained.");}
 }
 render(data);
 }catch(e){blocked=true;notice("Review could not be opened: "+e.message);}
})();
</script></body></html>'''.replace("__THEME_CSS__", THEME_CSS).replace(
    "__THEME_SCRIPT__", THEME_SCRIPT).replace("__THEME_CONTROL__", THEME_CONTROL)


def read_packet(path):
    packet = json.loads(Path(path).read_text(encoding="utf-8"))
    if (packet.get("schema_version") != 1 or not isinstance(packet.get("payload"), str)
            or hashlib.sha256(packet["payload"].encode("utf-8")).hexdigest() != packet.get("sha256")):
        raise ValueError("Review payload hash mismatch")
    data = json.loads(packet["payload"])
    if data["schema_version"] != 1:
        raise ValueError("Unsupported review state")
    for descriptor in (data["current"], data["previous"]):
        if descriptor is not None:
            validate_snapshot(descriptor["snapshot"])
    if (data["previous"] is not None and
            data["previous"]["snapshot"]["identity"]["id"] not in
            data["current"]["snapshot"]["brief"]["revision"]["ancestors"]):
        raise ValueError("Review reference is not a prior ancestor")
    return data


def descriptor(snapshot, components, manifest):
    if any(part.get("visual_regions") for part in manifest["parts"]):
        from .regions import render_surfaces
        components, metadata, sources = render_surfaces(components, manifest)
        scene = packed_geometry(components)
        scene.update(title=manifest["name"]+f" / {len(manifest['instances'])} physical instances; finish surfaces are not parts",
                     coordinate_system=manifest["coordinate_system"], assumptions=manifest["assumptions"])
        for record in scene["parts"]:
            key = record["name"]
            record.update({k: metadata[key][k] for k in ("color", "material", "notes")})
            record.update({k: sources[key][k] for k in ("part_id", "physical_instance_id", "region_id")})
        return {"snapshot": deepcopy(snapshot), "brief_json": canonical(snapshot["brief"]),
                "scene": scene, "validation": "unchecked at export"}
    scene = packed_geometry(components)
    scene.update(title=manifest["name"], coordinate_system=manifest["coordinate_system"],
                 assumptions=manifest["assumptions"])
    for part in scene["parts"]:
        instance = next(item for item in manifest["instances"] if item["id"] == part["name"])
        info = next(item for item in manifest["parts"] if item["id"] == instance["part_id"])
        part.update(color=info["color"], material=info["material"], notes=info["notes"])
    return {"snapshot": deepcopy(snapshot), "brief_json": canonical(snapshot["brief"]),
            "scene": scene, "validation": "unchecked at export"}


def review_frame(current, previous):
    scenes = [current["scene"]]+([previous["scene"]] if previous else [])
    bounds = np.array([[min(s["bounds_mm"][0][a] for s in scenes) for a in range(3)],
                       [max(s["bounds_mm"][1][a] for s in scenes) for a in range(3)]])
    return {"bounds_mm": bounds.tolist(), "origin_mm": bounds.mean(axis=0).tolist(),
            "scale_mm": float(np.max(bounds[1]-bounds[0]))}


def write_review(snapshot, placed, manifest, stage, previous_output):
    validate_snapshot(snapshot)
    current = descriptor(snapshot, list(placed.items()), manifest)
    previous = None
    if previous_output is not None:
        prior = Path(previous_output)
        old_manifest = json.loads((prior / "manifest.json").read_text(encoding="utf-8"))
        if old_manifest.get("revision") is not None:
            old_snapshot = json.loads((prior / "revision-state.json").read_text(encoding="utf-8"))
            verify_export(old_snapshot, prior)
            old_identity = old_snapshot["identity"]
            if old_manifest["coordinate_system"] != manifest["coordinate_system"]:
                raise ValueError("Cannot compare incompatible coordinate frames")
            if old_identity["id"] == snapshot["identity"]["id"] and old_identity != snapshot["identity"]:
                raise ValueError("Revision id reused for a different brief; advance the revision")
            if old_identity == snapshot["identity"]:
                if "review" in old_manifest:
                    previous = read_packet(prior / "review-state.json")["previous"]
            else:
                if old_identity["id"] not in snapshot["brief"]["revision"]["ancestors"]:
                    raise ValueError("Cannot compare a newer or unrelated revision; reference must be an ancestor")
                if "review" in old_manifest:
                    previous = read_packet(prior / "review-state.json")["current"]
                else:
                    meshes = [(item["id"], trimesh.load_mesh(prior / item["stl"]))
                              for item in old_manifest["instances"]]
                    previous = descriptor(old_snapshot, meshes, old_manifest)
                report_path = prior / "validation.json"
                if report_path.is_file():
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    valid = (report.get("revision") == old_identity and
                             report.get("exports", {}).get("manifest_sha256") == sha256(prior / "manifest.json"))
                    previous["validation"] = ("recorded "+report["status"] if valid else
                                              "stale or incompatible validation report")
    frame = review_frame(current, previous)
    payload = canonical({"schema_version": 1, "current": current, "previous": previous, "frame": frame})
    packet = {"schema_version": 1, "payload": payload,
              "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest()}
    (stage / "review-state.json").write_text(json.dumps(packet, indent=2), encoding="utf-8")
    substitutions = {"PACKET": script_json(packet), "RENDERER": script_json(HTML), "BRIDGE": script_json(BRIDGE)}
    html = re.sub(r"__(PACKET|RENDERER|BRIDGE)__", lambda match: substitutions[match[1]], PAGE)
    (stage / "review.html").write_text(html, encoding="utf-8")
    return {"schema_version": 1, "html": "review.html", "state": "review-state.json"}


def check_review(snapshot, placed, manifest, output):
    data = read_packet(Path(output) / "review-state.json")
    if data["current"] != descriptor(snapshot, list(placed.items()), manifest):
        raise ValueError("Review geometry or source identity is stale")
    if data["frame"] != review_frame(data["current"], data["previous"]):
        raise ValueError("Review comparison frame is stale")
    return {"status": "passed", "current": snapshot["identity"],
            "previous": data["previous"]["snapshot"]["identity"] if data["previous"] else None}
