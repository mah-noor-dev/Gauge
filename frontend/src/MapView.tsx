import {useEffect,useRef,useState} from 'react';
import * as C from 'cesium';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import {Layers,LocateFixed,Box,Map as MapIcon,PenTool,Check,X,Plus,Minus,Search,Maximize2,Minimize2,MapPin,Loader2} from 'lucide-react';
import './styles/map.css';

type Feature={type:string;geometry:any;properties:Record<string,any>};
type Props={boundary?:any;network?:any;onBoundary?:(g:any)=>void;onSelect?:(f:any)=>void;selectedId?:string;statuses?:Record<string,string>;palette?:Record<string,string>;height?:string;editable?:boolean};
const colours:Record<string,string>={'Within capacity':'#19977e','Near capacity':'#c58b2a','Overloaded':'#df5d70'};
const names:Record<string,string>={junction:'Junction',storage:'Storage node',outfall:'Outfall',pipe:'Pipe',channel:'Channel',catchment:'Catchment'};
// Cesium ion token comes from the server (GAUGE_CESIUM_ION_TOKEN), so it is never committed in code.
let ionToken:Promise<string>|null=null;
function cesiumToken(){if(!ionToken)ionToken=fetch('/api/v1/capabilities',{credentials:'include'}).then(r=>r.ok?r.json():{}).then((c:any)=>c.cesium_ion_token||'').catch(()=>'');return ionToken;}
const VERTICAL_EXAGGERATION=1.6; // pipes are drawn a little thicker than real so they read on screen
function circle(radius:number){const out:C.Cartesian2[]=[];for(let i=0;i<14;i++){const a=i/14*Math.PI*2;out.push(new C.Cartesian2(Math.cos(a)*radius,Math.sin(a)*radius));}return out;}
function coordinatePairs(value:any):number[][]{if(!Array.isArray(value))return [];if(typeof value[0]==='number')return [value.slice(0,2)];return value.flatMap(coordinatePairs);}
function rectangle(geometry:any,padding=.0004){const pts=coordinatePairs(geometry?.coordinates);if(!pts.length)return null;const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);return C.Rectangle.fromDegrees(Math.min(...xs)-padding,Math.min(...ys)-padding,Math.max(...xs)+padding,Math.max(...ys)+padding);}
export default function MapView(props:Props){
 const el=useRef<HTMLDivElement>(null),frame=useRef<HTMLDivElement>(null),viewer=useRef<C.Viewer|null>(null),latest=useRef(props),drawing=useRef(false),points=useRef<C.Cartesian3[]>([]),pointLayer=useRef(new C.CustomDataSource('drawing'));
 const [mode,setMode]=useState('2D'),[draw,setDraw]=useState(false),[count,setCount]=useState(0),[layerOpen,setLayerOpen]=useState(false),[findOpen,setFindOpen]=useState(false),[placeOpen,setPlaceOpen]=useState(false),[place,setPlace]=useState(''),[places,setPlaces]=useState<any[]>([]),[placeMsg,setPlaceMsg]=useState(''),[placeBusy,setPlaceBusy]=useState(false),[query,setQuery]=useState(''),[selected,setSelected]=useState(''),[full,setFull]=useState(false),[visible,setVisible]=useState({network:true,catchments:false,boundary:true,basemap:true,labels:false,photoreal:true,buildings:true,satellite:true,underground:true}),[error,setError]=useState('');
 const [city,setCity]=useState<'off'|'loading'|'ready'|'ellipsoid'>('off'),[ground,setGround]=useState<Record<string,number>>({}),buildings=useRef<C.Cesium3DTileset|null>(null),satellite=useRef<C.ImageryLayer|null>(null),photoreal=useRef<C.Cesium3DTileset|null>(null),[photoOk,setPhotoOk]=useState(false);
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
  if(boundary&&visible.boundary){const positions=C.Cartesian3.fromDegreesArray(boundary.coordinates[0].flatMap((p:number[])=>p.slice(0,2)));v.entities.add({id:'study-area',polygon:{hierarchy:positions,material:C.Color.fromCssColorString('#0c9295').withAlpha(.025)},polyline:{positions,width:2,clampToGround:mode==='3D',material:new C.PolylineDashMaterialProperty({color:C.Color.fromCssColorString('#1a8e94'),dashLength:14})}});}
  for(const feature of features){
   const p=feature.properties,g=feature.geometry;if(!g)continue;
   if((p.kind==='catchment'&&!visible.catchments)||(p.kind!=='catchment'&&!visible.network))continue;
   const active=p.id===selectedId;const colour=C.Color.fromCssColorString((props.palette||colours)[props.statuses?.[p.id]||'']||'#16878f');let entity:C.Entity;
   const in3D=mode==='3D'&&Object.keys(ground).length>0&&!realOn;
   const surface=mode==='3D'&&realOn;
   if(in3D&&g.type==='Point'&&['junction','storage','outfall'].includes(p.kind)){
    // Manhole shaft from the street down to the node invert (storage: a wide tank).
    const top=ground[p.id]??0,depth=Math.max(p.max_depth_m||1.2,.8),[lon,lat]=g.coordinates;
    const radius=p.kind==='storage'?Math.max(Math.sqrt((p.storage_area_m2||100)/Math.PI),2):1.0;
    entity=v.entities.add({id:p.id,position:C.Cartesian3.fromDegrees(lon,lat,top-depth/2),cylinder:{length:depth,topRadius:radius,bottomRadius:radius,material:(active?colour:colour.withAlpha(.85)),outline:p.kind==='storage',outlineColor:C.Color.WHITE},
     label:{text:p.swmm_id||p.id,font:'600 12px sans-serif',pixelOffset:new C.Cartesian2(0,-18),fillColor:C.Color.fromCssColorString('#1b4350'),show:active||visible.labels,showBackground:true,backgroundColor:C.Color.WHITE.withAlpha(.96),backgroundPadding:new C.Cartesian2(8,5),disableDepthTestDistance:Infinity,heightReference:C.HeightReference.NONE}});
    (entity as any).gaugeFeature=feature;continue;
   }
   if(in3D&&g.type==='LineString'){
    // Pipe as a tube at its real depth: street level at each end minus the node depth (plus offsets).
    const ends=[p.from_node,p.to_node].map((id:string)=>features.find(f=>f.properties.id===id)?.properties);
    const depthAt=(node:any,offset:number,other:any)=>{const n=node&&node.kind!=='outfall'?node:other;return Math.max((n?.max_depth_m||1.5)-(offset||0),.5);};
    const d=p.diameter_m||Math.max(p.depth_m||.5,.3),r=Math.max(d*VERTICAL_EXAGGERATION/2,.45);
    const coords=g.coordinates,n=coords.length;
    const z0=(ground[p.from_node]??0)-depthAt(ends[0],p.inlet_offset_m,ends[1])+d/2,z1=(ground[p.to_node]??0)-depthAt(ends[1],p.outlet_offset_m,ends[0])+d/2;
    const positions=coords.map((c:number[],i:number)=>C.Cartesian3.fromDegrees(c[0],c[1],z0+(z1-z0)*(n>1?i/(n-1):0)));
    entity=v.entities.add({id:p.id,polylineVolume:{positions,shape:circle(r),material:active?C.Color.fromCssColorString('#0b6f8a'):colour.withAlpha(.95),cornerType:C.CornerType.ROUNDED}});
    (entity as any).gaugeFeature=feature;continue;
   }
   if(g.type==='Point'){
    entity=v.entities.add({id:p.id,position:C.Cartesian3.fromDegrees(...g.coordinates as [number,number]),point:{heightReference:surface?C.HeightReference.CLAMP_TO_GROUND:C.HeightReference.NONE,pixelSize:active?14:p.kind==='outfall'?10:surface?9:7,color:active||p.kind==='outfall'?colour:C.Color.WHITE,outlineColor:colour,outlineWidth:active?3:2,disableDepthTestDistance:Infinity},label:{text:p.swmm_id||p.id,font:'600 12px sans-serif',pixelOffset:new C.Cartesian2(0,-23),fillColor:C.Color.fromCssColorString('#1b4350'),show:active||visible.labels,showBackground:true,backgroundColor:C.Color.WHITE.withAlpha(.96),backgroundPadding:new C.Cartesian2(8,5),disableDepthTestDistance:Infinity,distanceDisplayCondition:active?undefined:new C.DistanceDisplayCondition(0,1100)}});
   }else if(g.type==='LineString'){
    entity=v.entities.add({id:p.id,polyline:surface?{positions:C.Cartesian3.fromDegreesArray(g.coordinates.flatMap((p:number[])=>p.slice(0,2))),width:active?9:6,clampToGround:true,classificationType:C.ClassificationType.BOTH,material:colour.withAlpha(.95)}:{positions:C.Cartesian3.fromDegreesArray(g.coordinates.flatMap((p:number[])=>p.slice(0,2))),width:active?6:3,material:new C.PolylineOutlineMaterialProperty({color:colour,outlineColor:C.Color.WHITE.withAlpha(.92),outlineWidth:1})}});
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
 },[props.boundary,props.network,props.statuses,props.palette,visible,selectedId,mode,ground,photoOk]);
 useEffect(()=>{fit();setSelected('');},[props.boundary,props.network?.gauge_model?.source_sha256]);
 useEffect(()=>{const v=viewer.current;if(v){v.imageryLayers.get(0).show=visible.basemap;v.scene.requestRender();}},[visible.basemap]);
 // 3D city: Cesium World Terrain, OSM buildings and satellite imagery when a token is configured.
 async function loadCity(){
  const v=viewer.current;if(!v||city==='ready'||city==='loading')return;setCity('loading');
  const token=await cesiumToken();
  if(!token){setCity('ellipsoid');return;}
  try{
   C.Ion.defaultAccessToken=token;
   v.scene.setTerrain(new C.Terrain(C.createWorldTerrainAsync({requestVertexNormals:true})));
   const imagery=await C.createWorldImageryAsync({style:C.IonWorldImageryStyle.AERIAL});satellite.current=v.imageryLayers.addImageryProvider(imagery);satellite.current.show=visible.satellite;
   const tiles=await C.createOsmBuildingsAsync({style:new C.Cesium3DTileStyle({color:"color('#f3f1ec', 0.92)"})});buildings.current=v.scene.primitives.add(tiles);tiles.show=visible.buildings;
   // Google Photorealistic 3D Tiles through Cesium ion: real textured buildings where Google has coverage.
   try{const real=await C.createGooglePhotorealistic3DTileset({onlyUsingWithGoogleGeocoder:true});real.show=false;photoreal.current=v.scene.primitives.add(real);setPhotoOk(true);}catch{setPhotoOk(false);}
   v.scene.globe.enableLighting=false;v.scene.globe.depthTestAgainstTerrain=true;if(v.scene.skyAtmosphere)v.scene.skyAtmosphere.show=true;v.scene.fog.enabled=true;
   setCity('ready');
  }catch{setCity('ellipsoid');setError('3D terrain and buildings could not load. Check the Cesium ion token and internet connection.');}
 }
 // Ground height under every node, so pipes can sit at their real depth below the street.
 useEffect(()=>{
  const v=viewer.current;if(!v||mode!=='3D'){return;}
  const pts=features.filter(f=>f.geometry?.type==='Point');if(!pts.length){setGround({});return;}
  const carto=pts.map(f=>C.Cartographic.fromDegrees(f.geometry.coordinates[0],f.geometry.coordinates[1]));
  const done=(heights:C.Cartographic[])=>{const out:Record<string,number>={};heights.forEach((c,i)=>out[pts[i].properties.id]=Number.isFinite(c.height)?c.height:0);setGround(out);};
  if(city==='ready')C.sampleTerrainMostDetailed(v.terrainProvider,carto).then(done).catch(()=>done(carto.map(c=>{c.height=0;return c;})));
  else if(city==='ellipsoid')done(carto.map(c=>{c.height=0;return c;}));
 },[mode,city,props.network]);
 function cityView(){const v=viewer.current;if(!v)return;const r=rectangle(latest.current.boundary)||(()=>{const all=features.flatMap(f=>coordinatePairs(f.geometry?.coordinates));return all.length?rectangle({coordinates:all}):null;})();if(!r)return;
  const centre=C.Rectangle.center(r),diag=C.Cartesian3.distance(C.Cartesian3.fromRadians(r.west,r.south),C.Cartesian3.fromRadians(r.east,r.north));
  v.camera.flyToBoundingSphere(new C.BoundingSphere(C.Cartesian3.fromRadians(centre.longitude,centre.latitude,ground[Object.keys(ground)[0]]||0),diag/2),{offset:new C.HeadingPitchRange(C.Math.toRadians(20),C.Math.toRadians(-38),diag*.85),duration:1.6});}
 const realOn=mode==='3D'&&photoOk&&visible.photoreal;
 useEffect(()=>{const v=viewer.current;if(!v)return;
  // Photorealistic mesh replaces globe, imagery and OSM boxes; the network is then drawn on the street surface.
  if(photoreal.current)photoreal.current.show=realOn;v.scene.globe.show=!realOn;
  if(buildings.current)buildings.current.show=visible.buildings&&!realOn;if(satellite.current)satellite.current.show=visible.satellite;
  // X-ray: see the network through the ground and the buildings.
  const xray=mode==='3D'&&visible.underground&&!realOn;v.scene.globe.translucency.enabled=xray;v.scene.globe.translucency.frontFaceAlphaByDistance=xray?new C.NearFarScalar(200,.45,4000,.9):undefined as any;
  v.scene.screenSpaceCameraController.enableCollisionDetection=!xray;
  if(buildings.current)buildings.current.style=new C.Cesium3DTileStyle({color:xray?"color('#f3f1ec', 0.35)":"color('#f3f1ec', 0.92)"});v.scene.requestRender();},[visible.buildings,visible.satellite,visible.underground,visible.photoreal,mode,city,photoOk]);
 useEffect(()=>{if(mode==='3D'&&Object.keys(ground).length)cityView();},[ground]);
 // Go to a place: "31.4719, 74.4595" works offline; names use the Google geocoder through Cesium ion
 // (the only geocoder allowed alongside Google Photorealistic 3D Tiles).
 function goTo(destination:C.Rectangle|C.Cartesian3){const v=viewer.current;if(!v)return;if(destination instanceof C.Rectangle){const c=C.Rectangle.center(destination);const w=Math.max(destination.width,destination.height);destination=w>.002?destination:C.Rectangle.fromRadians(c.longitude-.001,c.latitude-.001,c.longitude+.001,c.latitude+.001);}
  v.camera.flyTo({destination,duration:1.2});setPlaceOpen(false);setPlaces([]);}
 async function searchPlace(){
  const text=place.trim();setPlaces([]);setPlaceMsg('');if(!text)return;
  const m=text.replace(/[°NnEe]/g,' ').match(/^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$/);
  if(m){const lat=Number(m[1]),lon=Number(m[2]);if(Math.abs(lat)<=90&&Math.abs(lon)<=180){goTo(C.Rectangle.fromDegrees(lon-.004,lat-.003,lon+.004,lat+.003));return;}}
  const token=await cesiumToken();const v=viewer.current;
  if(!token||!v){setPlaceMsg('Place names need GAUGE_CESIUM_ION_TOKEN. You can still type coordinates, e.g. 31.4719, 74.4595.');return;}
  setPlaceBusy(true);
  try{C.Ion.defaultAccessToken=token;const service=new C.IonGeocoderService({scene:v.scene,geocodeProviderType:C.IonGeocodeProviderType.GOOGLE});const found=await service.geocode(text);setPlaces(found.slice(0,6));if(!found.length)setPlaceMsg('No place found. Try a fuller name or coordinates.');}
  catch{setPlaceMsg('Place search is unavailable right now. Type coordinates instead, e.g. 31.4719, 74.4595.');}
  finally{setPlaceBusy(false);}
 }
 function start(){drawing.current=true;points.current=[];pointLayer.current.entities.removeAll();setDraw(true);setCount(0);setLayerOpen(false);setFindOpen(false);}
 function finish(){if(points.current.length<3)return;const ring=points.current.map(p=>{const c=C.Cartographic.fromCartesian(p);return [C.Math.toDegrees(c.longitude),C.Math.toDegrees(c.latitude)];});ring.push(ring[0]);latest.current.onBoundary?.({type:'Polygon',coordinates:[ring]});cancel();}
 function cancel(){drawing.current=false;setDraw(false);pointLayer.current.entities.removeAll();viewer.current?.scene.requestRender();}
 async function toggleFullscreen(){try{if(document.fullscreenElement)await document.exitFullscreen();else await frame.current?.requestFullscreen();}catch{setError('Full-screen view is unavailable in this browser.');}}
 return <div ref={frame} className="map-frame refined-map" style={{height:full?'100vh':props.height||'550px'}} aria-label="Drainage network map">
  <div ref={el} className="cesium-host"/>{error&&<div className="map-error" role="alert">{error}<button aria-label="Dismiss map message" onClick={()=>setError('')}><X size={14}/></button></div>}
  <div className="map-toolbar"><div className="map-tool-group"><div className="map-mode-switch"><button aria-label="2D map" aria-pressed={mode==='2D'} className={mode==='2D'?'selected':''} onClick={()=>{viewer.current?.scene.morphTo2D(.5);setMode('2D');setGround({});}}><MapIcon size={15}/><span>2D</span></button><button aria-label="3D map" aria-pressed={mode==='3D'} className={mode==='3D'?'selected':''} onClick={()=>{viewer.current?.scene.morphTo3D(.5);setMode('3D');loadCity();}}><Box size={15}/><span>3D</span></button></div><button className={'map-control '+(layerOpen?'is-active':'')} aria-expanded={layerOpen} onClick={()=>{setLayerOpen(!layerOpen);setFindOpen(false);setPlaceOpen(false);}}><Layers size={16}/><span>Layers</span></button>{features.length>0&&<button className={'map-control '+(findOpen?'is-active':'')} aria-label="Find network asset" aria-expanded={findOpen} onClick={()=>{setFindOpen(!findOpen);setLayerOpen(false);setPlaceOpen(false);}}><Search size={16}/><span>Find asset</span></button>}<button className={'map-control '+(placeOpen?'is-active':'')} aria-label="Go to a place" aria-expanded={placeOpen} onClick={()=>{setPlaceOpen(!placeOpen);setLayerOpen(false);setFindOpen(false);}}><MapPin size={16}/><span>Go to place</span></button>{props.editable&&!draw&&<button className="map-control" onClick={start}><PenTool size={15}/><span>Draw area</span></button>}</div><button className="map-control map-fullscreen" onClick={toggleFullscreen} aria-label={full?'Exit full screen':'Open full screen'}>{full?<Minimize2 size={16}/>:<Maximize2 size={16}/>}</button></div>
  {layerOpen&&<div className="map-popover map-layer-popover"><div className="map-popover-heading"><strong>Visible layers</strong><button aria-label="Close layers" onClick={()=>setLayerOpen(false)}><X size={14}/></button></div>{Object.entries(visible).filter(([key])=>(mode==='3D'||!['photoreal','buildings','satellite','underground'].includes(key))&&(key!=='photoreal'||photoOk)).map(([key,value])=><label key={key}><span>{({network:'Drainage network',catchments:'Catchment areas',boundary:'Study boundary',basemap:'Street basemap',labels:'Asset labels',photoreal:'Photorealistic 3D city (Google)',buildings:'3D building blocks (OSM)',satellite:'Satellite imagery',underground:'See-through ground (X-ray)'} as Record<string,string>)[key]}</span><input type="checkbox" checked={value} onChange={e=>setVisible({...visible,[key]:e.target.checked})}/></label>)}<p>Labels appear close up. Select an asset to show its name at any zoom.</p></div>}
  {findOpen&&<div className="map-popover map-search-popover"><label>Find a node, pipe or catchment<input autoFocus value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search asset ID or type…"/></label>{!query.trim()?<p>Search your {features.length} network assets.</p>:!filtered.length?<p>No matching assets.</p>:<div className="map-search-results">{filtered.map(f=><button key={f.properties.id} onClick={()=>choose(f,true)}><span>{f.properties.swmm_id||f.properties.id}</span><small>{names[f.properties.kind]||f.properties.kind}</small></button>)}</div>}</div>}
  {placeOpen&&<div className="map-popover map-search-popover"><form onSubmit={e=>{e.preventDefault();searchPlace();}}><label>Search a place or coordinates<input autoFocus value={place} onChange={e=>setPlace(e.target.value)} placeholder="DHA Phase 6, Lahore · or 31.4719, 74.4595"/></label></form>{placeBusy?<p><Loader2 size={13} className="spin"/> Searching…</p>:placeMsg?<p>{placeMsg}</p>:places.length?<div className="map-search-results">{places.map((r,i)=><button key={i} onClick={()=>goTo(r.destination)}><span>{r.displayName}</span></button>)}</div>:<p>Press Enter to search. Then use Draw area to outline your study area.</p>}</div>}
  <div className="map-navigation"><button aria-label="Zoom in" onClick={()=>{const v=viewer.current;v?.camera.zoomIn((v.camera.positionCartographic.height||1000)*.35);v?.scene.requestRender();}}><Plus size={19}/></button><button aria-label="Zoom out" onClick={()=>{const v=viewer.current;v?.camera.zoomOut((v.camera.positionCartographic.height||1000)*.35);v?.scene.requestRender();}}><Minus size={19}/></button><button aria-label="Fit study area" onClick={fit}><LocateFixed size={18}/></button></div>
  {draw&&<div className="map-drawing-bar"><span>{count} corners · click the map to draw</span><button disabled={count<3} onClick={finish}><Check size={15}/>Finish</button><button onClick={cancel} aria-label="Cancel drawing"><X size={16}/></button></div>}
  <div className="map-bottom"><div className="map-key">{statusView?Object.entries(props.palette||colours).map(([label,colour])=><span key={label}><i style={{background:colour}}/>{label}</span>):<><span><i className="map-key-line"/>Drainage network</span><span><i className="map-key-node"/>Node</span><span><i className="map-key-outfall"/>Outfall</span></>}<span><i className="map-key-boundary"/>Study boundary</span></div>{nodes>0&&<span className="map-asset-count">{nodes} nodes · {links} links</span>}</div>
  {selectedFeature&&<div className="map-selection-chip"><span className="dot teal"/><span>{names[selectedFeature.properties.kind]} <strong>{selectedFeature.properties.swmm_id||selectedId}</strong></span><button onClick={()=>{setSelected('');latest.current.onSelect?.(null);}} aria-label="Clear asset selection"><X size={13}/></button></div>}
  {mode==='3D'&&<div className="map-view-note">{realOn?'Photorealistic 3D city (Google, via Cesium ion) · network drawn on the street surface':city==='ready'?'3D city · terrain, OSM buildings and imagery from Cesium ion · pipe sizes drawn ×'+VERTICAL_EXAGGERATION:city==='loading'?'Loading 3D city…':'Flat 3D view · add GAUGE_CESIUM_ION_TOKEN for terrain and buildings'}</div>}
 </div>;
}
