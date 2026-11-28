import {useEffect,useRef,useState} from 'react';
import * as C from 'cesium';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import {Layers,LocateFixed,Box,Map as MapIcon,PenTool,Check,X,Plus,Minus} from 'lucide-react';
type Props={boundary?:any;network?:any;onBoundary?:(g:any)=>void;onSelect?:(f:any)=>void;statuses?:Record<string,string>;height?:string;editable?:boolean};
const colours:Record<string,string>={'Within capacity':'#19a58d','Near capacity':'#e8a73c','Overloaded':'#e76274'};
export default function MapView(props:Props){
 const el=useRef<HTMLDivElement>(null),viewer=useRef<C.Viewer|null>(null),latest=useRef(props),drawing=useRef(false),points=useRef<C.Cartesian3[]>([]),pointLayer=useRef(new C.CustomDataSource('drawing'));
 const [mode,setMode]=useState('2D'),[draw,setDraw]=useState(false),[count,setCount]=useState(0),[layerOpen,setLayerOpen]=useState(false),[visible,setVisible]=useState({network:true,catchments:true,boundary:true,basemap:true}),[error,setError]=useState('');
 latest.current=props;
 function fit(){const v=viewer.current;if(!v)return;const geo=latest.current.boundary; if(geo){const flat=geo.coordinates[0];const xs=flat.map((p:any)=>p[0]),ys=flat.map((p:any)=>p[1]);v.camera.flyTo({destination:C.Rectangle.fromDegrees(Math.min(...xs)-.001,Math.min(...ys)-.001,Math.max(...xs)+.001,Math.max(...ys)+.001),duration:.6});}else{v.camera.flyTo({destination:C.Cartesian3.fromDegrees(70,30,2800000),duration:.6});}}
 useEffect(()=>{
  if(!el.current)return;
  let v:C.Viewer;
  try{
   v=new C.Viewer(el.current,{animation:false,timeline:false,baseLayerPicker:false,geocoder:false,homeButton:false,sceneModePicker:false,navigationHelpButton:false,fullscreenButton:false,infoBox:false,selectionIndicator:false,baseLayer:false,terrainProvider:new C.EllipsoidTerrainProvider(),sceneMode:C.SceneMode.SCENE2D,requestRenderMode:true});
   viewer.current=v;
   v.imageryLayers.addImageryProvider(new C.OpenStreetMapImageryProvider({url:'https://tile.openstreetmap.org/'}));
   v.scene.backgroundColor=C.Color.fromCssColorString('#e9f0ee');v.scene.globe.baseColor=C.Color.fromCssColorString('#e9f0ee');
   v.dataSources.add(pointLayer.current);
   v.screenSpaceEventHandler.removeInputAction(C.ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
   v.screenSpaceEventHandler.setInputAction((e:any)=>{
    if(drawing.current){
      const cart=v.camera.pickEllipsoid(e.position,v.scene.globe.ellipsoid);if(!cart)return;
      points.current.push(cart);setCount(points.current.length);pointLayer.current.entities.add({position:cart,point:{pixelSize:9,color:C.Color.fromCssColorString('#0b8c92'),outlineColor:C.Color.WHITE,outlineWidth:2}});
      if(points.current.length>1){pointLayer.current.entities.removeById('line');pointLayer.current.entities.add({id:'line',polyline:{positions:points.current,width:3,material:C.Color.fromCssColorString('#0b8c92')}});}v.scene.requestRender();
    }else{const picked=v.scene.pick(e.position);const f=picked?.id?.gaugeFeature;if(f)latest.current.onSelect?.(f);}
   },C.ScreenSpaceEventType.LEFT_CLICK);
   fit();
  }catch{setError('The map could not start. Enable browser hardware acceleration and WebGL, then reload. Your saved project data remains available.');}
  return()=>{if(v&&!v.isDestroyed())v.destroy();viewer.current=null;};
 },[]);
 useEffect(()=>{const v=viewer.current;if(!v)return;v.entities.removeAll();
  const polygon=props.boundary;
  if(polygon&&visible.boundary){v.entities.add({id:'study-area',polygon:{hierarchy:C.Cartesian3.fromDegreesArray(polygon.coordinates[0].flatMap((p:any)=>p.slice(0,2))),material:C.Color.fromCssColorString('#1d9297').withAlpha(.08),outline:true,outlineColor:C.Color.fromCssColorString('#168991')},polyline:{positions:C.Cartesian3.fromDegreesArray(polygon.coordinates[0].flatMap((p:any)=>p.slice(0,2))),width:2,material:C.Color.fromCssColorString('#18878d')}});}
  for(const f of props.network?.features||[]){
   const p=f.properties,g=f.geometry;if(!g)continue;
   if((p.kind==='catchment'&&!visible.catchments)||(p.kind!=='catchment'&&!visible.network))continue;
   const c=C.Color.fromCssColorString(colours[props.statuses?.[p.id]||'']||'#148b9c');let entity:C.Entity;
   if(g.type==='Point'){entity=v.entities.add({id:p.id,position:C.Cartesian3.fromDegrees(...g.coordinates as [number,number]),point:{pixelSize:p.kind==='outfall'?13:10,color:c,outlineColor:C.Color.WHITE,outlineWidth:2,disableDepthTestDistance:Number.POSITIVE_INFINITY},label:{text:p.id,font:'11px sans-serif',pixelOffset:new C.Cartesian2(0,-20),fillColor:C.Color.fromCssColorString('#173d4b'),showBackground:true,backgroundColor:C.Color.WHITE.withAlpha(.85),disableDepthTestDistance:Number.POSITIVE_INFINITY}});}
   else if(g.type==='LineString'){entity=v.entities.add({id:p.id,polyline:{positions:C.Cartesian3.fromDegreesArray(g.coordinates.flatMap((p:any)=>p.slice(0,2))),width:4,material:c}});}
   else if(g.type==='Polygon'||g.type==='MultiPolygon'){
    const polygons=g.type==='MultiPolygon'?g.coordinates:[g.coordinates];
    for(let part=0;part<polygons.length;part++){
     const rings=polygons[part];
     const hierarchy=new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(rings[0].flatMap((q:any)=>q.slice(0,2))),rings.slice(1).map((hole:any)=>new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(hole.flatMap((q:any)=>q.slice(0,2))))));
     const polygonEntity=v.entities.add({id:part===0?p.id:p.id+'#part'+part,polygon:{hierarchy,material:C.Color.fromCssColorString('#36aa9d').withAlpha(.1),outline:true,outlineColor:C.Color.fromCssColorString('#8ccdc5')}});
     (polygonEntity as any).gaugeFeature=f;
    }continue;
   }
   else continue;
   (entity as any).gaugeFeature=f;
  }v.scene.requestRender();
 },[props.boundary,props.network,props.statuses,visible]);
 useEffect(()=>{fit();},[props.boundary]);
 useEffect(()=>{const v=viewer.current;if(v)v.imageryLayers.get(0).show=visible.basemap;},[visible.basemap]);
 function start(){drawing.current=true;points.current=[];pointLayer.current.entities.removeAll();setDraw(true);setCount(0);}
 function finish(){if(points.current.length<3)return;const ring=points.current.map(p=>{const c=C.Cartographic.fromCartesian(p);return [C.Math.toDegrees(c.longitude),C.Math.toDegrees(c.latitude)];});ring.push(ring[0]);latest.current.onBoundary?.({type:'Polygon',coordinates:[ring]});drawing.current=false;setDraw(false);pointLayer.current.entities.removeAll();}
 function cancel(){drawing.current=false;setDraw(false);pointLayer.current.entities.removeAll();}
 return <div className="map-frame" style={{height:props.height||'550px'}}><div ref={el} className="cesium-host"/>{error&&<div className="map-error">{error}</div>}
 <div className="map-tools"><div className="segmented"><button className={mode==='2D'?'selected':''} onClick={()=>{viewer.current?.scene.morphTo2D(.5);setMode('2D');}}><MapIcon size={14}/>2D</button><button className={mode==='3D'?'selected':''} onClick={()=>{viewer.current?.scene.morphTo3D(.5);setMode('3D');}}><Box size={14}/>3D</button></div><button className="map-btn" onClick={()=>setLayerOpen(!layerOpen)}><Layers size={15}/>Layers</button>{props.editable&&!draw&&<button className="map-btn" onClick={start}><PenTool size={15}/>Draw area</button>}</div>
 {layerOpen&&<div className="map-layer-menu">{Object.entries(visible).map(([key,value])=><label key={key}><input type="checkbox" checked={value} onChange={e=>setVisible({...visible,[key]:e.target.checked})}/>{key==='basemap'?'Street map':key[0].toUpperCase()+key.slice(1)}</label>)}</div>}
 <div className="map-zoom"><button title="Zoom in" onClick={()=>{viewer.current?.camera.zoomIn((viewer.current.camera.positionCartographic.height||1000)*.4);viewer.current?.scene.requestRender();}}><Plus size={18}/></button><button title="Zoom out" onClick={()=>{viewer.current?.camera.zoomOut((viewer.current.camera.positionCartographic.height||1000)*.6);viewer.current?.scene.requestRender();}}><Minus size={18}/></button><button title="Fit study area" onClick={fit}><LocateFixed size={18}/></button></div>
 {draw&&<div className="draw-message"><span>Click polygon corners · {count} points</span><button disabled={count<3} onClick={finish}><Check size={15}/>Finish</button><button onClick={cancel} title="Cancel drawing"><X size={15}/></button></div>}
 <div className="map-legend"><span className="dot teal"/>Drainage network <span className="boundary-key"/>Study boundary</div>
 {mode==='3D'&&<div className="terrain-note">Ellipsoid view · terrain/buildings not configured</div>}
 </div>;
}
