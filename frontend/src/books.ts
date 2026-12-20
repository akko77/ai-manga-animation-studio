import {apiRoot} from './projects'
import {request} from './layout'

export type Book={id:string,title:string,pages:number,kind:string,revision:number,external:boolean,
  volume:string,chapter:string,language:string,edition:string,tags:string,direction:''|'ltr'|'rtl'}

export const description=(b:Book)=>[
  /^\d+$/.test(b.volume)?'第'+b.volume+'卷':b.volume,
  /^\d+$/.test(b.chapter)?'第'+b.chapter+'话':b.chapter,b.edition,b.language
].filter(Boolean).join(' · ')

export function pickBook(directory:boolean,target='',expected=0){
  return request('books/pick?directory='+directory+'&target='+encodeURIComponent(target)+'&expected='+expected,'POST')
}

export function takeFiles(el:HTMLInputElement){
  const files=Array.from(el.files??[])
  el.value=''
  return el.hasAttribute('webkitdirectory')
    ?files.filter(f=>/\.(png|jpe?g|bmp|webp)$/i.test(f.name)):files
}

export async function importBook(source:string|File[],reference=false):Promise<{id:string,reused:boolean}>{
  if(typeof source==='string'){
    return request('books/local?name='+encodeURIComponent(source)+'&reference='+reference,'POST')
  }
  if(!source.length)throw new Error('未选到支持的图片')
  if(source.length>1&&source.some(f=>/\.(pdf|mobi)$/i.test(f.name))){
    throw new Error('一次请选择一份 PDF、MOBI 或一批图片')
  }
  const form=new FormData()
  for(const file of source)form.append('files',file,file.webkitRelativePath||file.name)
  const response=await fetch(apiRoot+'books?reference='+reference,{method:'POST',headers:{'X-Studio':'1'},body:form})
  const result=await response.json()
  if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'导入失败，请检查格式或文件数量')
  return result
}
