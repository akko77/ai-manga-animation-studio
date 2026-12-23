<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref,watch} from 'vue'
import {number,request} from './layout'
import {apiRoot,pref} from './projects'
import PromptTemplates,{type Template} from './PromptTemplates.vue'
import {ruleName} from './generation'
import {assemble,initial,type Source,type Snapshot,type Review} from './exportText'

type RecordInfo={id:string,batch:string,name:string,created:string}
const props=defineProps<{scene:string,batch:string}>()
const emit=defineEmits<{close:[]}>()
const root='scenes/'+props.scene+'/'
const modal=ref<HTMLDialogElement>(),area=ref<HTMLTextAreaElement>()
const source=ref<Source>(),review=ref<Review>()
const history=ref<RecordInfo[]>([]),active=ref(''),busy=ref(false),error=ref(''),notice=ref('')
const previous=ref(''),snapshotId=ref('')
const titles={common:'通用段',ending:'每镜结尾'} as const
type Part=keyof typeof titles
const parts=Object.keys(titles) as Part[]
const templates=ref<Template[]>([]),manage=ref<Part>()
const picks=ref<Partial<Record<Part,Template>>>({})
const options=(part:Part)=>templates.value.filter(t=>t.kind===titles[part])
const picked=(part:Part)=>options(part).find(t=>t.id===picks.value[part]?.id)
const preference=(s:Source,part:Part)=>pref('templates.'+s.profile.id+'.'+part)
function choose(part:Part,id:string){
  const r=review.value!,t=options(part).find(t=>t.id===id)
  if(r[part]&&r[part]!==picks.value[part]?.text&&r[part]!==t?.text&&!confirm('替换当前'+titles[part]+'的自定义文字？'))return
  picks.value[part]=t
  r[part]=t?.text??''
  manage.value=undefined
}
function change(part:Part,el:HTMLSelectElement){
  const id=el.value
  el.value=picked(part)?.id??''
  choose(part,id)
}
const result=computed(()=>assemble(source.value!,review.value!,!!active.value))
const locked=computed(()=>busy.value||!!active.value||review.value?.manual)
const dirty=computed(()=>!!review.value&&previous.value!==JSON.stringify(review.value))
const signed=computed(()=>!dirty.value&&!!snapshotId.value)
const aliases=computed(()=>{
  const s=source.value!
  const people=Object.assign({},...Object.values(s.people))
  return Object.entries(s.aliases).map(([k,v])=>(people[k]?.name||s.sceneRoles?.[k]||k)+' → '+v).join('　')
})
const date=(t:string)=>new Date(t.replace(' ','T')+'Z').toLocaleString('zh-CN')
watch(review,()=>notice.value='',{deep:true,flush:'sync'})
function guard(){return !dirty.value||confirm('放弃还未保存快照的组装修改？')}
function close(){if(!busy.value&&guard())emit('close')}
function prevent(e:BeforeUnloadEvent){if(busy.value||dirty.value)e.preventDefault()}
onMounted(()=>{
  modal.value?.showModal()
  window.addEventListener('beforeunload',prevent)
  load()
})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
async function load(id=''){
  if(busy.value||!guard())return
  busy.value=true;error.value=notice.value=''
  try{
    const records:RecordInfo[]=await request(root+'exports')
    history.value=records
    if(!props.batch&&!id)id=records[0]?.id||''
    if(!props.batch&&!id)return
    let s:Source,r:Review
    let existing=''
    if(id){
      const snap:Snapshot=await request(root+'exports/'+id)
      s=snap.source;r=snap.review;existing=id
    }else{
      s=await request(root+'batches/'+props.batch+'/export')
      r=initial(s)
      templates.value=await request('prompt-templates')
      const last=records.find(b=>b.batch===props.batch)
      let restored=false
      if(last){
        const snap:Snapshot=await request(root+'exports/'+last.id)
        restored=snap.source.profile.id===s.profile.id
        if(snap.source.stamp===s.stamp){r=snap.review;existing=last.id}
        else if(restored){
          r.common=snap.review.common;r.ending=snap.review.ending
        }
      }
      for(const part of parts){
        const remembered=localStorage.getItem(preference(s,part))
        const t=options(part).find(t=>restored?t.text===r[part]:t.id===remembered)
        picks.value[part]=t
        if(!restored&&t)r[part]=t.text
      }
    }
    source.value=s;review.value=r;active.value=id
    previous.value=JSON.stringify(r);snapshotId.value=existing
    if(existing&&!id)notice.value='已载入上次快照'
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
function move(i:number,step:number){
  const files=review.value!.files
  files.splice(i+step,0,...files.splice(i,1))
}
function toggleManual(){
  const r=review.value!
  if(r.manual){
    if(!confirm('恢复自动组装会放弃本次手改文字，继续吗？'))return
    r.manual=false;r.text=''
  }else{
    r.text=result.value.text;r.manual=true
    area.value?.focus()
  }
}
function download(blob:Blob,ext:string){
  const link=document.createElement('a')
  link.href=URL.createObjectURL(blob)
  link.download='Prompt-'+source.value!.name.replace(/[\\/:*?"<>|]/g,'_')+'.'+ext
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),3000)
}
async function output(action:'copy'|'txt'|'save'|'zip'){
  if(busy.value)return
  const r=review.value!,text=result.value.text
  if(!text.trim())return
  busy.value=true;error.value=notice.value=''
  try{
    if(!signed.value&&!active.value){
      const files=result.value.files.map(({choice,file})=>({...choice,label:choice.label.trim()||file.name}))
      snapshotId.value=(await request(root+'exports','POST',{...r,files,text})).id
      for(const part of parts)localStorage.setItem(preference(source.value!,part),picked(part)?.id??'')
      previous.value=JSON.stringify(r)
      history.value=await request(root+'exports')
    }
    if(action==='copy'){
      try{await navigator.clipboard.writeText(text)}
      catch{area.value?.select();error.value='快照已保存，浏览器未允许复制，请按 Ctrl + C';return}
    }
    if(action==='txt')download(new Blob([text],{type:'text/plain;charset=utf-8'}),'txt')
    if(action==='zip'){
      const response=await fetch(apiRoot+root+'exports/'+snapshotId.value+'/package')
      if(!response.ok)throw new Error((await response.json()).detail||'打包失败')
      download(await response.blob(),'zip')
    }
    notice.value={zip:'已打包下载',txt:'已导出 TXT',copy:'已复制最终 Prompt',save:'已保存快照'}[action]
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
</script>
<template>
<dialog ref="modal" class="export" aria-label="组装与导出" @cancel.stop.prevent="close" @keydown.stop>
  <div class="row bar">
    <h2>{{active||!batch?'导出历史':'组装与导出'}}</h2>
    <b v-if="source">{{source.name}} · {{ruleName(source.profile)}}</b>
    <i/>
    <select v-if="history.length" aria-label="查看导出快照" :disabled="busy" :value="active"
      @change="e=>{const el=e.target as HTMLSelectElement;const id=el.value;el.value=active;load(id)}">
      <option v-if="batch" value="">当前组装 · 查看历史…</option>
      <option v-for="(h,i) in history" :key="h.id" :value="h.id">#{{history.length-i}} · {{h.name}} · {{date(h.created)}}</option>
    </select>
    <button :disabled="busy" @click="close">关闭导出</button>
  </div>
  <div v-if="error" role="alert">{{error}}</div>
  <template v-if="source&&review">
    <div class="summary row">
      <span v-for="m in result.meters" :key="m.name" :class="{warn:m.over}">
        {{m.name}} <b>{{m.value??'未知'}}</b> / {{m.limit??'不限'}}
      </span>
      <i/><small>{{active?'历史快照只读 · 文件按当时指纹记录':review.manual?'手改终稿 · 附件和通用段已锁定':'按勾选顺序上传，网站标签可直接修改'}}</small>
    </div>
    <div class="columns">
      <section class="attachments">
        <div class="row"><h2>附件清单</h2><small>共 {{result.files.length}} 项</small></div>
        <p v-if="!result.files.length">本批没有关联附件。</p>
        <div v-for="({file,choice,tag},i) in result.files" :key="file.key" class="file" :class="{off:!choice.enabled}">
          <div class="row">
            <input type="checkbox" v-model="choice.enabled" :disabled="locked" :aria-label="'使用附件 '+(i+1)">
            <b>{{i+1}} · {{file.audio?'音频':'图片'}}</b>
            <small class="name" :title="file.name">{{file.name}}</small>
            <span v-if="file.missing" class="warn">文件缺失</span>
            <a v-else-if="!active" :href="apiRoot+file.url" :download="file.name">下载</a>
            <button :disabled="locked||!i" :aria-label="'上移附件 '+(i+1)" @click="move(i,-1)">↑</button>
            <button :disabled="locked||i===result.files.length-1" :aria-label="'下移附件 '+(i+1)" @click="move(i,1)">↓</button>
          </div>
          <div class="row detail-row">
            <a v-if="!active&&!file.missing&&!file.audio" :href="apiRoot+file.url" target="_blank" rel="noopener">
              <img :src="apiRoot+file.url" loading="lazy" :alt="file.name">
            </a>
            <div class="fields">
              <input :aria-label="'附件 '+(i+1)+' 网站标签'" maxlength="500" v-model="choice.label" :placeholder="file.name" :disabled="locked">
              <input :aria-label="'附件 '+(i+1)+' 引用说明'" v-model="choice.description" placeholder="只在镜头标题中引用" :disabled="locked">
            </div>
          </div>
          <audio v-if="file.audio&&!file.missing&&!active" :src="apiRoot+file.url" controls preload="none"/>
          <small>{{tag||'未使用'}} · {{file.uses.map(u=>'镜头 '+number(source!.shots.find(s=>s.sid===u.sid)!.n-1)+' '+(u.purpose||'主图')).join('、')}}</small>
          <small v-if="active">指纹 {{file.key}}</small>
        </div>
      </section>
      <section class="review">
        <div v-if="result.warnings.length" class="issues">
          <b>请核对 {{result.warnings.length}} 项</b>
          <p v-for="w in result.warnings">{{w}}</p>
        </div>
        <div class="texts">
          <div v-for="part in parts" :key="part">
            <div class="row">
              <b>{{titles[part]}}</b>
              <template v-if="!active">
                <select :aria-label="part==='common'?'选择全局模板':'选择结尾模板'" :disabled="locked"
                  :value="picked(part)?.id??''" @change="change(part,$event.target as HTMLSelectElement)">
                  <option value="">不套用模板</option>
                  <option v-for="t in options(part)" :key="t.id" :value="t.id">{{t.name}}</option>
                </select>
                <button :disabled="locked" :aria-label="part==='common'?'管理全局模板':'管理结尾模板'" @click="manage=part">管理</button>
              </template>
            </div>
            <textarea rows="3" v-model="review[part]" :disabled="locked" :aria-label="titles[part]"
              :placeholder="part==='common'?'画风、帧数或全局要求':'已有相同结尾会自动跳过'"></textarea>
            <small v-if="!active&&picked(part)&&review[part]!==picked(part)?.text">
              与模板不同 <button :disabled="locked" @click="choose(part,picked(part)!.id)">重新套用</button>
            </small>
          </div>
        </div>
        <details>
          <summary>选稿与代称 · {{source.shots.length}} 镜</summary>
          <p>{{aliases}}</p>
          <small v-for="s in source.shots" :key="s.sid">镜头 {{number(s.n-1)}} · V{{number(s.version.number-1)}}　</small>
        </details>
        <div class="row">
          <h2>最终 Prompt</h2><small>{{review.manual?'手动编辑':'自动组装'}}</small><i/>
          <button v-if="!active" :disabled="busy" @click="toggleManual">{{review.manual?'恢复自动组装':'手改终稿'}}</button>
        </div>
        <textarea ref="area" class="final" aria-label="最终 Prompt" :readonly="!!active||!review.manual||busy"
          :value="result.text" @input="review.text=($event.target as HTMLTextAreaElement).value"></textarea>
      </section>
    </div>
    <div class="row bar bottom">
      <small role="status">{{busy?'正在处理…':notice||(active?'历史记录不会随原稿变化':signed?'快照已保存':'复制或导出时自动保存快照')}}</small>
      <i/>
      <button v-if="!active" :disabled="busy||signed||!result.text.trim()" @click="output('save')">保存快照</button>
      <button :disabled="busy||!result.text.trim()" @click="output('txt')">导出 TXT</button>
      <button :disabled="busy||!result.text.trim()" @click="output('zip')">打包下载</button>
      <button class="solid" :disabled="busy||!result.text.trim()" @click="output('copy')">复制最终 Prompt</button>
    </div>
  </template>
  <p v-else-if="!error" class="bar">{{busy?'正在核对批次与附件…':'本场景还没有导出快照'}}</p>
  <PromptTemplates v-if="manage" v-model:items="templates" :kind="titles[manage]" :selected="picked(manage)?.id"
    @choose="t=>choose(manage!,t.id)" @close="manage=undefined"/>
</dialog>
</template>
<style scoped>
.export{width:min(1460px,97vw);padding:0}
.bar,.summary{padding:12px 18px;border-bottom:1px solid var(--line)}
.bar select{max-width:43%}
.bar>b{font-size:14px;color:var(--teal)}
.summary{background:#e8f2ed;gap:18px;padding-block:9px}
.summary span{display:inline-flex;align-items:center;gap:5px}
.summary b{font-size:16px}
.columns{display:grid;grid-template-columns:41% minmax(0,1fr);height:min(73vh,840px)}
section{min-width:0;overflow:auto;scrollbar-width:thin;padding:16px}
.attachments{background:#f3f6f3;border-right:1px solid var(--line)}
.file{background:white;border:1px solid var(--line);border-radius:9px;padding:12px;margin-top:10px}
.file.off{background:#f7f9f7;color:#76847d}
.file button{font-size:13px;padding:3px 9px}
.file input[type=checkbox]{accent-color:var(--teal);width:16px;height:16px;margin:0}
.file a{color:var(--teal);font-size:13px}
.name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:42px}
.detail-row{margin:9px 0}
.fields{display:grid;gap:6px;flex:1;min-width:120px}
.fields input{width:100%;padding:6px 9px}
.file img{object-fit:contain;background:#eef1ed;width:95px;height:79px;border-radius:5px}
.file small{display:block}
audio{height:35px;width:100%}
.review{display:flex;flex-direction:column;gap:12px;padding:16px 20px}
.texts{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.texts>div{min-width:0}
.texts .row{gap:6px;margin-bottom:5px}
.texts select{flex:1}
.texts button,.texts select{padding:4px 7px;font-size:13px}
textarea{resize:vertical;width:100%}
.final{min-height:190px;flex:1;resize:none;font-size:15px;line-height:1.75;padding:14px}
.final:read-only{background:#f8faf8}
.warn,.issues{color:#963f16}
.issues{padding:10px 14px;border-radius:7px;background:#fff1da;overflow:auto;max-height:110px;flex:none;font-size:13px}
details{font-size:13px;max-height:115px;overflow:auto;flex:none}
summary{cursor:pointer;color:var(--teal)}
.bottom{border-top:1px solid var(--line);border-bottom:none}
.bottom small{color:var(--teal)}
@media(max-width:800px){
  .texts{grid-template-columns:1fr}
  .columns{display:block;overflow:auto}
  .attachments{max-height:40vh}
  .review,.bar,.summary{padding:9px;gap:7px}
  .final{min-height:38vh}
  .bar select{max-width:75%}
}
</style>
