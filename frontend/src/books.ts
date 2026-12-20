import {request} from './layout'

export type Book={id:string,title:string,pages:number,kind:string}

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
  const response=await fetch('/api/books?reference='+reference,{method:'POST',headers:{'X-Studio':'1'},body:form})
  const result=await response.json()
  if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'导入失败，请检查格式或文件数量')
  return result
}
