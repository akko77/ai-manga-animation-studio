<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {request} from './layout'

export type Template={id:string,revision:number,name:string,text:string}
const props=defineProps<{items:Template[],values:Record<string,string>}>()
const emit=defineEmits<{close:[],insert:[text:string],saved:[item:Template],removed:[id:string]}>()
const presets=[
  {name:'客观描述',text:'镜头 {{镜号}}｜{{画面人物}}\n景别与构图：\n动作：{{演出备注}}\n{{台词}}'},
  {name:'主动创作',text:'镜头 {{镜号}}｜{{画面人物}}\n承接上一镜：\n动作与情绪：{{演出备注}}\n运镜与节奏：\n{{台词}}\n衔接下一镜：'},
  {name:'通用结尾',text:'无字幕，无文字，无漫画气泡及拟声字，无配乐。'}
].map(t=>({...t,id:'',revision:0}))
const blank=()=>({name:'',text:'',id:'',revision:0})
const draft=ref(blank()),initial=ref(''),busy=ref(false),error=ref('')
const dialog=ref<HTMLDialogElement>(),area=ref<HTMLTextAreaElement>()
const dirty=computed(()=>JSON.stringify(draft.value)!==initial.value)
const result=computed(()=>draft.value.text.replace(/\{\{([^{}]+)\}\}/g,(original,key)=>
  Object.hasOwn(props.values,key)?props.values[key]:original))
function guard(){return !busy.value&&(!dirty.value||confirm('放弃未保存的模板修改？'))}
function insert(){
  if(!dirty.value||confirm('仅插入本次预览，模板修改不保存。继续吗？'))emit('insert',result.value)
}
function edit(t:Template){
  if(initial.value&&!guard())return
  draft.value={...t}
  initial.value=JSON.stringify(draft.value)
  error.value=''
}
function insertTag(key:string){
  const el=area.value!
  el.setRangeText('{{'+key+'}}',el.selectionStart,el.selectionEnd,'end')
  draft.value.text=el.value;el.focus()
}
async function save(remove=false){
  const t=draft.value
  if(remove&&!confirm('删除此模板？已插入的文字和保存的版本会保留。'))return
  busy.value=true;error.value=''
  try{
    if(remove){
      await request('prompt-templates/'+t.id+'?expected='+t.revision,'DELETE')
      emit('removed',t.id);initial.value='';edit(blank())
    }else{
      const {revision,...body}=t
      const item=await request('prompt-templates','POST',{...body,expected:revision})
      emit('saved',item);initial.value='';edit(item)
    }
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
function prevent(e:BeforeUnloadEvent){if(dirty.value||busy.value)e.preventDefault()}
onMounted(()=>{
  edit(props.items[0]??presets[0])
  dialog.value?.showModal()
  window.addEventListener('beforeunload',prevent)
})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
</script>
<template>
<dialog ref="dialog" aria-label="Prompt 模板" @cancel.stop.prevent="guard()&&emit('close')">
  <div class="row"><h2>Prompt 模板</h2><i/><button :disabled="busy" @click="guard()&&emit('close')">关闭模板</button></div>
  <fieldset :disabled="busy">
    <nav>
      <button @click="edit(blank())">＋ 新建模板</button>
      <b>项目模板</b>
      <small v-if="!items.length">可保存常用的画风、帧数约束和镜头结尾。</small>
      <button v-for="t in items" :key="t.id" :class="{current:draft.id===t.id}" @click="edit(t)">{{t.name}}</button>
      <b>内置示例</b>
      <button v-for="t in presets" :key="t.name" @click="edit(t)">{{t.name}}</button>
    </nav>
    <section>
      <label>模板名称<input v-model="draft.name" maxlength="100" placeholder="如画风锚定"></label>
      <div class="row"><button v-for="(_,k) in values" :key="k" @click="insertTag(k)">＋ {{k}}</button></div>
      <textarea ref="area" aria-label="模板正文" v-model="draft.text" rows="7" maxlength="200000"></textarea>
      <div class="row">
        <button v-if="draft.id" class="danger" @click="save(true)">删除模板</button><i/>
        <button :disabled="!draft.text.trim()||!draft.name.trim()||!!draft.id&&!dirty" @click="save()">{{draft.id?'保存模板修改':'保存为项目模板'}}</button>
      </div>
      <div role="alert" v-if="error">{{error}}</div>
      <b>本镜预览</b>
      <pre>{{result||'暂无文字'}}</pre>
      <small>缺少的字段留空。插入后文字独立，模板更新不回写已有稿件。</small>
      <button class="solid" :disabled="!result.trim()" @click="insert">插入到光标处</button>
    </section>
  </fieldset>
</dialog>
</template>
<style scoped>
dialog{width:min(840px,95vw)}
fieldset{display:grid;grid-template-columns:26% 1fr;gap:20px;border:0;margin:16px 0 0;min-width:0;padding:0}
nav,section{display:flex;flex-direction:column;min-width:0;gap:10px;max-height:72vh;overflow:auto}
nav button{text-align:left;overflow-wrap:anywhere}
nav b{margin-top:8px}
section .row button{padding:4px 8px;font-size:13px}
pre{margin:0;padding:12px;background:#eef4f1;font:inherit;white-space:pre-wrap;overflow-wrap:anywhere}
textarea{resize:vertical;min-height:100px}
@media(max-width:630px){fieldset{grid-template-columns:1fr}nav{max-height:18vh}}
</style>
