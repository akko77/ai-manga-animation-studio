export const number = (n:number)=>String(n+1).padStart(2,'0')

export function heading(ref:string,region:string){
  const part=/^(全图|第\s*\d+\s*格)$/.test(region)?'':region
  return ref?'镜头｜（'+ref+' '+part+'为关键帧）':'镜头｜'
}

export function reference(pattern:string,name:string,index:number){
  const label=name.trim().replace(/^\[([\s\S]*)\]$/,'$1')
  return pattern.replace(/\{文件名\}|\{序号\}/g,key=>key==='{序号}'?String(index):label)
}
