import {heading,reference,type Profile,type Names,type Cast} from './generation'
import {number} from './format'

type Shot={sid:string,n:number,frame:string,region:string,version:{id:string,number:number,text:string}}
type FileInfo={key:string,name:string,label:string,url:string,audio:boolean,missing:boolean,enabled:boolean,
  uses:{sid:string,purpose:string}[]}
export type Source={batch:string,stamp:string,name:string,seconds:number|null,profile:Profile,aliases:Names,
  people:Cast,sceneRoles?:Names,files:FileInfo[],shots:Shot[],alerts:{sid:string,text:string}[]}
export type Choice={key:string,label:string,enabled:boolean,description:string}
export type Review={batch:string,stamp:string,files:Choice[],common:string,ending:string,manual:boolean,text:string}
export type Snapshot={source:Source,review:Review}

export function initial(source:Source):Review{
  const files=source.files.map(f=>{
    const uses=new Map<string,string[]>()
    for(const {sid,purpose} of f.uses){
      if(!purpose)continue
      if(!uses.has(purpose))uses.set(purpose,[])
      uses.get(purpose)!.push(number(source.shots.findIndex(s=>s.sid===sid)))
    }
    const description=Array.from(uses,([purpose,ids])=>{
      const scope=ids.length===source.shots.length?'':'（本批第 '+ids.join('、')+' 镜）'
      return '是'+purpose+scope
    }).join('；')
    return {key:f.key,label:f.label,enabled:f.enabled,description}
  })
  return {batch:source.batch,stamp:source.stamp,files,common:'',ending:'',manual:false,text:''}
}

export function assemble(source:Source,review:Review,historical=false){
  const rule=source.profile.body
  const meta=new Map(source.files.map(f=>[f.key,f]))
  const warnings:string[]=[],lines:string[]=[]
  const refs=new Map<string,string>(),labels=new Map<string,number>()
  let images=0,audio=0
  const files=review.files.map((choice,i)=>{
    const file=meta.get(choice.key)!
    const label=choice.label.trim()||file.name
    let tag=''
    if(choice.enabled){
      tag=reference(rule.pattern,label,refs.size+1)
      refs.set(choice.key,tag)
      if(file.audio)audio++
      else images++
      if(file.missing)warnings.push('附件 '+(i+1)+' 缺失 · '+file.name)
      if(labels.has(tag))warnings.push('附件 '+labels.get(tag)+' 和 '+(i+1)+' 的引用相同 · '+tag)
      else labels.set(tag,i+1)
      if(choice.description.trim())lines.push(tag+' '+choice.description)
    }
    return {file,choice,tag}
  })
  for(const {sid,text} of source.alerts){
    warnings.push('镜头 '+number(source.shots.find(s=>s.sid===sid)!.n-1)+' · '+text)
  }
  const shots=source.shots.map(s=>{
    const tag=refs.get(s.frame)||''
    if(s.frame&&!tag)warnings.push('镜头 '+number(s.n-1)+' 未使用主图')
    const body=s.version.text
    const suffix=review.ending&&!body.trimEnd().endsWith(review.ending.trim())?review.ending:''
    return heading(tag,s.region)+'\n'+body+suffix
  })
  const auto=[lines.join('\n'),review.common,...shots].filter(Boolean).join('\n\n')
  const text=historical||review.manual?review.text:auto
  const counts={images,audio,seconds:source.seconds,chars:Array.from(text).length}
  const names={images:'图片',audio:'音频',seconds:'秒数',chars:'字数'}
  const meters=(Object.keys(counts) as (keyof typeof counts)[]).map(k=>{
    const value=counts[k],limit=rule[k]
    const over=value!==null&&limit!==null&&value>limit
    if(over)warnings.push(names[k]+'超出上限 '+(value-limit))
    return {name:names[k],value,limit,over}
  })
  return {files,meters,text,warnings}
}
