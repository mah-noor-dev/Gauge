import type React from 'react';
import {FolderOpen,Info} from 'lucide-react';
export function Badge({children,tone='teal'}:{children:React.ReactNode;tone?:string}){return <span className={'badge '+tone}>{children}</span>;}
export function Notice({children,tone='info'}:{children:React.ReactNode;tone?:string}){return <div className={'notice '+tone}><Info size={17}/><div>{children}</div></div>;}
export function Empty({icon:Icon=FolderOpen,title,children,action}:{icon?:any;title:string;children?:React.ReactNode;action?:React.ReactNode}){return <div className="empty"><div className="empty-icon"><Icon size={28}/></div><h3>{title}</h3><p>{children}</p>{action}</div>;}
export function PageHeading({title,subtitle,actions}:{title:string;subtitle:string;actions?:React.ReactNode}){return <div className="page-heading compact"><div><h1>{title}</h1><p>{subtitle}</p></div>{actions}</div>;}
