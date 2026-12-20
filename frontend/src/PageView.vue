<script setup lang="ts">
import {ref,nextTick,watch} from 'vue'
const props=defineProps<{side:string,src:string,page:number,total:number,min:number,locked?:boolean}>()
const emit=defineEmits<{go:[n:number],ready:[ok:boolean]}>()
const frame=ref<HTMLDivElement>(),image=ref<HTMLImageElement>(),zoom=ref(1),jump=ref(props.page||props.min)
const status=ref('读取中…')
let drag:{x:number,y:number,left:number,top:number}|undefined
async function loaded(event:Event){
  const el=event.target as HTMLImageElement
  try{
    await el.decode()
    if(el!==image.value)return
    status.value=''
    emit('ready',true)
  }catch{
    if(el===image.value)failed()
  }
}
function failed(){
  status.value='页面不可用，请检查本机原件'
  emit('ready',false)
}

function go(){
  if(Number.isInteger(jump.value)&&jump.value>=props.min&&jump.value<=props.total)emit('go',jump.value)
  else jump.value=props.page||props.min
}
function locate(){
  const el=frame.value!
  const ratio=(offset:number,max:number)=>max>0?Math.max(0,Math.min(1,offset/max)):.5
  return {zoom:zoom.value,x:ratio(el.scrollLeft,el.scrollWidth-el.clientWidth),
    y:ratio(el.scrollTop,el.scrollHeight-el.clientHeight)}
}
async function restore(view:{zoom:number,x:number,y:number}){
  zoom.value=view.zoom
  await nextTick()
  const el=frame.value
  if(el)el.scrollTo((el.scrollWidth-el.clientWidth)*view.x,(el.scrollHeight-el.clientHeight)*view.y)
}
function scale(value:number){
  const el=frame.value!
  const factor=value/zoom.value
  const center=(offset:number,size:number)=>value===1?.5:((offset+size/2)*factor-size/2)/(size*(value-1))
  restore({zoom:value,x:center(el.scrollLeft,el.clientWidth),y:center(el.scrollTop,el.clientHeight)})
}
function start(e:PointerEvent){
  if(zoom.value===1||e.button!==0)return
  const el=frame.value!
  el.setPointerCapture(e.pointerId)
  drag={x:e.clientX,y:e.clientY,left:el.scrollLeft,top:el.scrollTop}
}
function move(e:PointerEvent){
  if(drag)frame.value!.scrollTo(drag.left+drag.x-e.clientX,drag.top+drag.y-e.clientY)
}
watch(()=>props.src,()=>{
  jump.value=props.page||props.min
  status.value='读取中…'
  emit('ready',false)
  zoom.value=1
})
defineExpose({locate,restore})
</script>
<template>
<section :aria-label="side" class="page-view">
  <div class="row title"><strong>{{side}}</strong><slot/></div>
  <div class="frame" :class="{pan:zoom>1}" ref="frame" @pointerdown="start" @pointermove="move"
       @lostpointercapture="drag=undefined">
    <div :style="{width:zoom*100+'%',height:zoom*100+'%'}">
      <img v-if="src" ref="image" :key="src" :src="src" :alt="side+'第 '+page+' 页'" draggable="false"
        @load="loaded" @error="failed">
      <slot v-if="!src" name="empty"/>
      <span v-else-if="status">{{status}}</span>
    </div>
  </div>
  <div v-if="src" class="row controls">
    <button :disabled="locked||page<=min" :aria-label="side+'上一页'" @click="emit('go',page-1)">‹</button>
    <input type="number" :aria-label="side+'页码'" :min="min" :max="total" v-model.number="jump"
      :disabled="locked||!total" @keydown.enter="go">
    <small>/ {{total||'—'}}</small>
    <button :disabled="locked||!total" @click="go">跳页</button>
    <button :disabled="locked||page>=total||!page" :aria-label="side+'下一页'" @click="emit('go',page+1)">›</button>
    <i/>
    <button :disabled="zoom<=1" :aria-label="side+'缩小'" @click="scale(Math.max(1,zoom-.5))">−</button>
    <button :disabled="!src" title="适应整页" @click="scale(1)">{{Math.round(zoom*100)}}%</button>
    <button :disabled="!src||zoom>=6" :aria-label="side+'放大'" @click="scale(Math.min(6,zoom+.5))">＋</button>
  </div>
</section>
</template>
<style scoped>
.page-view{min-width:0;min-height:0;display:grid;grid-template-rows:auto minmax(0,1fr) auto;background:white;border-radius:10px;overflow:hidden}
.row{gap:6px;padding:8px 12px}
.title{min-height:54px;flex-wrap:nowrap}
.frame{overflow:auto;background:#dce2de;scrollbar-color:#8c9f99 transparent}
.frame>div{position:relative;display:grid;place-items:center}
img{position:absolute;inset:0;height:100%;object-fit:contain;user-select:none}
span{z-index:1;padding:8px;background:#f5f7f5;border-radius:6px;color:#47655d}
.pan{cursor:grab;touch-action:none}.pan:active{cursor:grabbing}
.controls button,input{padding:4px 10px}
input{width:72px}
@media(max-width:490px){.row{gap:3px;padding:6px}.controls button,input{padding:4px 6px}input{width:58px}}
</style>
