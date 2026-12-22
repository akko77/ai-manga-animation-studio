<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref} from 'vue'
import {number,request,type Scene} from './layout'
import {apiRoot} from './projects'
import type {Item} from './AssetLibrary.vue'
import type {MaterialState} from './ShotMaterials.vue'
import PromptTemplates,{type Template} from './PromptTemplates.vue'
import Still from './Still.vue'
import PromptBatch from './PromptBatch.vue'

export type Version={id:string,number:number,parent:string|null,name:string,text:string,mode:string,
  source:string,created:string,archived:boolean,origin:string|null}
export type Track={revision:number,picks:Record<string,string>,versions:Version[]}
type Library={layout:number,tracks:Record<string,Track>,templates:Template[]}
const props=defineProps<{scene:string,layout:Scene,index:number,busy:boolean}>()
const emit=defineEmits<{select:[id:string]}>()
const dialog=ref<HTMLDialogElement>(),review=ref<HTMLDialogElement>(),zoom=ref<HTMLDialogElement>()
const area=ref<HTMLTextAreaElement>(),large=ref('')
const batch=ref<InstanceType<typeof PromptBatch>>(),mode=ref<'paste'|'list'|'single'>('single')
const keepList=ref(false)
const original=ref<HTMLDialogElement>(),raw=ref('')
const data=ref<Library>(),materials=ref<MaterialState>(),assets=ref(new Map<string,Item>())
const busy=ref(false),templates=ref(false),error=ref(''),notice=ref(''),conflict=ref(false)
const pos=ref(0),model=ref(''),compare=ref(''),viewArchive=ref(false),range=ref('本组')
const blank=()=>({name:'',text:'',mode:'自由编辑',source:'手写'})
const draft=ref(blank()),base=ref(''),initial=ref('')
const dirty=computed(()=>!!initial.value&&JSON.stringify(draft.value)!==initial.value)
const shots=computed(()=>props.layout.shots)
const current=computed(()=>shots.value[pos.value])
const sid=computed(()=>current.value.id)
const cards=computed(()=>new Map(props.layout.cards.map(c=>[c.id,c])))
const track=computed(()=>data.value!.tracks[sid.value])
const versions=computed(()=>track.value.versions)
const find=(id:string)=>versions.value.find(v=>v.id===id)
const parent=computed(()=>find(base.value))
const tag=(v:Version)=>'V'+number(v.number-1)+(v.number===1?' 初稿':'')+(v.name?' · '+v.name:'')
const target=computed(()=>model.value.trim())
const explicit=(t:Track)=>Object.hasOwn(t.picks,target.value)?t.picks[target.value]:''
const pick=(t:Track)=>explicit(t)||t.picks['']||''
const models=computed(()=>[...new Set(Object.values(data.value!.tracks).flatMap(t=>Object.keys(t.picks).filter(Boolean)))])
const lines=computed(()=>materials.value?.lines[sid.value]??[])
const name=(id:string)=>assets.value.get(id)?.name||''
const local=computed(()=>materials.value?.scopes[sid.value]?.settings)
const common=computed(()=>materials.value?.scopes['']?.settings)
const refs=computed(()=>[...(common.value?.refs??[]).filter(r=>!local.value?.hidden.includes(r.asset+'/'+r.file)),...local.value?.refs??[]])
const scenePeople=computed(()=>common.value?.people??[])
const visible=computed(()=>local.value?.people.filter(p=>p.visible)??[])
const values=computed(()=>({
  镜号:number(pos.value),
  画面人物:visible.value.map(p=>name(p.role)).join('、'),
  台词:lines.value.map(l=>[l.offscreen?'画外':'',name(l.role)||l.speaker||l.kind,l.emotion].filter(Boolean).join(' · ')+'：'+l.text).join('\n'),
  演出备注:local.value?.note??'',
  场景备注:common.value?.note??''
}))
const groupShots=computed(()=>shots.value.map((s,i)=>({...s,i,version:data.value!.tracks[s.id].versions.find(v=>v.id===pick(data.value!.tracks[s.id]))}))
  .filter(s=>range.value==='本场景'||(current.value.groupId?s.groupId===current.value.groupId:s.id===sid.value)))
