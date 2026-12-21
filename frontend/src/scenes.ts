type Source={label:string,title:string,pages:number[]}
export type SceneInfo={id:string,title:string,name:string,defaultName:string,prefix:string,sources:Source[]}
const normalize=(s:string)=>s.normalize('NFKC').toLowerCase()
const compact=(s:string)=>normalize(s).replace(/[\s_·-]/g,'')
export function searchScenes(scenes:SceneInfo[],query:string){
  const tokens=normalize(query.trim()).split(/\s+/)
  return scenes.filter(s=>{
    const text=compact([s.title,s.defaultName,...s.sources.map(r=>r.title)].join(' '))
    const refs=s.sources.filter(r=>tokens.every(t=>{
      const volume=t.match(/^(?:第)?(\d+(?:\.\d+)?)卷$/)||t.match(/^(?:vol\.?|卷)(\d+(?:\.\d+)?)$/)
      if(volume)return Number(r.label.match(/^第([\d.]+)卷(?:_|$)/)?.[1])===Number(volume[1])
      const page=t.match(/^(?:p\.?|第)?(\d+)页?$/)
      if(page)return r.pages.includes(Number(page[1]))||(/^\d+$/.test(t)&&compact(s.name).includes(t))
      return text.includes(compact(t))
    }))
    return refs.length>0||(!s.sources.length&&tokens.every(t=>text.includes(compact(t))))
  })
}
