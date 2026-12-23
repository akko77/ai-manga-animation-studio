import {apiRoot} from './projects'
export type Group = {id:string, name:string, note:string, locked:boolean}
export type Shot = {id:string, groupId:string|null}
export type Focus = {mode:'cover'|'contain',x:number,y:number}
export type Box = {id:string,x:number,y:number,r:number,b:number}
export type Card = {id:string, title?:string, page:number, source:string, region:string,
  book?:string,pageKey?:string,crop?:string,panel?:Box,
  sourceLinkId:string, focusRevision:number, focus:Focus}
export type Layout = {shots:Shot[],groups:Group[]}
export type Scene = Layout & {cards:Card[],layoutRevision:number,undoId:string|null,
  snapshots:{id:number,revision:number,created:string,shots:Shot[]}[]}

export {number} from './format'
export function copy(scene:Scene):Layout {
  return {shots:scene.shots.map(s=>({...s})),groups:scene.groups.map(g=>({...g}))}
}
export function isContinuous(layout:Layout){
  return layout.groups.every(g=>{
    const indices=layout.shots.flatMap((s,i)=>s.groupId===g.id?[i]:[])
    return !indices.length || indices.at(-1)!-indices[0]+1===indices.length
  })
}
export function rangeOf(layout:Layout,id:string) {
  const positions=layout.shots.flatMap((s,i)=>s.groupId===id?[i]:[])
  return [positions[0],positions.at(-1)!]
}
export function makeGroup(name:string):Group{
  return {id:crypto.randomUUID(),name,locked:false,note:''}
}
export function merge(layout:Layout,left:string,right:string){
  const a=layout.groups.find(g=>g.id===left)!
  const b=layout.groups.find(g=>g.id===right)!
  a.note=[a.note,b.note].filter(Boolean).join('\n')
  layout.shots.forEach(s=>{if(s.groupId===right)s.groupId=left})
}
// Target is the final position, after removing the moved shot.
export function movement(scene:Scene,source:number,target:number){
  const dest=scene.shots[target].groupId
  const layout=copy(scene)
  const [shot]=layout.shots.splice(source,1)
  layout.shots.splice(target,0,shot)
  const left=layout.shots[target-1]?.groupId
  const right=layout.shots[target+1]?.groupId
  const options=[...new Set([dest,left,right,null])].filter(id=>id!==undefined &&
    (left!==right || left==null || id===left))
  return {layout,shot,options}
}
export async function request(path:string,method='GET',body?:unknown) {
  const headers=new Headers({'X-Studio':'1'})
  if(!(body instanceof FormData))headers.set('Content-Type','application/json')
  const resp=await fetch(apiRoot+path,{method,headers,
    body:body instanceof FormData?body:JSON.stringify(body)})
  const result=await resp.json()
  if(!resp.ok) {
    const d=result.detail
    throw new Error(typeof d==='string'?d:d?.message??'请求失败，请检查页面范围或重新加载')
  }
  return result
}