const groupText=computed(()=>groupShots.value.map(s=>s.version?.text).join('\n\n'))
const changes=computed(()=>{
  const a=Array.from(find(compare.value)?.text||''),b=Array.from(draft.value.text)
  let left=0,right=0
  while(left<Math.min(a.length,b.length)&&a[left]===b[left])left++
  while(right<Math.min(a.length,b.length)-left&&a[a.length-1-right]===b[b.length-1-right])right++
  return [a,b].map(t=>[t.slice(0,left).join(''),t.slice(left,t.length-right).join(''),t.slice(t.length-right).join('')])
})
function preview(src:string){large.value=src;zoom.value?.showModal()}
function guard(){return !dirty.value||confirm('放弃尚未保存的 Prompt 修改？')}
function prevent(e:BeforeUnloadEvent){if(dirty.value||busy.value||batch.value?.unsaved)e.preventDefault()}
async function close(){
  if(busy.value||!guard()||(batch.value&&!await batch.value.canLeave()))return
  dialog.value?.close()
  data.value=undefined;initial.value=''
  window.removeEventListener('beforeunload',prevent)
}
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
function read(v?:Version){
  base.value=v?.id||''
  draft.value=v?{name:v.name,text:v.text,mode:v.mode,source:'改稿'}:blank()
  initial.value=JSON.stringify(draft.value)
  viewArchive.value=!!v?.archived
  compare.value=notice.value=error.value=''
  nextTick(()=>area.value?.scrollTo(0,0))
}
function navigate(i:number){
  if(!guard())return
  pos.value=i
  emit('select',sid.value)
  read(find(pick(track.value))??versions.value.find(v=>!v.archived))
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=notice.value=''
  try{await action()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function load(keep=false){
  const root='scenes/'+props.scene+'/'
  const [prompts,context,items]:[Library,MaterialState,Item[]]=await Promise.all([
    request(root+'prompts'),request(root+'materials'),request('assets')])
  if([prompts.layout,context.layout].some(rev=>rev!==props.layout.layoutRevision))
    throw new Error('镜头编排已变化，请先复制手稿，再关闭并刷新工作台')
  data.value=prompts;materials.value=context;assets.value=new Map(items.map(i=>[i.id,i]))
  conflict.value=false
  if(!keep)navigate(props.index)
  else{
    if(parent.value?.archived){base.value='';draft.value.source='手写'}
    notice.value='版本列表已更新，输入保留'
  }
}
function open(paste=false){
  keepList.value=false
  mode.value=paste?'paste':'single'
  pos.value=props.index
  dialog.value?.showModal()
  window.addEventListener('beforeunload',prevent)
  run(()=>load())
}
function switchMode(next:'paste'|'list'|'single',i=pos.value,id=''){
  if(!guard())return
  if(next==='list')batch.value?.resume(i,parent.value?.id)
  if(next==='paste')batch.value?.showPaste(i)
  keepList.value=next==='single'
  mode.value=next
  pos.value=i
  emit('select',sid.value)
  read(find(id||pick(track.value))??versions.value.find(v=>!v.archived))
}
function showOriginal(id:string){
  run(async()=>{
    raw.value=(await request('prompt-imports/'+id)).raw
    original.value?.showModal()
  })
}
function write(kind:'save'|'pick'|'archive',version?:Version){
  if(kind==='archive'&&!version!.archived&&!confirm('将这版移入归档？可随时恢复。'))return
  run(async()=>{
    const command=kind==='save'?{...draft.value,parent:base.value}
      :kind==='pick'?{model:target.value,version:version?.id||''}
      :{version:version!.id,archived:!version!.archived}
    let updated:Track
    try{
      updated=await request('shots/'+sid.value+'/prompts','POST',{kind,expected:track.value.revision,...command})
    }catch(e){conflict.value=true;throw e}
    data.value!.tracks[sid.value]=updated
    if(kind==='save'){
      read(updated.versions[0])
      notice.value='新版本已保存，采用状态未变'
    }else if(kind==='pick')notice.value=version?'已采用 '+tag(version):'已取消指定'
    else{
      if(base.value===version!.id)read(version!.archived?find(version!.id):find(pick(updated))??updated.versions.find(v=>!v.archived))
      notice.value=version!.archived?'版本已恢复':'版本已归档'
    }
  })
}
function insert(text:string){
  templates.value=false
  const el=area.value!
  el.setRangeText(text,el.selectionStart,el.selectionEnd,'end')
  draft.value.text=el.value
  nextTick(()=>el.focus())
}
function saveTemplate(t:Template){
  data.value!.templates=[t,...data.value!.templates.filter(i=>i.id!==t.id)]
}
async function copy(text:string){
  try{await navigator.clipboard.writeText(text);notice.value='已复制 '+text.length+' 字符'}
  catch{notice.value='浏览器未允许复制，请选中文字手动复制'}
}
function showGroup(){
  range.value=current.value.groupId?'本组':'本场景'
  notice.value=''
  review.value?.showModal()
}
</script>
<template>
<button :disabled="props.busy" @click="open()">Prompt 管理</button>
<button class="accent" :disabled="props.busy" @click="open(true)">批量粘贴</button>
<Teleport to="body">
<dialog ref="dialog" aria-label="Prompt 管理" class="prompts" @cancel.prevent="close" @keydown.stop>
  <div v-if="!data||mode==='single'" class="row head">
    <h2>Prompt 管理</h2>
    <template v-if="data">
      <button :disabled="busy||!pos" @click="navigate(pos-1)">上一镜</button>
      <select aria-label="切换稿件镜头" :disabled="busy" :value="pos" @change="(e)=>{const el=e.target as HTMLSelectElement;const i=Number(el.value);el.value=String(pos);navigate(i)}">
        <option v-for="(s,i) in shots" :key="s.id" :value="i">镜头 {{number(i)}} · {{data.tracks[s.id].versions.length}} 版</option>
      </select>
      <button :disabled="busy||pos===shots.length-1" @click="navigate(pos+1)">下一镜</button>
      <i/>
      <button :disabled="busy" @click="switchMode('list')">连续精修</button>
      <button class="accent" :disabled="busy" @click="switchMode('paste')">批量粘贴</button>
      <button :disabled="busy" @click="showGroup">查看已选稿</button>
    </template>
    <i v-else/><button :disabled="busy" @click="close">关闭 Prompt</button>
  </div>
  <div v-if="error" role="alert">{{error}} <button v-if="conflict&&data" :disabled="busy" @click="run(()=>load(true))">保留输入并刷新版本</button></div>
  <PromptBatch v-if="data&&(mode!=='single'||keepList)" v-show="mode!=='single'" ref="batch" :paste="mode==='paste'" :scene="scene"
    :layout="layout" :index="pos" :tracks="data.tracks" :cards="cards" :busy="busy"
    @updated="tracks=>Object.assign(data!.tracks,tracks)" @refresh="run(()=>load(true))"
    @preview="preview" @original="showOriginal" @close="close" @edit="(i,id)=>switchMode('single',i,id)"/>
  <fieldset v-if="data&&mode==='single'" :disabled="busy" class="columns">
    <section class="context">
      <div class="row"><h2>本镜参考</h2><i/><small>{{cards.get(sid)?.region}}</small></div>
      <button v-if="cards.get(sid)?.page" class="image" @click="preview(apiRoot+'media/'+sid)">
        <Still :asset="sid" alt="本镜关键帧"/>
      </button>
      <div v-else class="paper">原创补镜 · 无主关键帧</div>
      <small>{{cards.get(sid)?.source}}</small>
      <div v-for="p in local?.panels" :key="p.crop" class="row related">
        <button class="image" @click="preview(apiRoot+'scenes/'+scene+'/materials/'+sid+'/'+p.crop)">
          <img :src="apiRoot+'scenes/'+scene+'/materials/'+sid+'/'+p.crop" :alt="p.source">
        </button>
        <small>{{p.use}} · {{p.source}} {{p.note}}</small>
      </div>
      <div class="row title"><b>台词 · {{lines.length}}</b><i/>
        <button v-if="lines.length&&!parent?.archived" @click="insert(values.台词)">插入台词</button>
      </div>
      <small v-if="!lines.length">暂无直接关联的台词</small>
      <div class="paper" v-for="(l,i) in lines" :key="i">
        <small>{{l.offscreen?'画外 · ':''}}{{name(l.role)||l.speaker||l.kind}}　{{l.emotion}}</small>
        <p>{{l.text}}</p>
        <button :disabled="parent?.archived" @click="insert(l.text)">插入原句</button>
      </div>
      <div class="row title"><b>画面人物与参考</b></div>
      <p v-for="p in visible" :key="p.role">{{name(p.role)}}　<small>{{name(p.look||scenePeople.find(r=>r.role===p.role)?.look||'')}}</small></p>
      <div class="row related" v-for="r in refs">
        <button v-if="r.file" class="image" @click="preview(apiRoot+'assets/'+r.asset+'/'+r.file)">
          <img :src="apiRoot+'assets/'+r.asset+'/'+r.file" :alt="name(r.asset)" loading="lazy">
        </button>
        <small>{{r.use}} · {{name(r.asset)}} {{r.note}}</small>
      </div>
      <small v-if="!refs.length&&!visible.length">暂无画面人物或参考素材</small>
      <template v-for="k in (['演出备注','场景备注'] as const)">
        <div v-if="values[k]" class="paper">
          <div class="row"><b>{{k}}</b><i/><button :disabled="parent?.archived" @click="insert(values[k])">插入{{k}}</button></div>
          <p>{{values[k]}}</p>
        </div>
      </template>
    </section>

    <section class="editor">
      <div class="row">
        <h2>{{parent?tag(parent):'新稿'}}</h2>
        <small>{{parent?.archived?'归档只读':dirty?'未保存':parent?'已保存':''}}</small>
        <i/><button @click="guard()&&read()">＋ 空白新稿</button>
      </div>
      <div class="row metadata">
        <input :disabled="parent?.archived" v-model="draft.name" aria-label="版本名称" placeholder="版本名称（可留空）" maxlength="100">
        <select :disabled="parent?.archived" v-model="draft.mode" aria-label="创作方向">
          <option>自由编辑</option><option>客观描述</option><option>主动创作</option>
        </select>
        <select :disabled="parent?.archived" v-model="draft.source" aria-label="新版本来源">
          <option>手写</option><option>粘贴回稿</option><option>改稿</option>
        </select>
      </div>
      <div class="row tools">
        <button :disabled="parent?.archived" @click="templates=true">模板库</button>
        <button v-if="parent?.origin" @click="showOriginal(parent.origin)">整批原文</button>
        <select v-model="compare" aria-label="选择对照版本">
          <option value="">对照版本…</option>
          <option v-for="v in versions" :key="v.id" :value="v.id">{{tag(v)}}</option>
        </select>
        <i/><small>{{draft.text.length}} 字符{{draft.text.length>200000?' · 超过 20 万字，需缩短':''}}</small>
      </div>
      <textarea ref="area" aria-label="Prompt 正文" v-model="draft.text" :readonly="parent?.archived"
        @keydown.ctrl.enter.prevent="dirty&&draft.text.trim()&&!parent?.archived&&write('save')"
        placeholder="写下这个镜头的构图、动作和运镜，或粘贴已有的 Prompt。可从左侧插入台词和备注。"></textarea>
      <div v-if="compare&&find(compare)" class="compare">
        <div class="row"><b>文字对照</b><small>{{changes[0][1]||changes[1][1]?'标出首尾不同处之间的范围':'正文相同'}}</small><i/><button @click="compare=''">收起</button></div>
        <div class="diff">
          <div v-for="(parts,i) in changes" :key="i">
            <small>{{i?'编辑区':tag(find(compare)!)}}</small>
            <p>{{parts[0]}}<mark>{{parts[1]}}</mark>{{parts[2]}}</p>
          </div>
        </div>
      </div>
      <small v-else>{{parent?.archived?'恢复后可继续改稿。':'保存只会新增版本。查看或改稿不会改变已采用的版本。'}}</small>
      <div class="row foot">
        <button :disabled="!draft.text.trim()" @click="copy(draft.text)">复制正文</button>
        <i/>
        <button v-if="dirty" @click="guard()&&read(parent)">放弃修改</button>
        <button class="solid" v-if="!parent?.archived" :disabled="!dirty||!draft.text.trim()||draft.text.length>200000"
          title="Ctrl + Enter" @click="write('save')">{{versions.length?'另存为新版本':'保存初稿'}}</button>
        <button v-else class="solid" @click="write('archive',parent)">恢复此版</button>
      </div>
      <small role="status">{{busy?'正在保存…':notice}}</small>
    </section>

    <section class="versions">
      <h2>本镜选稿</h2>
      <label>适用模型<input list="prompt-models" v-model="model" maxlength="100" placeholder="留空设置默认稿" aria-label="适用模型"></label>
      <datalist id="prompt-models"><option v-for="m in models" :key="m" :value="m"/></datalist>
      <div class="paper">
        <small>{{target?explicit(track)?target+' 专用':target+' · 沿用默认':'默认采用'}}</small>
        <p><b>{{find(pick(track))?tag(find(pick(track))!):'尚未选稿'}}</b></p>
        <button v-if="explicit(track)" @click="write('pick')">{{target?'恢复默认选稿':'取消默认采用'}}</button>
      </div>
      <div class="row title"><b>版本 · {{versions.length}}</b><i/>
        <button @click="viewArchive=!viewArchive">{{viewArchive?'返回版本':'查看归档'}}</button>
      </div>
      <small v-if="!versions.length">保存后，在这里选择要采用的版本。</small>
      <div v-for="v in versions.filter(v=>v.archived===viewArchive)" :key="v.id" class="version" :class="{current:v.id===base}">
        <button class="open" @click="guard()&&read(v)">
          <b>{{tag(v)}}</b>
          <small>{{v.mode}} · {{v.source}}{{v.parent?' · 来自 V'+number(find(v.parent)!.number-1):''}}</small>
          <small>{{new Date(v.created.replace(' ','T')+'Z').toLocaleString('zh-CN')}}</small>
          <span>{{v.text}}</span>
        </button>
        <small v-for="(id,m) in track.picks" :key="m"><b v-if="id===v.id">✓ {{m||'默认'}}采用　</b></small>
        <div class="row">
          <button v-if="!v.archived" :disabled="explicit(track)===v.id" @click="write('pick',v)">{{target?'此模型采用':'默认采用'}}</button>
          <i/><button :disabled="dirty||Object.values(track.picks).includes(v.id)" @click="write('archive',v)">{{v.archived?'恢复':'归档'}}</button>
        </div>
      </div>
    </section>
  </fieldset>
  <PromptTemplates v-if="templates&&data" :items="data.templates" :values="values" @close="templates=false"
    @saved="saveTemplate" @removed="id=>data!.templates=data!.templates.filter(t=>t.id!==id)" @insert="insert"/>
  <dialog ref="review" class="review" aria-label="已选稿" @cancel.stop>
    <template v-if="data">
      <div class="row"><h2>已选稿 · {{target||'默认'}}</h2><i/>
        <select v-model="range" aria-label="查看范围"><option v-if="current.groupId">本组</option><option>本场景</option></select>
        <button @click="review?.close()">返回编辑</button>
      </div>
      <small>只按镜头顺序拼接已采用的正文，未加入平台标签和附件。</small>
      <div v-for="s in groupShots" :key="s.id" class="paper">
        <div class="row"><b>镜头 {{number(s.i)}}</b><small>{{s.version?tag(s.version):'尚未选稿'}}</small>
          <i/><button @click="review?.close();navigate(s.i)">去编辑</button></div>
        <p>{{s.version?.text}}</p>
      </div>
      <div class="row"><small>{{notice}}</small><i/>
        <button class="solid" :disabled="groupShots.some(s=>!s.version)" @click="copy(groupText)">复制已选正文</button></div>
    </template>
  </dialog>
  <dialog ref="original" class="review" aria-label="整批原文" @cancel.stop>
    <div class="row"><h2>整批原文</h2><i/><button @click="original?.close()">关闭原文</button></div>
    <p class="paper">{{raw}}</p>
  </dialog>
  <dialog class="zoom" ref="zoom" @cancel.stop @click="zoom?.close()"><img :src="large||undefined" alt="放大图"><button>关闭大图</button></dialog>
</dialog>
</Teleport>
</template>
<style scoped>
.prompts{width:min(1420px,97vw);padding:0}
.head{padding:13px 18px;border-bottom:1px solid var(--line)}
.head h2{margin-right:10px}
.columns{border:0;display:grid;grid-template-columns:25% minmax(0,1fr) 23%;height:min(80vh,900px);padding:0;margin:0;min-width:0}
section{overflow:auto;min-width:0;padding:18px;scrollbar-width:thin}
.context,.versions{background:#f4f6f3}
.context{border-right:1px solid var(--line)}
.versions{border-left:1px solid var(--line)}
.versions label{margin-top:12px}
.paper,.version{background:white;border:1px solid var(--line);padding:12px;margin:9px 0;border-radius:8px}
p{white-space:pre-wrap;overflow-wrap:anywhere}
.paper p{margin:5px 0}
.title{margin:17px 0 8px}
.context button,.versions button,.compare button{padding:4px 8px;font-size:13px}
button.image{padding:0;width:100%;margin:12px 0 4px;overflow:hidden;background:#e6ebe6}
.image :deep(img),.image :deep(.missing){height:24vh;object-fit:contain}
.related button.image{width:60px;flex:none;margin:4px 0}
.related img{height:54px}
.related small{flex:1}
.editor{display:flex;flex-direction:column;gap:12px}
.editor h2{max-width:58%;font-size:17px}
.metadata input{flex:1;min-width:100px}
.tools select{max-width:52%}
textarea{width:100%;resize:none;flex:1;min-height:180px;padding:16px;font-size:16px;line-height:1.85}
textarea:focus{outline:2px solid var(--teal);outline-offset:0}
.compare{flex:none}
.diff{display:grid;grid-template-columns:1fr 1fr;gap:12px;max-height:22vh;overflow:auto}
.diff>div{min-width:0}
.diff p{margin-top:6px}
mark{background:#ffdfb4}
.diff>div+div mark{background:#c7eadb}
.foot{padding-top:10px;border-top:1px solid var(--line)}
.editor small[role=status]{min-height:1.55em;color:var(--teal)}
.version.current{background:#e7f4ef;border-color:#4b9184}
.version .open{padding:0;text-align:left;border:none;background:none;width:100%;overflow-wrap:anywhere}
.open small,.open b{display:block;margin-bottom:4px}
.open span{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.version .row{margin-top:10px}
.review{width:min(850px,94vw);background:#f3f6f3}
.zoom{padding:8px;width:fit-content;background:#192e32}
.zoom img{width:auto;max-height:82vh;max-width:88vw;object-fit:contain}
.zoom button{position:absolute;top:16px;right:16px}
@media(max-width:1000px){
  .columns{grid-template-columns:minmax(0,1fr) 260px;grid-template-rows:40% 60%}
  .editor{grid-area:1/1/3/2}
  .context,.versions{border:1px solid var(--line)}
}
@media(max-width:720px){
  .columns{display:block;overflow:auto}
  .context,.versions{max-height:48vh}
  section{padding:12px}
  .editor textarea{min-height:260px}
}
</style>
