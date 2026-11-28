import {useId} from 'react';
import {ArrowDownToLine,ChartNoAxesCombined} from 'lucide-react';
import {Area,AreaChart,CartesianGrid,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import '../styles/charts.css';

type Row=Record<string,unknown>;
type Props={rows:Row[];x?:string;y?:string;unit?:string;color?:string;title?:string;interpolation?:'linear'|'stepAfter';height?:number;cursorMinutes?:number;threshold?:number;thresholdLabel?:string};
const format=(value:number)=>new Intl.NumberFormat('en',{maximumFractionDigits:Math.abs(value)<.01?4:2}).format(value);
export default function TimeSeriesChart({rows,x='minutes',y='value',unit='mm/h',color='#0d9196',title,interpolation='stepAfter',height=280,cursorMinutes,threshold,thresholdLabel='Reference depth'}:Props){
 const fillId='chart-'+useId().replace(/:/g,'');
 const data=rows.filter(row=>typeof row[x]==='number'&&Number.isFinite(row[x])&&typeof row[y]==='number'&&Number.isFinite(row[y]));
 const peak=data.length?data.reduce((a,b)=>Number(b[y])>Number(a[y])?b:a):null;
 const label=title||(unit==='mm/h'?'Rainfall intensity':unit==='m'?'Water depth':'Flow rate');
 const maxTime=Math.max(1,...data.map(row=>Number(row[x])));
 const maxValue=Math.max(0,...data.map(row=>Number(row[y])),threshold??0);
 const minValue=Math.min(0,...data.map(row=>Number(row[y])));
 function exportData(){
  const csv=[`Time (min),${label} (${unit})`,...data.map(row=>`${row[x]},${row[y]}`)].join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download=label.toLowerCase().replace(/\s+/g,'_')+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 return <section className="hydraulic-chart" aria-label={`${label} chart`}>
  <div className="hydraulic-chart-heading"><div><span className="chart-eyebrow">{label}</span><div className="chart-peak">{peak?format(Number(peak[y])):'—'} <span>{unit}</span><small>peak{peak?` at ${format(Number(peak[x]))} min`:''}</small></div></div><button className="chart-export" onClick={exportData} disabled={!data.length} title="Download plotted data as CSV" aria-label={`Download ${label} CSV`}><ArrowDownToLine size={15}/><span>CSV</span></button></div>
  {!data.length?<div className="chart-no-data" style={{height}}><ChartNoAxesCombined size={26}/><p>No samples available for this element.</p></div>:<>
   <div className="hydraulic-chart-canvas" style={{height}}><ResponsiveContainer width="100%" height="100%" minWidth={0}>
    <AreaChart data={data} margin={{top:24,right:24,left:4,bottom:12}} accessibilityLayer>
     <defs><linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={color} stopOpacity={.18}/><stop offset="100%" stopColor={color} stopOpacity={.015}/></linearGradient></defs>
     <CartesianGrid stroke="#e6edef" strokeDasharray="3 5" vertical={false}/>
     <XAxis dataKey={x} type="number" domain={[0,maxTime]} tickCount={6} minTickGap={35} tickFormatter={format} tick={{fontSize:11,fill:'#71858e'}} tickLine={false} axisLine={{stroke:'#dde7eb'}} height={32}/>
     <YAxis domain={[minValue<0?minValue*1.1:0,maxValue>0?maxValue*1.15:1]} tickCount={5} tickFormatter={format} tick={{fontSize:11,fill:'#71858e'}} tickLine={false} axisLine={false} width={58}/>
     <Tooltip cursor={{stroke:'#557b83',strokeDasharray:'3 4'}} content={({active,payload,label:time})=>active&&payload?.length?<div className="hydraulic-tooltip"><span>{format(Number(time))} min</span><strong><i style={{background:color}}/>{format(Number(payload[0].value))} <small>{unit}</small></strong><p>{label}</p></div>:null}/>
     {threshold!=null&&Number.isFinite(threshold)&&<ReferenceLine y={threshold} stroke="#c58a2d" strokeDasharray="6 4" label={{value:thresholdLabel,position:'insideTopRight',fill:'#a2762b',fontSize:10}}/>}
     {cursorMinutes!=null&&<ReferenceLine x={cursorMinutes} stroke="#557f88" strokeDasharray="3 4"/>}
     <Area type={interpolation} dataKey={y} name={label} stroke={color} strokeWidth={2.5} fill={`url(#${fillId})`} activeDot={{r:5,fill:color,stroke:'#fff',strokeWidth:2}} dot={false} isAnimationActive={false} connectNulls={false}/>
    </AreaChart>
   </ResponsiveContainer></div>
   <div className="hydraulic-chart-footer"><span><i style={{background:color}}/>{label} <small>({unit})</small></span><span>Elapsed time <small>(minutes)</small></span></div>
  </>}
 </section>;
}
