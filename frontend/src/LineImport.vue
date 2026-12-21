<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {request} from './layout'

const emit=defineEmits<{close:[],done:[id:string,count:number]}>()
const dialog=ref<HTMLDialogElement>(),error=ref(''),busy=ref(false)
const script=ref({name:'粘贴台本',raw:'',first:'中文',second:'日语',useSecond:true,paired:true})
type Preview={first:number,last:number,line:{kind:string,speaker:string,emotion:string,text:string,language:string,translations:{text:string}[]}}
const rows=ref<Preview[]>([])
const pending=computed(()=>rows.value.filter(r=>r.line.kind==='待整理').length)
function close(){
  if(!busy.value&&(!script.value.raw||confirm('放弃本次导入？')))emit('close')
}
async function read(el:HTMLInputElement){
  const file=el.files?.[0]
  el.value=''
  if(!file||script.value.raw&&!confirm('用文件替换目前的导入文本？'))return
  busy.value=true
  try{
    const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer())
    script.value={...script.value,raw,name:file.name}
    error.value=''
  }catch{error.value='无法读取，请选择 UTF-8 文本文件'}
  finally{busy.value=false}
}
async function submit(){
  busy.value=true;error.value=''
  try{
    if(!rows.value.length)rows.value=await request('lines/preview','POST',script.value)
    else{
      const data=await request('lines/import','POST',script.value)
      emit('done',data.id,data.count)
    }
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
onMounted(()=>dialog.value?.showModal())
</script>
<template>
<dialog ref="dialog" aria-label="导入台本" @cancel.stop.prevent="close">
  <div class="row"><h2>导入台本</h2><i/><button :disabled="busy" @click="close">取消导入</button></div>
  <fieldset :disabled="busy">
    <template v-if="!rows.length">
      <p>粘贴文字或选择 UTF-8 文本文件。每句以「角色：台词」开头，支持「角色[情绪]：台词」。</p>
      <input type="file" accept=".txt,text/plain" aria-label="台本文件" @change="read($event.target as HTMLInputElement)">
      <textarea v-model="script.raw" aria-label="台本原文" rows="10" maxlength="1000000" placeholder="角色甲：明天见。&#10;また明日。&#10;&#10;角色乙[高兴]：好！&#10;> うん！"></textarea>
      <div class="row">
        <label>首行语言<input v-model="script.first" maxlength="40"></label>
        <label>次行语言<input v-model="script.second" maxlength="40"></label>
        <label>演出文本<select v-model="script.useSecond">
          <option :value="true">优先次行</option><option :value="false">使用首行</option>
        </select></label>
      </div>
      <label class="row"><input type="checkbox" v-model="script.paired">将普通对白后的无角色行作为第二语言</label>
      <small>以 &gt; 开头的下一行始终作为第二语言。未识别行会进入「待整理」。请在预览中核对分句。</small>
    </template>
    <template v-else>
      <p>{{script.name}} · {{rows.length}} 句 · {{pending}} 条待整理</p>
      <small>按原顺序追加，保留原稿，不自动绑定角色、漫画页或镜头。重复导入会新增一份。</small>
      <ol><li v-for="r in rows" :key="r.first">
        <small>原稿 {{r.first}}{{r.last===r.first?'':'–'+r.last}} 行</small>
        <b>{{r.line.speaker||r.line.kind}} {{r.line.emotion}}</b>
        <p>{{r.line.language}}　{{r.line.text}}</p>
        <small v-for="t in r.line.translations">{{t.text}}</small>
      </li></ol>
    </template>
    <p role="alert" v-if="error">{{error}}</p>
    <div class="row">
      <button v-if="rows.length" @click="rows=[]">返回调整</button><i/>
      <button class="solid" :disabled="!script.raw.trim()" @click="submit">{{rows.length?'确认导入':'预览分句'}}</button>
    </div>
  </fieldset>
</dialog>
</template>
<style scoped>
dialog{width:min(760px,94vw)}
fieldset{display:grid;gap:12px;border:0;padding:14px 0 0;margin:0;min-width:0}
label:not(.row){flex:1;min-width:0}
ol{list-style:none;padding:0;max-height:50vh;overflow:auto;margin:0}
li{padding:10px;background:#f3f6f5;margin:6px 0;border-radius:6px}
li b{margin-left:12px}
</style>
