import type {Track,Version} from './PromptDesk.vue'
import {number} from './format'

export type Rules={platform:string,model:string,pattern:string,images:number|null,audio:number|null,seconds:number|null,chars:number|null}
export type Profile={id:string,revision:number,body:Rules}
export type Names=Record<string,string>
export type Plan={profile:string,name:string,seconds:number|null,shots:string[],aliases:Names,labels:Names,picks:Record<string,Names>,
  media:Record<string,{look?:boolean,voice?:boolean}>}
export type Batch={id:string,revision:number,serial:number,body:Plan}
export type Participant={name:string,visible:boolean,speaks:boolean,off:boolean}
export type Cast=Record<string,Record<string,Participant>>
export type Plans={layout:number,profiles:Profile[],batches:Batch[],people:Cast,sceneRoles:Names}

export const ruleName=(p:Profile)=>p.body.platform+' / '+p.body.model
export const versionName=(v:Version)=>'V'+number(v.number-1)+(v.name?' · '+v.name:'')
export const batchName=(b:Batch)=>b.body.name||'批次 '+number(b.serial-1)

export {heading,reference} from './format'

export function suggested(people:Cast,order:string[],batches:Batch[],scene:Names){
  const ids=new Set([...order.flatMap(sid=>Object.keys(people[sid])),...Object.keys(scene)])
  const result:Names={},used=new Set<string>()
  for(const b of batches){
    for(const [id,alias] of Object.entries(b.body.aliases)){
      if(ids.has(id)&&!result[id]&&!used.has(alias)){
        result[id]=alias
        used.add(alias)
      }
    }
  }
  let n=1
  for(const id of ids){
    if(result[id])continue
    while(used.has('角色'+n))n++
    result[id]='角色'+n++
  }
  return result
}

export function modelPick(t:Track,model:string){
  const key=Object.hasOwn(t.picks,model)?model:Object.keys(t.picks).find(k=>k.toLowerCase()===model.toLowerCase())
  return key?t.picks[key]:t.picks['']
}
