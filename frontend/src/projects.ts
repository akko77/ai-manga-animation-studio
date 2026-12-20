export type Project={
  id:string,name:string,description:string,path:string,library:string,kind:string,
  opened:number,available:boolean,cover:boolean,book:number,scene:number,shot:number
}
export type Report={counts:Record<string,number>,size:number,missing:string[],cached?:number}
export type Listing={items:Project[],parent:string,legacy:boolean}

export const projectId=new URLSearchParams(location.search).get('project')||''
export const apiRoot='/api/p/'+encodeURIComponent(projectId)+'/'
export const pref=(name:string)=>'studio.'+projectId+'.'+name
export const session={project:null as Project|null,leaving:false}
window.addEventListener('pageshow',event=>{
  session.leaving=false
  if(event.persisted)location.reload()
})
export function goProject(id=''){
  session.leaving=true
  location.assign(id?'/?project='+encodeURIComponent(id):'/')
}
export async function projects<T=Project>(path='',method='GET',body?:unknown):Promise<T>{
  const resp=await fetch('/api/projects'+path,{method,headers:{'Content-Type':'application/json','X-Studio':'1'},
    body:body===undefined?undefined:JSON.stringify(body)})
  const data=await resp.json()
  if(!resp.ok)throw new Error(typeof data.detail==='string'?data.detail:'请核对项目名称、路径及输入内容')
  return data
}
