import {useEffect,useRef,useState} from 'react';
import * as C from 'cesium';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import {Layers,LocateFixed,Box,Map as MapIcon,PenTool,Check,X,Plus,Minus,Search,Maximize2,Minimize2} from 'lucide-react';
import './styles/map.css';

type Feature={type:string;geometry:any;properties:Record<string,any>};
type Props={boundary?:any;network?:any;onBoundary?:(g:any)=>void;onSelect?:(f:any)=>void;selectedId?:string;statuses?:Record<string,string>;palette?:Record<string,string>;height?:string;editable?:boolean};
const colours:Record<string,string>={'Within capacity':'#19977e','Near capacity':'#c58b2a','Overloaded':'#df5d70'};
const names:Record<string,string>={junction:'Junction',storage:'Storage node',outfall:'Outfall',pipe:'Pipe',channel:'Channel',catchment:'Catchment'};
function coordinatePairs(value:any):number[][]{if(!Array.isArray(value))return [];if(typeof value[0]==='number')return [value.slice(0,2)];return value.flatMap(coordinatePairs);}
function rectangle(geometry:any,padding=.0004){const pts=coordinatePairs(geometry?.coordinates);if(!pts.length)return null;const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);return C.Rectangle.fromDegrees(Math.min(...xs)-padding,Math.min(...ys)-padding,Math.max(...xs)+padding,Math.max(...ys)+padding);}
export default function MapView(props:Props){
 const el=useRef<HTMLDivElement>(null),frame=useRef<HTMLDivElement>(null),viewer=useRef<C.Viewer|null>(null),latest=useRef(props),drawing=useRef(false),points=useRef<C.Cartesian3[]>([]),pointLayer=useRef(new C.CustomDataSource('drawing'));
 const [mode,setMode]=useState('2D'),[draw,setDraw]=useState(false),[count,setCount]=useState(0),[layerOpen,setLayerOpen]=useState(false),[findOpen,setFindOpen]=useState(false),[query,setQuery]=useState(''),[selected,setSelected]=useState(''),[full,setFull]=useState(false),[visible,setVisible]=useState({network:true,catchments:false,boundary:true,basemap:true,labels:false}),[error,setError]=useState('');
 latest.current=props;
 const features:Feature[]=props.network?.features||[],selectedId=props.selectedId??selected;
 const selectedFeature=features.find(f=>f.properties.id===selectedId);
 const filtered=query.trim()?features.filter(f=>`${f.properties.id} ${f.properties.swmm_id||''} ${names[f.properties.kind]||''}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0,7):[];
 const nodes=features.filter(f=>['junction','storage','outfall'].includes(f.properties.kind)).length;
 const links=features.filter(f=>['pipe','channel'].includes(f.properties.kind)).length;
 const statusView=!!props.statuses&&Object.keys(props.statuses).length>0;
 function fit(){const v=viewer.current;if(!v)return;let destination=rectangle(latest.current.boundary);if(!destination){const all=(latest.current.network?.features||[]).flatMap((f:Feature)=>coordinatePairs(f.geometry?.coordinates));if(all.length)destination=rectangle({coordinates:all});}v.camera.flyTo({destination:destination||C.Cartesian3.fromDegrees(70,30,2800000),duration:.5});}
 function choose(feature:Feature,zoom=false){setSelected(feature.properties.id);if(feature.properties.kind==='catchment')setVisible(v=>({...v,catchments:true}));latest.current.onSelect?.(feature);setFindOpen(false);setQuery('');if(zoom){const target=rectangle(feature.geometry,.0005);if(target)viewer.current?.camera.flyTo({destination:target,duration:.5});}}
 useEffect(()=>{
  if(!el.current)return;
  let v:C.Viewer|undefined;
  try{
   v=new C.Viewer(el.current,{animation:false,timeline:false,baseLayerPicker:false,geocoder:false,homeButton:false,sceneModePicker:false,navigationHelpButton:false,fullscreenButton:false,infoBox:false,selectionIndicator:false,baseLayer:false,terrainProvider:new C.EllipsoidTerrainProvider(),sceneMode:C.SceneMode.SCENE2D,requestRenderMode:true,maximumRenderTimeChange:Infinity});
   viewer.current=v;v.useBrowserRecommendedResolution=false;v.resolutionScale=1;
   v.scene.postProcessStages.fxaa.enabled=true;
   const imagery=v.imageryLayers.addImageryProvider(new C.OpenStreetMapImageryProvider({url:'https://tile.openstreetmap.org/'}));
   imagery.saturation=.3;imagery.brightness=1.06;imagery.contrast=.92;
   v.scene.backgroundColor=C.Color.fromCssColorString('#edf3f2');v.scene.globe.baseColor=C.Color.fromCssColorString('#edf3f2');
   v.dataSources.add(pointLayer.current);v.screenSpaceEventHandler.removeInputAction(C.ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
   v.screenSpaceEventHandler.setInputAction((e:any)=>{
    if(!v)return;
    if(drawing.current){
     const cart=v.camera.pickEllipsoid(e.position,v.scene.globe.ellipsoid);if(!cart)return;
     points.current.push(cart);setCount(points.current.length);pointLayer.current.entities.add({position:cart,point:{pixelSize:8,color:C.Color.fromCssColorString('#0b8c92'),outlineColor:C.Color.WHITE,outlineWidth:2}});
     if(points.current.length>1){pointLayer.current.entities.removeById('line');pointLayer.current.entities.add({id:'line',polyline:{positions:points.current,width:2,material:C.Color.fromCssColorString('#0b8c92')}});}v.scene.requestRender();
    }else{const picked=v.scene.pick(e.position);const feature=picked?.id?.gaugeFeature;if(feature)choose(feature);}
   },C.ScreenSpaceEventType.LEFT_CLICK);
   v.screenSpaceEventHandler.setInputAction((e:any)=>{if(v)v.canvas.style.cursor=drawing.current?'crosshair':v.scene.pick(e.endPosition)?.id?.gaugeFeature?'pointer':'grab';},C.ScreenSpaceEventType.MOUSE_MOVE);
   fit();
  }catch{setError('The map could not start. Enable hardware acceleration and WebGL, then reload.');}
  const fullscreen=()=>setFull(document.fullscreenElement===frame.current);document.addEventListener('fullscreenchange',fullscreen);
  return()=>{document.removeEventListener('fullscreenchange',fullscreen);if(v&&!v.isDestroyed())v.destroy();viewer.current=null;};
 },[]);
 useEffect(()=>{
  const v=viewer.current;if(!v)return;v.entities.removeAll();
  const boundary=props.boundary;
  if(boundary&&visible.boundary){const positions=C.Cartesian3.fromDegreesArray(boundary.coordinates[0].flatMap((p:number[])=>p.slice(0,2)));v.entities.add({id:'study-area',polygon:{hierarchy:positions,material:C.Color.fromCssColorString('#0c9295').withAlpha(.025)},polyline:{positions,width:2,material:new C.PolylineDashMaterialProperty({color:C.Color.fromCssColorString('#1a8e94'),dashLength:14})}});}
  for(const feature of features){
   const p=feature.properties,g=feature.geometry;if(!g)continue;
   if((p.kind==='catchment'&&!visible.catchments)||(p.kind!=='catchment'&&!visible.network))continue;
   const active=p.id===selectedId;const colour=C.Color.fromCssColorString((props.palette||colours)[props.statuses?.[p.id]||'']||'#16878f');let entity:C.Entity;
   if(g.type==='Point'){
    entity=v.entities.add({id:p.id,position:C.Cartesian3.fromDegrees(...g.coordinates as [number,number]),point:{pixelSize:active?14:p.kind==='outfall'?10:7,color:active||p.kind==='outfall'?colour:C.Color.WHITE,outlineColor:colour,outlineWidth:active?3:2,disableDepthTestDistance:Infinity},label:{text:p.swmm_id||p.id,font:'600 12px sans-serif',pixelOffset:new C.Cartesian2(0,-23),fillColor:C.Color.fromCssColorString('#1b4350'),show:active||visible.labels,showBackground:true,backgroundColor:C.Color.WHITE.withAlpha(.96),backgroundPadding:new C.Cartesian2(8,5),disableDepthTestDistance:Infinity,distanceDisplayCondition:active?undefined:new C.DistanceDisplayCondition(0,1100)}});
   }else if(g.type==='LineString'){
    entity=v.entities.add({id:p.id,polyline:{positions:C.Cartesian3.fromDegreesArray(g.coordinates.flatMap((p:number[])=>p.slice(0,2))),width:active?6:3,material:new C.PolylineOutlineMaterialProperty({color:colour,outlineColor:C.Color.WHITE.withAlpha(.92),outlineWidth:1})}});
   }else if(g.type==='Polygon'||g.type==='MultiPolygon'){
    const polygons=g.type==='MultiPolygon'?g.coordinates:[g.coordinates];
    for(let part=0;part<polygons.length;part++){
     const rings=polygons[part],positions=(ring:number[][])=>C.Cartesian3.fromDegreesArray(ring.flatMap(q=>q.slice(0,2)));
     const hierarchy=new C.PolygonHierarchy(positions(rings[0]),rings.slice(1).map((hole:number[][])=>new C.PolygonHierarchy(positions(hole))));
     const polygonEntity=v.entities.add({id:part===0?p.id:`${p.id}#part${part}`,polygon:{hierarchy,material:C.Color.fromCssColorString('#36aa9d').withAlpha(active?.22:.065)},polyline:{positions:positions(rings[0]),width:active?2:1,material:C.Color.fromCssColorString(active?'#0f8e94':'#a9cfcb')}});
     (polygonEntity as any).gaugeFeature=feature;
    }continue;
   }else continue;
   (entity as any).gaugeFeature=feature;
  }v.scene.requestRender();
 },[props.boundary,props.network,props.statuses,props.palette,visible,selectedId]);
 useEffect(()=>{fit();setSelected('');},[props.boundary,props.network?.gauge_model?.source_sha256]);
 useEffect(()=>{const v=viewer.current;if(v){v.imageryLayers.get(0).show=visible.basemap;v.scene.requestRender();}},[visible.basemap]);
 function start(){drawing.current=true;points.current=[];pointLayer.current.entities.removeAll();setDraw(true);setCount(0);setLayerOpen(false);setFindOpen(false);}
 function finish(){if(points.current.length<3)return;const ring=points.current.map(p=>{const c=C.Cartographic.fromCartesian(p);return [C.Math.toDegrees(c.longitude),C.Math.toDegrees(c.latitude)];});ring.push(ring[0]);latest.current.onBoundary?.({type:'Polygon',coordinates:[ring]});cancel();}
 function cancel(){drawing.current=false;setDraw(false);pointLayer.current.entities.removeAll();viewer.current?.scene.requestRender();}
 async function toggleFullscreen(){try{if(document.fullscreenElement)await document.exitFullscreen();else await frame.current?.requestFullscreen();}catch{setError('Full-screen view is unavailable in this browser.');}}
 return <div ref={frame} className="map-frame refined-map" style={{height:full?'100vh':props.height||'550px'}} aria-label="Drainage network map">
  <div ref={el} className="cesium-host"/>{error&&<div className="map-error" role="alert">{error}<button aria-label="Dismiss map message" onClick={()=>setError('')}><X size={14}/></button></div>}
  <div className="map-toolbar"><div className="map-tool-group"><div className="map-mode-switch"><button aria-label="2D map" aria-pressed={mode==='2D'} className={mode==='2D'?'selected':''} onClick={()=>{viewer.current?.scene.morphTo2D(.5);setMode('2D');}}><MapIcon size={15}/><span>2D</span></button><button aria-label="3D map" aria-pressed={mode==='3D'} className={mode==='3D'?'selected':''} onClick={()=>{viewer.current?.scene.morphTo3D(.5);setMode('3D');}}><Box size={15}/><span>3D</span></button></div><button className={'map-control '+(layerOpen?'is-active':'')} aria-expanded={layerOpen} onClick={()=>{setLayerOpen(!layerOpen);setFindOpen(false);}}><Layers size={16}/><span>Layers</span></button>{features.length>0&&<button className={'map-control '+(findOpen?'is-active':'')} aria-label="Find network asset" aria-expanded={findOpen} onClick={()=>{setFindOpen(!findOpen);setLayerOpen(false);}}><Search size={16}/><span>Find asset</span></button>}{props.editable&&!draw&&<button className="map-control" onClick={start}><PenTool size={15}/><span>Draw area</span></button>}</div><button className="map-control map-fullscreen" onClick={toggleFullscreen} aria-label={full?'Exit full screen':'Open full screen'}>{full?<Minimize2 size={16}/>:<Maximize2 size={16}/>}</button></div>
  {layerOpen&&<div className="map-popover map-layer-popover"><div className="map-popover-heading"><strong>Visible layers</strong><button aria-label="Close layers" onClick={()=>setLayerOpen(false)}><X size={14}/></button></div>{Object.entries(visible).map(([key,value])=><label key={key}><span>{({network:'Drainage network',catchments:'Catchment areas',boundary:'Study boundary',basemap:'Street basemap',labels:'Asset labels'} as Record<string,string>)[key]}</span><input type="checkbox" checked={value} onChange={e=>setVisible({...visible,[key]:e.target.checked})}/></label>)}<p>Labels appear close up. Select an asset to show its name at any zoom.</p></div>}
  {findOpen&&<div className="map-popover map-search-popover"><label>Find a node, pipe or catchment<input autoFocus value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search asset ID or type…"/></label>{!query.trim()?<p>Search your {features.length} network assets.</p>:!filtered.length?<p>No matching assets.</p>:<div className="map-search-results">{filtered.map(f=><button key={f.properties.id} onClick={()=>choose(f,true)}><span>{f.properties.swmm_id||f.properties.id}</span><small>{names[f.properties.kind]||f.properties.kind}</small></button>)}</div>}</div>}
  <div className="map-navigation"><button aria-label="Zoom in" onClick={()=>{const v=viewer.current;v?.camera.zoomIn((v.camera.positionCartographic.height||1000)*.35);v?.scene.requestRender();}}><Plus size={19}/></button><button aria-label="Zoom out" onClick={()=>{const v=viewer.current;v?.camera.zoomOut((v.camera.positionCartographic.height||1000)*.35);v?.scene.requestRender();}}><Minus size={19}/></button><button aria-label="Fit study area" onClick={fit}><LocateFixed size={18}/></button></div>
  {draw&&<div className="map-drawing-bar"><span>{count} corners · click the map to draw</span><button disabled={count<3} onClick={finish}><Check size={15}/>Finish</button><button onClick={cancel} aria-label="Cancel drawing"><X size={16}/></button></div>}
  <div className="map-bottom"><div className="map-key">{statusView?Object.entries(props.palette||colours).map(([label,colour])=><span key={label}><i style={{background:colour}}/>{label}</span>):<><span><i className="map-key-line"/>Drainage network</span><span><i className="map-key-node"/>Node</span><span><i className="map-key-outfall"/>Outfall</span></>}<span><i className="map-key-boundary"/>Study boundary</span></div>{nodes>0&&<span className="map-asset-count">{nodes} nodes · {links} links</span>}</div>
  {selectedFeature&&<div className="map-selection-chip"><span className="dot teal"/><span>{names[selectedFeature.properties.kind]} <strong>{selectedFeature.properties.swmm_id||selectedId}</strong></span><button onClick={()=>{setSelected('');latest.current.onSelect?.(null);}} aria-label="Clear asset selection"><X size={13}/></button></div>}
  {mode==='3D'&&<div className="map-view-note">Ellipsoid view · terrain unavailable</div>}
 </div>;
}
