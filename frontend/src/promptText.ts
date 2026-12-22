// Titles only delimit paragraphs. Their numbers and references never identify a shot.
const heading=/^[ \t]*(?:#{1,6}[ \t]*)?(?:\*\*|__)?镜头[ \t]*[0-9０-９]*(?:[.．][0-9０-９]+)?[ \t]*[｜|][ \t]*(?:[（(][^）)\n]*[）)]|[^\n]*?为关键帧)?(?:\*\*|__)?[ \t]*/gm

export function splitPrompts(raw:string){
  const text=raw.replace(/\r\n?/g,'\n').trim()
  const titles=[...text.matchAll(heading)]
  const clean=(s:string)=>s.trim().replace(/(?:\n|^)---\s*$/,'').trimEnd()
  if(!titles.length)return {prefix:'',parts:text?text.split(/^[ \t]*---[ \t]*$/m).map(s=>s.trim()):[]}
  return {
    prefix:clean(text.slice(0,titles[0].index)),
    parts:titles.map((t,i)=>clean(text.slice(t.index!+t[0].length,titles[i+1]?.index)))
  }
}
