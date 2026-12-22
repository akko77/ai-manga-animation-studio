<script setup lang="ts">
import {computed,nextTick,onMounted,ref} from 'vue'
import {number,request,type Scene,type Card} from './layout'
import {apiRoot} from './projects'
import Still from './Still.vue'
import {splitPrompts} from './promptText'
import type {Track} from './PromptDesk.vue'

const props=defineProps<{scene:string,layout:Scene,index:number,paste:boolean,busy:boolean,
  cards:Map<string,Card>,tracks:Record<string,Track>}>()
const emit=defineEmits<{updated:[tracks:Record<string,Track>],refresh:[],close:[],edit:[i:number,id:string],
  preview:[url:string],original:[id:string]}>()
const pasting=ref(props.paste),area=ref<HTMLTextAreaElement>(),list=ref<HTMLElement>()
const start=ref(props.index),scope=ref('连续'),checked=ref<number[]>([])
const raw=ref(''),notice=ref(''),error=ref(''),working=ref(false)
const chosen=ref<Record<string,string>>({}),changes=ref<Record<string,string>>({})
const saving=ref(new Map<string,Promise<void>>()),failures=ref<Record<string,string>>({})
const busy=computed(()=>props.busy||working.value)
const unsaved=computed(()=>busy.value||saving.value.size>0||!!raw.value||!!Object.keys(changes.value).length)
const url='scenes/'+props.scene+'/prompts'
const parsed=computed(()=>splitPrompts(raw.value))
const parts=computed(()=>parsed.value.parts)
const shots=computed(()=>props.layout.shots.map((s,i)=>{
  const track=props.tracks[s.id]
  const versions=track.versions.filter(v=>!v.archived)
  const version=versions.find(v=>v.id===chosen.value[s.id])??versions.find(v=>v.id===track.picks[''])??versions[0]
  return {...s,i,track,versions,version,text:changes.value[s.id]??version?.text??''}
}))
type Row=typeof shots.value[number]
const group=computed(()=>shots.value[start.value].groupId)
const targets=computed(()=>{
  if(scope.value==='连续')return shots.value.slice(start.value,start.value+parts.value.length)
  if(scope.value==='本组')return shots.value.filter(s=>s.groupId===group.value)
  if(scope.value==='自选')return shots.value.filter(s=>checked.value.includes(s.i))
  return shots.value
})
const problem=computed(()=>{
  if(!parts.value.length)return '请粘贴分镜稿'
  if(raw.value.length>1000000)return '原稿超过 100 万字符，请分次导入'
  const bad=parts.value.findIndex(t=>!t||t.length>200000)
  if(bad>=0)return '第 '+(bad+1)+' 段'+(parts.value[bad]?'超过 20 万字符':'没有正文')+'，请检查原稿'
  if(targets.value.length!==parts.value.length)return '段数与镜头数不符，请调整范围或原稿'
  return ''
})
const subset=ref<number[]>([])
const visible=computed(()=>subset.value.length?shots.value.filter(s=>subset.value.includes(s.i)):shots.value)
const complete=computed(()=>visible.value.every(s=>s.text.trim()))
const canPick=computed(()=>visible.value.some(s=>s.version?.id!==s.track.picks['']||s.id in changes.value))
async function canLeave(){
  if(busy.value)return false
  await Promise.all(saving.value.values())
  return !unsaved.value||confirm('放弃尚未保存的输入？')
}
function resume(i:number,id?:string){
  if(id)chosen.value[shots.value[i].id]=id
  if(!subset.value.includes(i))subset.value=[]
  notice.value=''
  nextTick(()=>list.value?.querySelectorAll('section')[visible.value.findIndex(s=>s.i===i)]?.scrollIntoView({block:'nearest'}))
}
defineExpose({canLeave,unsaved,resume,showPaste})
async function showPaste(from?:number){
  if(!await canLeave())return
  if(from!==undefined){start.value=from;scope.value='连续'}
  changes.value={};failures.value={}
  pasting.value=true
  notice.value=error.value=''
  nextTick(()=>area.value?.focus())
}
function selectScope(next:string){
  if(next==='自选')checked.value=targets.value.map(s=>s.i)
  scope.value=next
}
async function showList(){
  if(!await canLeave())return
  raw.value=error.value=''
  pasting.value=false
  if(!subset.value.length)resume(start.value)
}
async function edit(s:Row){
  if(!await canLeave())return
  changes.value={};failures.value={}
  emit('edit',s.i,shots.value[s.i].version?.id||'')
}
onMounted(()=>{
  if(pasting.value)area.value?.focus()
  else resume(props.index)
})
async function run(action:()=>Promise<void>){
  if(busy.value||saving.value.size)return
  working.value=true
  notice.value=error.value=''
  try{await action()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{working.value=false}
}
function submit(){
  if(problem.value)return
  run(async()=>{
    const rows=targets.value.map((s,i)=>({sid:s.id,expected:s.track.revision,text:parts.value[i]}))
    const result:Record<string,Track>=await request(url,'POST',{layout:props.layout.layoutRevision,raw:raw.value,rows})
    emit('updated',result)
    for(const [id,t] of Object.entries(result))chosen.value[id]=t.versions[0].id
    subset.value=targets.value.map(s=>s.i)
    raw.value=''
    pasting.value=false
    notice.value='已新增 '+rows.length+' 版，原有选稿保留'
  })
}
function change(s:Row,text:string){
  if(text===(s.version?.text??''))delete changes.value[s.id]
  else changes.value[s.id]=text
  delete failures.value[s.id]
  notice.value=''
}
function save(s:Row){
  const id=s.id,text=changes.value[id]
  if(text===undefined||saving.value.has(id))return
  if(!text.trim()||text.length>200000){
    failures.value[id]='请保留正文，最多 20 万字符'
    return
  }
  saving.value.set(id,saveEdit(s,text))
}
async function saveEdit(s:Row,text:string){
  const id=s.id
  try{
    const updated:Track=await request('shots/'+id+'/prompts','POST',{kind:'save',expected:s.track.revision,
      parent:s.version?.id||'',source:s.version?'改稿':'手写',mode:s.version?.mode??'自由编辑',text})
    emit('updated',{[id]:updated})
    chosen.value[id]=updated.versions[0].id
    delete changes.value[id];delete failures.value[id]
    notice.value='镜头 '+number(s.i)+' 已另存，选稿未变'
  }catch(e){failures.value[id]=String(e)}
  finally{saving.value.delete(id)}
}
async function pick(){
  await Promise.all(saving.value.values())
  if(Object.keys(changes.value).length||!complete.value)return
  const rows=visible.value.filter(s=>s.version?.id!==s.track.picks[''])
  if(rows.some(s=>s.track.picks[''])&&!confirm('将改动已有默认选稿，模型专用稿保留。继续吗？'))return
  run(async()=>{
    const result=await request(url,'POST',{layout:props.layout.layoutRevision,
      rows:rows.map(s=>({sid:s.id,expected:s.track.revision,version:s.version!.id}))})
    emit('updated',result)
    notice.value='已更新 '+rows.length+' 镜默认稿'
  })
}
async function copy(){
  try{
    await navigator.clipboard.writeText(visible.value.map(s=>s.text).join('\n\n'))
    notice.value='已复制当前 '+visible.value.length+' 镜正文'
  }catch{error.value='复制失败，请检查浏览器剪贴板权限'}
}
</script>
<template>
<div class="batch">
  <div class="row bar">
    <h2>{{pasting?'批量粘贴 Prompt':'连续精修'}}</h2>
    <template v-if="pasting">
      <small>按镜头顺序分配，图号和文件名不参与匹配</small>
      <i/><button :disabled="busy" @click="showList">连续精修</button>
    </template>
    <template v-else>
      <small>{{subset.length?'本次导入':'本场景'}} · {{visible.length}} 镜</small>
      <button v-if="subset.length" @click="subset=[]">显示全场</button>
      <button class="accent" :disabled="busy" @click="showPaste()">批量粘贴</button>
      <i/>
      <button :disabled="!complete||busy||!canPick" @click="pick">当前各版设为默认</button>
      <button class="solid" :disabled="!complete" @click="copy">复制当前正文</button>
    </template>
    <button :disabled="busy" @click="emit('close')">关闭 Prompt</button>
  </div>
  <div v-if="error||Object.keys(failures).length" class="row" role="alert">
    {{error||'有未保存的镜头，请检查下方提示'}}<i/>
    <button :disabled="busy||!!saving.size" @click="emit('refresh');error=''">保留输入并刷新版本</button>
  </div>
  <div v-if="pasting" class="paste">
    <div class="input">
      <div class="row"><b>整段原稿</b><i/><small>{{raw.length}} 字符</small>
        <button v-if="raw" :disabled="busy" @click="raw='';area?.focus()">清空</button></div>
      <textarea ref="area" v-model="raw" :readonly="busy" aria-label="整段原稿"
        placeholder="直接粘贴 ChatGPT 的整段回答&#10;&#10;镜头｜（关键帧）&#10;第一镜的正文……&#10;&#10;镜头｜（关键帧）&#10;第二镜的正文……"
        @keydown.ctrl.enter.prevent="submit"></textarea>
      <small>支持「镜头｜」标题和 Markdown 加粗。无标题时可用单独一行 --- 分隔。标题只保留在整批原文中。</small>
      <small v-if="parsed.prefix" class="warn">首个标题前的文字只保留在整批原文中。</small>
    </div>
    <div class="mapping">
      <div class="row">
        <b>对应预览</b><i/>
        <select aria-label="分配范围" :value="scope" :disabled="busy" @change="selectScope(($event.target as HTMLSelectElement).value)">
          <option value="连续">从起点连续分配</option><option v-if="group">本组</option><option>本场景</option><option>自选</option>
        </select>
        <select v-if="scope==='连续'" v-model="start" aria-label="起始镜头" :disabled="busy">
          <option v-for="s in shots" :key="s.id" :value="s.i">从镜头 {{number(s.i)}} 开始</option>
        </select>
        <button v-if="scope==='自选'" :disabled="busy" @click="checked=[]">清空选择</button>
      </div>
      <div class="matches">
        <div v-if="!raw&&scope==='连续'" class="empty">粘贴后，这里会显示每段对应的分镜图和正文。</div>
        <label v-for="s in scope==='自选'?shots:targets" :key="s.id" class="match" :class="{off:!targets.includes(s)}">
          <input v-if="scope==='自选'" type="checkbox" v-model="checked" :value="s.i" :aria-label="'选择镜头 '+number(s.i)" :disabled="busy">
          <Still v-if="cards.get(s.id)?.page" :asset="s.id" :alt="'分镜 '+number(s.i)" loading="lazy"/>
          <small v-else class="none">原创补镜</small>
          <div><b>镜头 {{number(s.i)}}</b>　<small>{{s.track.versions.length?'已有 '+s.track.versions.length+' 版':'暂无稿件'}}</small>
            <p>{{parts[targets.indexOf(s)]||(targets.includes(s)?'缺少正文':'未选择')}}</p>
          </div>
        </label>
      </div>
      <div class="row"><div><b>{{parts.length}} 段 → {{targets.length}} 镜</b>
        <p :class="{warn:problem&&raw}">{{problem||'只新增版本，保留旧稿和选稿'}}</p></div>
        <i/><button class="solid" title="Ctrl + Enter" :disabled="busy||!!problem" @click="submit">确认导入</button></div>
    </div>
  </div>
  <template v-else>
    <div class="row hint">
      <small>离开文本框或按 Ctrl + Enter 另存新版。复制当前列表各镜显示的正文。</small>
      <i/><b role="status">{{saving.size?'正在保存…':notice}}</b>
    </div>
    <div ref="list" class="list">
      <section v-for="s in visible" :key="s.id">
        <button v-if="cards.get(s.id)?.page" class="frame" @click="emit('preview',apiRoot+'media/'+s.id)">
          <Still :asset="s.id" :alt="'分镜 '+number(s.i)" loading="lazy"/>
        </button>
        <div v-else class="frame none">原创补镜</div>
        <div class="body">
          <div class="row">
            <b>镜头 {{number(s.i)}}</b>
            <select v-if="s.version" :aria-label="'镜头 '+number(s.i)+' 版本'" :value="s.version.id"
              :disabled="busy||saving.has(s.id)||s.id in changes" @change="chosen[s.id]=($event.target as HTMLSelectElement).value">
              <option v-for="v in s.versions" :key="v.id" :value="v.id">V{{number(v.number-1)}} {{v.name}} {{v.id===s.track.picks['']?'· 默认':''}}</option>
            </select>
            <small>{{s.id in changes?'未保存':!s.track.picks['']?'未选默认稿':s.version?.id===s.track.picks['']?'已采用':'默认采用其他版'}}</small>
            <i/>
            <button v-if="s.version?.origin" @click="emit('original',s.version.origin)">整批原文</button>
            <button :disabled="busy" @click="edit(s)">单镜精修</button>
          </div>
          <textarea :aria-label="'镜头 '+number(s.i)+' 正文'" :value="s.text" placeholder="输入本镜正文"
            :readonly="busy||saving.has(s.id)" @input="change(s,($event.target as HTMLTextAreaElement).value)"
            @blur="save(s)" @keydown.ctrl.enter.prevent="save(s)"></textarea>
          <div v-if="failures[s.id]" class="row warn">{{failures[s.id]}}
            <button @click="save(s)">重试保存</button><button @click="change(s,s.version?.text??'')">放弃修改</button>
          </div>
        </div>
      </section>
    </div>
  </template>
</div>
</template>
<style scoped>
.batch{height:min(87vh,960px);display:flex;flex-direction:column;background:#f3f6f3}
.bar,.hint{padding:12px 20px;border-bottom:1px solid var(--line);background:white}
.hint{background:#e7f2ec;padding-block:8px;color:var(--teal)}
.hint b{font-size:13px}
.paste{display:grid;grid-template-columns:1fr 1.15fr;min-height:0;flex:1}
.input,.mapping,.body{display:flex;flex-direction:column;min-width:0;min-height:0;gap:12px}
.input,.mapping{padding:18px 20px}
.input{background:white;border-right:1px solid var(--line)}
textarea{flex:1;resize:none;padding:14px;font-size:16px;line-height:1.8;min-height:0;width:100%}
textarea:focus{outline:2px solid var(--teal);outline-offset:0}
.matches,.list{overflow:auto;flex:1;scrollbar-width:thin}
.empty,.none{display:grid;place-items:center;color:#718681}
.empty{height:100%;text-align:center}
.match,section{display:flex;align-items:center;gap:14px;padding:12px;border-radius:9px;border:1px solid var(--line);background:white;margin-bottom:8px}
.match:has(input){cursor:pointer}
.match:has(input:checked){border-color:#6e9f90}
.match input{width:17px;height:17px;accent-color:var(--teal);flex:none}
.match>div:last-child{flex:1}
.match :deep(img),.match :deep(.missing),.match .none{width:105px;height:72px;background:#f3f4ef;border-radius:4px;flex:none}
.match p{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;margin-top:4px}
.off{color:#798782;background:transparent}
.warn{color:#a1401f}
.list{padding:16px 4%}
section{padding:16px;align-items:stretch;gap:20px;margin-bottom:14px}
.body{flex:1;gap:8px}
.body button{padding:5px 9px}
.body select{max-width:32%}
.body textarea{field-sizing:content;min-height:148px;max-height:55vh;resize:vertical}
.frame{width:24%;background:#eef0ec;border-radius:6px;padding:0;overflow:hidden;position:relative}
.frame :deep(img),.frame :deep(.missing){position:absolute;inset:0;height:100%}
@media(max-width:820px){
  .paste{grid-template-columns:1fr;grid-template-rows:40% 60%;overflow:auto}
  .input,.mapping,section,.list,.bar{padding:9px;gap:6px}
  .match :deep(img),.match :deep(.missing),.match .none{width:75px}
  .body select{max-width:60%}
  .frame{width:29%}
}
</style>
