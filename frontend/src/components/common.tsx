import type React from 'react';
import {FolderOpen,Info} from 'lucide-react';
export function Badge({children,tone='teal'}:{children:React.ReactNode;tone?:string}){return <span className={'badge '+tone}>{children}</span>;}
export function Notice({children,tone='info'}:{children:React.ReactNode;tone?:string}){return <div className={'notice '+tone}><Info size={17}/><div>{children}</div></div>;}
export function Empty({icon:Icon=FolderOpen,title,children,action}:{icon?:any;title:string;children?:React.ReactNode;action?:React.ReactNode}){return <div className="empty"><div className="empty-icon"><Icon size={28}/></div><h3>{title}</h3><p>{children}</p>{action}</div>;}
export function PageHeading({title,subtitle,actions}:{title:string;subtitle:string;actions?:React.ReactNode}){return <div className="page-heading compact"><div><h1>{title}</h1><p>{subtitle}</p></div>{actions}</div>;}

/* Gauge mark: the G is a 270° dial, its crossbar is the needle resting on the water line. */
export function GaugeMark({size=28,dark=false,className=''}:{size?:number;dark?:boolean;className?:string}){
  const ring=dark?'#FFFFFF':'#0F2733',needle=dark?'#4FB8C1':'#0E7C86',water=dark?'#1F5562':'#BFE3E6';
  const id=dark?'gm-d':'gm-l';
  return <svg className={'gauge-mark '+className} width={size} height={size} viewBox="0 0 64 64" aria-hidden="true"><defs><clipPath id={id}><circle cx="32" cy="32" r="19.5"/></clipPath></defs><g clipPath={`url(#${id})`}><path d="M10 38 Q 15.5 34.5 21 38 T 32 38 T 43 38 T 54 38 V60 H10 Z" fill={water}/></g><path d="M48.97 15.03 A24 24 0 1 0 56 32" fill="none" stroke={ring} strokeWidth="6" strokeLinecap="round"/><path d="M18.5 19.5 L21 22 M32 11 V14.5 M11 32 H14.5" stroke={ring} strokeWidth="2.5" strokeLinecap="round"/><g className="gauge-needle"><path d="M56 32 H32" stroke={needle} strokeWidth="6" strokeLinecap="round"/></g><circle cx="32" cy="32" r="4.5" fill={needle}/></svg>;
}
export function GaugeLogo({size=28,dark=false}:{size?:number;dark?:boolean}){return <span className={'gauge-logo'+(dark?' dark':'')} aria-label="Gauge"><GaugeMark size={size} dark={dark}/><span className="wordmark" style={{fontSize:Math.round(size*0.6)}}>AUGE</span></span>;}

/* Decorative instrument for the sign-in page: graduated pipe-fullness dial (illustrative, no data). */
export function AuthInstrument(){
  const cx=150,cy=150,R=118,a0=135,span=270,ticks=[] as React.ReactNode[];
  const pt=(v:number,r:number)=>{const a=(a0+span*v/100)*Math.PI/180;return [cx+r*Math.cos(a),cy+r*Math.sin(a)];};
  for(let v=0;v<=100;v+=2){const major=v%10===0;const [x1,y1]=pt(v,R),[x2,y2]=pt(v,R-(major?14:7));ticks.push(<line key={v} x1={x1} y1={y1} x2={x2} y2={y2} stroke={v>80?'#7FA0AA':'#CFE3E7'} strokeWidth={major?2.5:1.2} strokeLinecap="round"/>);if(major&&v%20===0){const [tx,ty]=pt(v,R-30);ticks.push(<text key={'t'+v} x={tx} y={ty+4} fontSize="12" fill="#7FA0AA" textAnchor="middle">{v}</text>);}}
  const arc=(v1:number,v2:number,r:number)=>{const [x1,y1]=pt(v1,r),[x2,y2]=pt(v2,r);return `M${x1} ${y1} A${r} ${r} 0 ${span*(v2-v1)/100>180?1:0} 1 ${x2} ${y2}`;};
  const [nx,ny]=pt(64,R-22),[bx,by]=pt(64,-14);
  return <svg className="auth-instrument" viewBox="0 0 300 300" aria-hidden="true"><circle cx="150" cy="150" r="140" fill="#0F2733" fillOpacity="0.85" stroke="#2E6575" strokeWidth="1.5"/>{ticks}<path d={arc(0,100,R+8)} stroke="#1E4553" strokeWidth="4" fill="none" strokeLinecap="round"/><path d={arc(0,64,R+8)} stroke="#4FB8C1" strokeWidth="4" fill="none" strokeLinecap="round"/><g className="auth-needle"><line x1={bx} y1={by} x2={nx} y2={ny} stroke="#4FB8C1" strokeWidth="5" strokeLinecap="round"/></g><circle cx="150" cy="150" r="9" fill="#4FB8C1"/><circle cx="150" cy="150" r="3.5" fill="#0F2733"/><text x="150" y="250" fontSize="12" fill="#7FA0AA" textAnchor="middle" letterSpacing="1">PIPE FULLNESS · %</text></svg>;
}
export function AuthBackdrop(){
  const cols=9,rows=6,N:number[][]=[];for(let i=0;i<cols;i++)for(let j=0;j<rows;j++)N.push([120+i*86+((i*j*13)%23)-11,170+j*84+((i+j*7)%19)-9]);
  const id=(i:number,j:number)=>i*rows+j,L:React.ReactNode[]=[];
  for(let i=0;i<cols;i++)for(let j=0;j<rows;j++){const a=N[id(i,j)];if(i<cols-1&&(i+j)%4!==3){const b=N[id(i+1,j)];L.push(<line key={'h'+i+j} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]}/>);}if(j<rows-1&&(i*j)%5!==2){const b=N[id(i,j+1)];L.push(<line key={'v'+i+j} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]}/>);}}
  const hot=[[1,5],[2,5],[3,5],[4,5],[4,4],[5,4],[6,4]].map(([i,j])=>N[id(i,j)]);
  return <svg className="auth-backdrop" viewBox="0 0 1366 768" preserveAspectRatio="xMinYMid slice" aria-hidden="true"><g stroke="#2E6575" strokeWidth="2" strokeLinecap="round">{L}</g><polyline points={hot.map(p=>p.join(',')).join(' ')} fill="none" stroke="#4FB8C1" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" className="auth-flow"/>{N.map((p,i)=><circle key={i} cx={p[0]} cy={p[1]} r="3.5" fill="#0F2733" stroke="#4A8796" strokeWidth="1.5"/>)}{hot.map((p,i)=><circle key={'x'+i} cx={p[0]} cy={p[1]} r="5" fill="#4FB8C1"/>)}</svg>;
}
