export type PlannedPage={book:string,page:number}
export type Episode={id:string,number:number,revision:number,name:string,pages:PlannedPage[],scenes:string[]}
export const episodeTitle=(e:Episode)=>'第'+String(e.number).padStart(2,'0')+'集'+(e.name?' · '+e.name:'')
export const pageKey=(p:PlannedPage)=>p.book+':'+p.page

export function parsePages(text:string,total:number){
  const selected=new Set<number>()
  for(const token of text.trim().replace(/\s*[-–—~～至]\s*/g,'-').split(/[,，、\s]+/)){
    const match=token.match(/^(\d+)(?:-(\d+))?$/)
    if(!match)throw new Error('请填写页码或范围，如 2-5，8，12')
    const start=Number(match[1]),end=Number(match[2]??match[1])
    if(start<1||end<start||end>total)throw new Error('请按从小到大的顺序填写 1 到 '+total+' 内的页码')
    for(let i=start;i<=end;i++)selected.add(i)
  }
  return [...selected]
}
