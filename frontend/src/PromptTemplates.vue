<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref} from 'vue'
import {request} from './layout'

export type Kind='镜头正文'|'通用段'|'每镜结尾'
export type Template={id:string,revision:number,name:string,text:string,kind:Kind}
const props=defineProps<{values?:Record<string,string>,kind?:Kind,selected?:string}>()
const items=defineModel<Template[]>('items')
const emit=defineEmits<{close:[],insert:[text:string],choose:[item:Template]}>()
const presets=[
  {name:'客观描述',text:'镜头 {{镜号}}｜{{画面人物}}\n景别与构图：\n动作：{{演出备注}}\n{{台词}}'},
  {name:'主动创作',text:'镜头 {{镜号}}｜{{画面人物}}\n承接上一镜：\n动作与情绪：{{演出备注}}\n运镜与节奏：\n{{台词}}\n衔接下一镜：'},
  {name:'通用结尾',text:'无字幕，无文字，无漫画气泡及拟声字，无配乐。'}
].map<Template>(t=>({...t,id:'',revision:0,kind:t.name==='通用结尾'?'每镜结尾':'镜头正文'}))
const blank=():Template=>({name:'',text:'',id:'',revision:0,kind:props.kind??'镜头正文'})
const draft=ref(blank()),initial=ref(''),busy=ref(false),error=ref('')
const dialog=ref<HTMLDialogElement>(),area=ref<HTMLTextAreaElement>()
const dirty=computed(()=>!!initial.value&&JSON.stringify(draft.value)!==initial.value)
const fields=computed(()=>draft.value.kind==='镜头正文'?props.values:undefined)
const result=computed(()=>draft.value.text.replace(/\{\{([^{}]+)\}\}/g,(original,key)=>
  fields.value&&Object.hasOwn(fields.value,key)?fields.value[key]:original))
function duplicate(){
  draft.value={...draft.value,id:'',revision:0,name:draft.value.name.slice(0,95)+' 副本'}
}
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
      items.value=items.value!.filter(i=>i.id!==t.id)
      initial.value='';edit(blank())
    }else{
      const {revision,...body}=t
      const item=await request('prompt-templates','POST',{...body,expected:revision})
      items.value=[item,...items.value!.filter(i=>i.id!==item.id)]
      initial.value='';edit(item)
    }
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
function prevent(e:BeforeUnloadEvent){if(dirty.value||busy.value)e.preventDefault()}
onMounted(async()=>{
  dialog.value?.showModal()
  window.addEventListener('beforeunload',prevent)
  busy.value=true
  try{
    const list:Template[]=items.value??await request('prompt-templates')
    items.value=list
    edit(list.find(t=>t.id===props.selected)??list.find(t=>t.kind===(props.kind??'镜头正文'))??
      (props.kind?blank():presets[0]))
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
</script>
<template>
<dialog ref="dialog" aria-label="Prompt 模板" @cancel.stop.prevent="guard()&&emit('close')">
  <div class="row"><h2>Prompt 模板</h2><i/><button :disabled="busy" @click="guard()&&emit('close')">关闭模板</button></div>
  <div role="alert" v-if="error">{{error}}</div>
  <fieldset v-if="items" :disabled="busy">
    <nav>
      <button @click="edit(blank())">＋ 新建模板</button>
      <b>项目模板</b>
      <small v-if="!items.length">可保存常用的画风、帧数约束和镜头结尾。</small>
      <button v-for="t in items" :key="t.id" :aria-label="t.name" :class="{current:draft.id===t.id}" @click="edit(t)">
        <small>{{t.kind}}</small><br>{{t.name}}
      </button>
      <b>内置示例</b>
      <button v-for="t in presets" :key="t.name" @click="edit(t)">{{t.name}}</button>
    </nav>
    <section>
      <div class="row">
        <label style="flex:1">模板名称<input v-model="draft.name" maxlength="100" placeholder="如画风锚定"></label>
        <label>模板类型<select v-model="draft.kind"><option>镜头正文</option><option>通用段</option><option>每镜结尾</option></select></label>
      </div>
      <div v-if="fields" class="row"><button v-for="(_,k) in fields" :key="k" @click="insertTag(k)">＋ {{k}}</button></div>
      <textarea ref="area" aria-label="模板正文" v-model="draft.text" rows="7" maxlength="200000"></textarea>
      <div class="row">
        <button v-if="draft.id" class="danger" @click="save(true)">删除模板</button>
        <button v-if="draft.id" @click="duplicate">复制模板</button><i/>
        <button :disabled="!draft.text.trim()||!draft.name.trim()||!!draft.id&&!dirty" @click="save()">{{draft.id?'保存模板修改':'保存为项目模板'}}</button>
      </div>
      <b>{{fields?'本镜预览':'文本预览'}}</b>
      <pre>{{result||'暂无文字'}}</pre>
      <small>{{draft.kind==='镜头正文'?'在单镜编辑时可替换镜头字段。':'组装时按原文带入，不替换镜头字段。'}}模板更新不回写已有稿件和快照。</small>
      <button v-if="values" class="solid" :disabled="!result.trim()" @click="insert">插入到光标处</button>
      <button v-if="kind&&draft.kind===kind" class="solid" :disabled="!draft.id||dirty" @click="emit('choose',draft)">选用此模板</button>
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
