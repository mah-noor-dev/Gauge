let csrf='';
export async function api(path:string, options:RequestInit={}):Promise<any>{
  const headers=new Headers(options.headers);
  if(options.body && !(options.body instanceof FormData))headers.set('Content-Type','application/json');
  if(options.method && !['GET','HEAD'].includes(options.method))headers.set('X-CSRF-Token',csrf);
  let response:Response;
  try{response=await fetch('/api/v1'+path,{...options,headers,credentials:'include',signal:options.signal||AbortSignal.timeout(20000)});}
  catch{throw new Error('Cannot reach the Gauge API. Check that the backend and PostgreSQL are running.');}
  const data=await response.json().catch(()=>({detail:'The server returned an unreadable response.'}));
  if(!response.ok){const d=data.detail;const error:any=new Error(typeof d==='string'?d:Array.isArray(d)?d.map((x:any)=>`${x.loc?.slice(1).join('.')}: ${x.msg}`).join(' · '):d?.message?[d.message,...(d.reasons||[])].join(' · '):'Request could not be completed.');error.status=response.status;error.reasons=d?.reasons||[];throw error;}
  if(data.csrf_token)csrf=data.csrf_token;
  return data;
}
export function downloadJson(value:any,name:string){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
