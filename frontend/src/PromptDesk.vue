<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref} from 'vue'
import {number,rangeOf,request,type Scene} from './layout'
import {apiRoot,session} from './projects'
import {episodeTitle,type Episode} from './episodes'
import ShotPage from './ShotPage.vue'
import ShotReferences from './ShotReferences.vue'
import type {Item} from './AssetLibrary.vue'
import ShotMaterials,{type MaterialState} from './ShotMaterials.vue'
import PromptTemplates from './PromptTemplates.vue'
import Still from './Still.vue'
import PromptBatch from './PromptBatch.vue'

export type Version={id:string,number:number,parent:string|null,name:string,text:string,mode:string,
  source:string,created:string,archived:boolean,origin:string|null}
export type Track={revision:number,picks:Record<string,string>,versions:Version[]}
type Library={layout:number,tracks:Record<string,Track>}
const props=defineProps<{scene:string,title:string,episode?:Episode,layout:Scene,index:number,busy:boolean}>()
const emit=defineEmits<{select:[id:string],assemble:[]}>()
defineExpose({open})
const strip=ref<HTMLElement>(),history=ref<HTMLElement>(),editor=ref<HTMLElement>(),context=ref<HTMLElement>()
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
const adopted=computed(()=>find(pick(track.value)))
const pending=computed(()=>shots.value.flatMap((s,i)=>pick(data.value!.tracks[s.id])?[]:[i]))
const nextMissing=computed(()=>pending.value.find(i=>i>pos.value)??pending.value[0])
const group=computed(()=>props.layout.groups.find(g=>g.id===current.value.groupId))
const active=computed(()=>cards.value.get(sid.value)!)
function chooseVersion(el:HTMLSelectElement){
  const v=find(el.value)
  el.value=base.value
  if(guard())read(v)
}
const models=computed(()=>[...new Set(Object.values(data.value!.tracks).flatMap(t=>Object.keys(t.picks).filter(Boolean)))])
const lines=computed(()=>materials.value?.lines[sid.value]??[])
const name=(id:string)=>assets.value.get(id)?.name||''
const local=computed(()=>materials.value?.scopes[sid.value]?.settings)
const common=computed(()=>materials.value?.scopes['']?.settings)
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
function reveal(){
  nextTick(()=>{
    strip.value?.querySelector('[aria-current="true"]')?.scrollIntoView({inline:'nearest',block:'nearest'})
    editor.value?.scrollTo(0,0);context.value?.scrollTo(0,0)
  })
}
function navigate(i:number){
  if(!guard())return
  pos.value=i
  emit('select',sid.value)
  read(find(pick(track.value))??versions.value.find(v=>!v.archived))
  reveal()
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=notice.value=''
  try{await action()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function loadContext(){
  const [state,items]:[MaterialState,Item[]]=await Promise.all([request('scenes/'+props.scene+'/materials'),request('assets')])
  if(state.layout!==props.layout.layoutRevision)throw new Error('镜头编排已变化，请先复制手稿，再关闭并刷新工作台')
  materials.value=state;assets.value=new Map(items.map(i=>[i.id,i]))
}
async function load(keep=false){
  const [prompts]:[Library,void]=await Promise.all([request('scenes/'+props.scene+'/prompts'),loadContext()])
  if(prompts.layout!==props.layout.layoutRevision)
    throw new Error('镜头编排已变化，请先复制手稿，再关闭并刷新工作台')
  data.value=prompts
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
  if(next==='single')reveal()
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
<dialog ref="dialog" aria-label="Prompt 管理" class="prompts" :class="{studio:mode==='single'}" @cancel.prevent="close" @keydown.stop>
  <header v-if="!data||mode==='single'" class="head">
    <h2>分镜工作台</h2>
    <small class="path">{{session.project?.name}}　/　{{episode?episodeTitle(episode)+'　/　':''}}{{title}}</small>
    <template v-if="data">
      <small>{{shots.length-pending.length}} / {{shots.length}} 已选稿</small>
      <button :disabled="busy||!pending.length||nextMissing===pos" @click="navigate(nextMissing)">下一个未选</button>
      <button :disabled="busy" @click="switchMode('list')">连续精修</button>
      <button :disabled="busy" @click="switchMode('paste')">批量粘贴</button>
      <button :disabled="busy" @click="showGroup">查看已选稿</button>
      <button class="accent" :disabled="busy||dirty" :title="dirty?'请先保存稿件':'新建批次，按平台规则核对选稿后组装'" @click="emit('assemble')">组装{{group?'本组':'本镜'}}</button>
    </template>
    <button :disabled="busy" @click="close">关闭 Prompt</button>
  </header>
  <nav v-if="data&&mode==='single'" class="film" ref="strip" aria-label="场景分镜">
    <button v-for="(s,i) in shots" :key="s.id" :aria-current="pos===i" :aria-label="'切换到镜头 '+number(i)"
      :disabled="busy" :class="{boundary:i>0&&s.groupId!==shots[i-1].groupId}"
      :title="cards.get(s.id)?.source" @click="pos!==i&&navigate(i)">
      <Still v-if="cards.get(s.id)?.page" :asset="s.id" :focus="cards.get(s.id)?.focus" :alt="'镜头 '+number(i)"/>
      <div v-else class="missing">原创补镜</div>
      <span>{{number(i)}} · {{pick(data.tracks[s.id])?'✓ 已选':data.tracks[s.id].versions.some(v=>!v.archived)?'待选':'待写'}}</span>
    </button>
  </nav>
  <div v-if="error" role="alert">{{error}} <button v-if="conflict&&data" :disabled="busy" @click="run(()=>load(true))">保留输入并刷新版本</button></div>
  <PromptBatch v-if="data&&(mode!=='single'||keepList)" v-show="mode!=='single'" ref="batch" :paste="mode==='paste'" :scene="scene"
    :layout="layout" :index="pos" :tracks="data.tracks" :cards="cards" :busy="busy"
    @updated="tracks=>Object.assign(data!.tracks,tracks)" @refresh="run(()=>load(true))"
    @preview="preview" @original="showOriginal" @close="close" @edit="(i,id)=>switchMode('single',i,id)"/>
  <fieldset v-if="data&&mode==='single'" :disabled="busy" class="columns">
    <ShotPage :cards="cards" :shots="shots" :sid="sid" @go="i=>i!==pos&&navigate(i)" @preview="preview">
      <div v-if="group" class="paper">
        <b>{{group.name||'动作组'}} · {{rangeOf(layout,group.id).map(number).join('–')}}</b>
        <p v-if="group.note">{{group.note}}</p>
      </div>
      <div v-if="values.场景备注" class="paper">
        <div class="row"><b>场景备注</b><i/><button :disabled="parent?.archived" @click="insert(values.场景备注)">插入场景备注</button></div>
        <p>{{values.场景备注}}</p>
      </div>
    </ShotPage>
    <section class="editor" ref="editor">
      <div class="row">
        <button :disabled="!pos" @click="navigate(pos-1)">上一镜</button>
        <select aria-label="切换稿件镜头" :value="pos" @change="(e)=>{const el=e.target as HTMLSelectElement;const i=Number(el.value);el.value=String(pos);navigate(i)}">
          <option v-for="(s,i) in shots" :key="s.id" :value="i">镜头 {{number(i)}} · {{data.tracks[s.id].versions.length}} 版</option>
        </select>
        <button :disabled="pos===shots.length-1" @click="navigate(pos+1)">下一镜</button>
        <i/><small>{{active.region}}</small>
      </div>
      <button v-if="active.page" class="image" @click="preview(apiRoot+'media/'+sid)">
        <Still :asset="sid" alt="本镜关键帧"/>
      </button>
      <div v-else class="paper">原创补镜 · 无主关键帧</div>
      <small class="source" :title="active.source">{{active.source}}</small>
      <div v-if="values.演出备注" class="note">
        <button :disabled="parent?.archived" @click="insert(values.演出备注)">插入演出备注</button>{{values.演出备注}}
      </div>
      <div class="row selection">
        <b>本镜方案</b>
        <select aria-label="查看版本" :value="base" @change="chooseVersion($event.target as HTMLSelectElement)">
          <option v-if="!base" value="">新稿</option>
          <option v-for="v in versions.filter(v=>!v.archived||v.id===base)" :key="v.id" :value="v.id">{{tag(v)}}</option>
        </select>
        <button @click="guard()&&read()">＋ 空白新稿</button>
        <i/><button @click="history?.scrollIntoView({block:'start'})">选稿详情</button>
      </div>
      <div class="row choice">
        <small :class="{warn:parent&&base!==adopted?.id}">{{target||'默认'}} · {{adopted?'采用 V'+number(adopted.number-1):'尚未选稿'}}{{parent?.archived?' · 归档只读':dirty?' · 未保存':parent&&base!==adopted?.id?' · 当前版未采用':''}}</small>
        <i/><button v-if="parent&&!parent.archived" :disabled="dirty||explicit(track)===base" @click="write('pick',parent)">{{target?'此模型采用当前版':'采用当前版'}}</button>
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
        placeholder="写下构图、动作和运镜，或粘贴已有的 Prompt。可从右侧插入台词。"></textarea>
      <div v-if="compare&&find(compare)" class="compare">
        <div class="row"><b>文字对照</b><small>{{changes[0][1]||changes[1][1]?'标出首尾不同处之间的范围':'正文相同'}}</small><i/><button @click="compare=''">收起</button></div>
        <div class="diff">
          <div v-for="(parts,i) in changes" :key="i">
            <small>{{i?'编辑区':tag(find(compare)!)}}</small>
            <p>{{parts[0]}}<mark>{{parts[1]}}</mark>{{parts[2]}}</p>
          </div>
        </div>
      </div>
      <div class="row foot">
        <button :disabled="!draft.text.trim()" @click="copy(draft.text)">复制正文</button>
        <i/>
        <button v-if="dirty" @click="guard()&&read(parent)">放弃修改</button>
        <button class="solid" v-if="!parent?.archived" :disabled="!dirty||!draft.text.trim()||draft.text.length>200000"
          title="Ctrl + Enter" @click="write('save')">{{versions.length?'另存为新版本':'保存初稿'}}</button>
        <button v-else class="solid" @click="write('archive',parent)">恢复此版</button>
      </div>
      <small role="status">{{busy?'正在保存…':notice||'另存保留原稿。组装按批次规则取稿，请核对采用版本。'}}</small>
    </section>

    <section class="context" ref="context">
      <ShotReferences v-if="materials" :scene="scene" :sid="sid" :materials="materials" :assets="assets"
        :readonly="!!parent?.archived" :dialogue="values.台词" @insert="insert" @preview="preview">
        <ShotMaterials fixed :scene="scene" :layout="layout" :index="pos" :busy="busy" @closed="run(loadContext)"/>
      </ShotReferences>
      <div class="versions" ref="history">
      <div class="row"><h2>本镜选稿</h2><i/><button @click="context?.scrollTo(0,0)">回到参考</button></div>
      <label>适用模型<input list="prompt-models" v-model="model" maxlength="100" placeholder="留空设置默认稿" aria-label="适用模型"></label>
      <datalist id="prompt-models"><option v-for="m in models" :key="m" :value="m"/></datalist>
      <div class="paper">
        <small>{{target?explicit(track)?target+' 专用':target+' · 沿用默认':'默认采用'}}</small>
        <p><b>{{adopted?tag(adopted):'尚未选稿'}}</b></p>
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
      </div>
    </section>
  </fieldset>
  <PromptTemplates v-if="templates&&data" :values="values" @close="templates=false" @insert="insert"/>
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
.studio[open]{display:flex;flex-direction:column;width:100vw;height:100dvh;max-width:none;max-height:none;border-radius:0;background:#eeefeb}
.head{padding:10px 1.2vw;gap:8px}
.head h2{color:#f8d399;font-size:18px}
.path,.source{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.path{flex:1;min-width:90px;font-size:13px}
.film{display:flex;gap:7px;overflow-x:auto;flex:none;padding:10px 1.2vw;scrollbar-width:thin}
.film button{padding:4px 4px 2px;flex:1;min-width:96px;max-width:142px;font-size:12px}
.film .boundary{margin-left:9px;box-shadow:-7px 0 0 -5px #94ada6}
.film [aria-current=true]{background:var(--teal);border-color:var(--teal);color:white}
.film :deep(img),.film .missing{height:clamp(42px,6.5vh,76px);border-radius:3px;background:#f3f4f0;margin-bottom:2px;overflow:hidden}
.columns{border:0;display:grid;grid-template-columns:minmax(0,30fr) minmax(0,40fr) minmax(0,30fr);gap:12px;flex:1;padding:0 1.2vw 12px;margin:0;min-width:0;min-height:0;grid-template-rows:100%}
.columns>section,.columns>.sheet{overflow:auto;min-width:0;padding:14px;scrollbar-width:thin;background:white;border-radius:10px;border:1px solid var(--line)}
.versions{border-top:1px solid var(--line);margin-top:15px;padding-top:12px}
.versions label{margin-top:12px}
.paper,.version{background:#f8faf8;border:1px solid var(--line);padding:12px;margin:9px 0;border-radius:8px}
p{white-space:pre-wrap;overflow-wrap:anywhere}
.paper p{margin:5px 0}
.title{margin:17px 0 8px}
.head button,.versions button,.editor button,.editor input,.editor select,.paper button{padding:5px 8px;font-size:13px}
.editor{display:flex;flex-direction:column;gap:8px}
.editor>:not(textarea){flex:none}
.editor .row{gap:6px}
.editor button.image{padding:0;width:100%;overflow:hidden;background:#f1f0ec;cursor:zoom-in;border:0}
.image :deep(img),.image :deep(.missing){height:clamp(115px,22vh,320px);object-fit:contain}
.note{padding:7px 9px;background:#fff4df;color:#794914;max-height:92px;overflow:auto;white-space:pre-wrap;font-size:13px}
.note button{float:right;margin-left:8px}
.selection select{max-width:38%}
.choice small{color:var(--teal);font-weight:bold}
.choice .warn{color:#a25c18}
.metadata input{flex:1;min-width:75px}
.tools select{max-width:41%}
textarea{width:100%;resize:none;flex:1;min-height:140px;padding:12px 14px;font-size:16px;line-height:1.75;background:#f6faf8}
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
@media(max-height:850px){
  .columns>section,.columns>.sheet{padding:10px}
  .editor{gap:5px}
  .image :deep(img),.image :deep(.missing){height:17vh}
  .editor button,.editor select,.editor input{padding:3px 6px}
  .foot{padding-top:5px}
}
@media(max-width:1100px){
  .columns{grid-template-columns:26fr 44fr 30fr;gap:7px}
  .head{gap:5px}
  .head button{padding:4px 6px}
}
@media(max-width:900px){
  .columns{grid-template-columns:minmax(0,1fr) 37%;grid-template-rows:1fr 1fr}
  .editor{grid-area:1/1/3/2}
}
@media(max-width:680px){
  .columns{display:flex;flex-direction:column;overflow:auto}
  .columns>section,.columns>.sheet{flex:none}
  .columns>.sheet{max-height:42vh}
  .editor textarea{min-height:200px}
  .head{font-size:12px}
  .path{min-width:45%}
}
</style>
