<script setup lang="ts">
import ProjectNav from './ProjectNav.vue'
import EpisodePlanner from './EpisodePlanner.vue'
import type {Episode,PlannedPage} from './episodes'
import {pref} from './projects'
import {ref,computed,onMounted,nextTick,watch} from 'vue'
import {copy,number,rangeOf,makeGroup,merge,isContinuous,movement,request} from './layout'
import type {Scene,Layout,Focus,Group} from './layout'
import Still from './Still.vue'
import Reader from './Reader.vue'
import CompareReader from './CompareReader.vue'
import ShotMaterials from './ShotMaterials.vue'
import PromptDesk from './PromptDesk.vue'
import GenerationDesk from './GenerationDesk.vue'
import SceneTools,{type SceneInfo} from './SceneTools.vue'

const comparing=ref(false)
const workbench=ref<InstanceType<typeof PromptDesk>>()
const materials=ref<InstanceType<typeof ShotMaterials>>()
const generation=ref<InstanceType<typeof GenerationDesk>>()
const reading=ref(false)
const restoring=ref(localStorage.getItem(pref('view'))==='reader')
watch(reading,value=>localStorage.setItem(pref('view'),value?'reader':'board'))
const scenes=ref<SceneInfo[]>([])
const episode=ref<Episode>()
let episodeId=localStorage.getItem(pref('episode'))||''
const startPage=ref<PlannedPage>()
const onlyEpisode=ref(false)
const inEpisode=computed(()=>{
  const map=new Map(scenes.value.map(s=>[s.id,s]))
  return (episode.value?.scenes??[]).flatMap(id=>map.get(id)??[])
})
const visibleScenes=computed(()=>onlyEpisode.value?inEpisode.value:scenes.value)
function useEpisode(e?:Episode){
  episode.value=e
  episodeId=e?.id||''
  localStorage.setItem(pref('episode'),episodeId)
  onlyEpisode.value=false
}
function openPage(p:PlannedPage){
  startPage.value=p
  reading.value=true
}
function toggleEpisode(){
  onlyEpisode.value=!onlyEpisode.value
  if(onlyEpisode.value&&!inEpisode.value.some(s=>s.id===currentScene.value))changeScene(inEpisode.value[0].id)
}
function renamed(info:SceneInfo){
  scenes.value=scenes.value.map(s=>s.id===info.id?info:s)
  status.value='场景名称已保存'
}
const currentScene=ref(localStorage.getItem(pref('scene'))||'')
let api=''
const title=computed(()=>scenes.value.find(s=>s.id===currentScene.value)?.title||'')
async function chooseScene(id:string,sid?:string){
  const data=await request('library')
  scenes.value=data.scenes
  episode.value=data.episodes.find((e:Episode)=>e.id===episodeId)
  currentScene.value=scenes.value.some(s=>s.id===id)?id:scenes.value[0]?.id||''
  if(!inEpisode.value.some(s=>s.id===currentScene.value))onlyEpisode.value=false
  api='scenes/'+currentScene.value+'/'
  localStorage.setItem(pref('scene'),currentScene.value)
  if(sid)selected.value=sid
  side.value='board'
}
function changeScene(id:string,sid?:string){
  return run(async()=>{
    await chooseScene(id,sid)
    reading.value=!sid&&(restoring.value||(!currentScene.value&&localStorage.getItem(pref('view'))!=='board'))
  },sid?'分格已加入镜头编排':'已读取本地数据')
}
const emptyScene=():Scene=>({layoutRevision:0,cards:[],groups:[],shots:[],snapshots:[],undoId:null})
const scene=ref<Scene>(emptyScene())
const shots=computed(()=>scene.value.shots)
const cards=computed(()=>Object.fromEntries(scene.value.cards.map(c=>[c.id,c])))
const groups=computed(()=>scene.value.groups.map(g=>({...g,span:rangeOf(scene.value,g.id)}))
  .sort((a,b)=>a.span[0]-b.span[0])
  .map((g,i)=>({...g,label:g.name||'第 '+number(i)+' 组'})))
const selected=ref(localStorage.getItem(pref('selected'))||'')
const index=computed(()=>shots.value.findIndex(s=>s.id===selected.value))
const active=computed(()=>cards.value[selected.value])
const comparable=computed(()=>shots.value.flatMap((s,i)=>{
  const c=cards.value[s.id]
  return c.page?[{id:s.id,book:c.book||'sample',page:c.page,index:i}]:[]
}))
const group=computed(()=>groups.value.find(g=>g.id===shots.value[index.value]?.groupId))
const groupName=(id:string|null)=>groups.value.find(g=>g.id===id)?.label??'未分组'
const shotTitle=(i:number)=>cards.value[shots.value[i].id].title||'镜头 '+number(i)
const status=ref('连接本地数据库…'),error=ref(''),busy=ref(false)
const dragging=ref(-1),line=ref(-1),strip=ref<HTMLElement>(),dialog=ref<HTMLDialogElement>()
const mode=ref(''),focus=ref<Focus>({x:50,y:50,mode:'cover'})
const start=ref(0),end=ref(0),target=ref(0),name=ref(''),note=ref('')
const gid=ref<string|null>(null)
const side=ref('board')
const moveOptions=computed(()=>index.value<0?[]:movement(scene.value,index.value,target.value).options)
const sourceWillEmpty=computed(()=>group.value && group.value.span[0]===group.value.span[1] && gid.value!==group.value.id)
const canSplit=computed(()=>group.value && index.value>group.value.span[0]&&!group.value.locked)
const nextGroup=computed(()=>groups.value.find(g=>g.span[0]===(group.value?.span[1]??-2)+1))
function select(id:string,keyboard=false) {
  selected.value=id
  localStorage.setItem(pref('selected'),id)
  nextTick(()=>{
    const b=strip.value?.querySelector<HTMLElement>('.selected .thumb')
    b?.scrollIntoView({inline:'nearest',block:'nearest'})
    if(keyboard)b?.focus({preventScroll:true})
  })
}
async function load(){
  const data:Scene=currentScene.value?await request(api+'layout'):emptyScene()
  scene.value=data
  select(data.shots.some(s=>s.id===selected.value)?selected.value:data.shots[0]?.id||'')
}
async function run(work:()=>Promise<unknown>,msg:string){
  if(busy.value)return
  busy.value=true;error.value=''
  try {
    await work();await load();status.value=msg;dialog.value?.close()
  } catch(e) {error.value=e instanceof Error?e.message:String(e)}
  finally {busy.value=false}
}
const reload=()=>changeScene(currentScene.value)
function insertOriginal(){
  if(!confirm(selected.value?'在当前镜头后插入一个没有原格的镜头？':'在本场景添加一个没有原格的镜头？'))return
  run(async()=>{
    const result=await request(api+'original?expected='+scene.value.layoutRevision+'&after='+encodeURIComponent(selected.value),'POST')
    selected.value=result.id
  },'已添加原创补镜，可在本镜素材中填写说明')
}
onMounted(reload)
function back(){
  startPage.value=undefined
  restoring.value=false
  reading.value=false
}
function added(id:string,sid?:string){
  startPage.value=undefined
  restoring.value=false
  changeScene(id,sid)
}
const op=()=>({operationId:crypto.randomUUID(),expectedRevision:scene.value.layoutRevision})
function save(layout:Layout,msg='编排已保存'){
  layout.groups=layout.groups.filter(g=>layout.shots.some(s=>s.groupId===g.id))
  if(!isContinuous(layout)){error.value='操作会拆开原组，请先在分界处拆分。';return}
  return run(()=>request(api+'layout','PUT',{...op(),...layout}),msg)
}
function undo(){
  run(()=>request(api+'layout/undo','POST',{...op(),targetChangeId:scene.value.undoId}),'已撤销最近一次编排')
}
function snapshot(){
  run(()=>request(api+'snapshots?expected='+scene.value.layoutRevision,'POST'),'已保存独立顺序快照')
  side.value='history'
}
function open(kind:string){
  error.value='';mode.value=kind;dialog.value?.showModal()
}
function changeTarget(i:number){
  target.value=i;gid.value=shots.value[i].groupId
}
function move(i:number,explicit=false){
  if(busy.value||i<0||i>=shots.value.length)return
  changeTarget(i)
  if(explicit||shots.value[i].groupId!==shots.value[index.value].groupId)open('移动镜头')
  else if(i!==index.value)commitMove()
}
function commitMove(){
  const {layout,shot}=movement(scene.value,index.value,target.value)
  shot.groupId=gid.value
  save(layout,'已移动 '+shot.id)
}
function nav(e:KeyboardEvent,i:number){
  const distance=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0
  if(!distance||busy.value)return
  e.preventDefault()
  if(e.altKey)move(i+distance)
  else if(shots.value[i+distance])select(shots.value[i+distance].id,true)
}
function drag(e:DragEvent,i:number){
  select(shots.value[i].id)
  dragging.value=i
  e.dataTransfer!.setData('text/plain',selected.value)
  e.dataTransfer!.effectAllowed='move'
}
function over(e:DragEvent,i:number){
  if(dragging.value<0)return
  e.preventDefault()
  const rect=(e.currentTarget as HTMLElement).getBoundingClientRect()
  line.value=i+(e.clientX>rect.left+rect.width/2?1:0)
  const track=strip.value!,box=track.getBoundingClientRect()
  if(e.clientX<box.left+44)track.scrollLeft-=15
  if(e.clientX>box.right-44)track.scrollLeft+=15
}
function resetDrag(){dragging.value=-1;line.value=-1}
function drop(){
  if(dragging.value<0||line.value<0)return
  const i=line.value-(line.value>dragging.value?1:0)
  resetDrag();move(i)
}
function splitHere(){
  if(!canSplit.value)return
  const layout=copy(scene.value)
  const right=makeGroup('')
  layout.groups.push(right)
  for(let i=index.value;i<=group.value!.span[1];i++)layout.shots[i].groupId=right.id
  save(layout,'已从本镜拆分，可撤销')
}
function editGroup(kind:string){
  const g=group.value
  name.value=kind==='编辑动作组'?g!.name:''
  note.value=kind==='编辑动作组'?g!.note:''
  start.value=kind==='编辑动作组'?g!.span[0]:index.value
  end.value=kind==='新建动作组'?index.value:g!.span[1]
  open(kind)
}
function commitGroup(){
  const layout=copy(scene.value)
  if(start.value>end.value){error.value='起始镜头不能晚于结束镜头';return}
  const editing=mode.value==='编辑动作组'
  const g=editing?layout.groups.find(x=>x.id===group.value!.id)!:makeGroup(name.value)
  if(!editing)layout.groups.push(g)
  g.name=name.value.trim();g.note=note.value
  layout.shots.forEach((s,i)=>{
    if(i>=start.value&&i<=end.value)s.groupId=g.id
    else if(s.groupId===g.id)s.groupId=null
  })
  const gone=scene.value.groups.filter(x=>!layout.shots.some(s=>s.groupId===x.id))
  if(gone.length&&!confirm('以下空组将归档，可撤销：'+gone.map(x=>groupName(x.id)).join('、')))return
  save(layout)
}
function modifyGroup(action:string){
  const layout=copy(scene.value)
  const g=layout.groups.find(x=>x.id===group.value!.id)!
  if(action==='lock')g.locked=!g.locked
  if(action==='merge'){
    if(!confirm('合并到当前组并保留两组备注？'))return
    merge(layout,g.id,nextGroup.value!.id)
  }
  if(action==='remove'){
    if(!confirm('解散该组并保留所有镜头？'))return
    layout.shots.forEach(s=>{if(s.groupId===g.id)s.groupId=null})
  }
  save(layout)
}
function boundary(g:Group,idx:number,d:number){
  const other=groups.value[idx+1]
  const edge=rangeOf(scene.value,g.id)[1]
  const layout=copy(scene.value)
  layout.shots[d>0?edge+1:edge].groupId=d>0?g.id:other.id
  save(layout,'已调整两组分界')
}
function saveFocus(){
  const card=active.value
  run(()=>request('shots/'+card.id+'/thumbnail','PATCH',{sourceLinkId:card.sourceLinkId,
    expectedRevision:card.focusRevision,...focus.value}),'缩略图已保存')
}
function pan(e:PointerEvent){
  if(!e.buttons)return
  const el=e.currentTarget as HTMLElement
  el.setPointerCapture(e.pointerId)
  const r=el.getBoundingClientRect()
  const pct=(n:number)=>Math.round(Math.max(0,Math.min(100,n*100)))
  focus.value.x=pct((e.clientX-r.left)/r.width);focus.value.y=pct((e.clientY-r.top)/r.height)
}
type Recycled={scene:string,sid:string,title:string,revision:number,source:string|null,count:number}
const deleting=computed(()=>mode.value==='删除场景'||mode.value==='删除镜头')
const trash=ref<Recycled[]>([])
async function showTrash(){
  if(busy.value)return
  busy.value=true
  try{
    trash.value=await request('recycle')
    open('回收站')
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
function recycle(item?:Recycled){
  const id=item?.scene??currentScene.value
  const sid=item?.sid??(mode.value==='删除镜头'?selected.value:'')
  const expectedRevision=item?.revision??scene.value.layoutRevision
  const nearby=shots.value[index.value+1]??shots.value[index.value-1]
  run(async()=>{
    await request('scenes/'+id+'/recycle','POST',{sid,expectedRevision,restore:!!item})
    await chooseScene(id,item?sid:(sid?nearby?.id:undefined))
  },(sid?'镜头':'场景')+(item?'已恢复':'已移入回收站'))
}
function submit(){
  if(deleting.value)recycle()
  else if(mode.value==='移动镜头')commitMove()
  else if(mode.value==='调整缩略图')saveFocus()
  else commitGroup()
}
</script>
<template>
<Reader v-if="reading" :sceneId="currentScene" :target="active" :resume-view="restoring" :revision="scene.layoutRevision"
  :episode="episode" :startPage="startPage" @use="useEpisode" @scene="added"
  :sceneTitle="title" @scenes="scenes=$event" @back="back" @added="added"/>
<template v-else>
<header><ProjectNav :busy="busy" :shot="active?.id" :original="!active?.page"/><button :disabled="busy" @click="reading=true">漫画分格</button>
  <EpisodePlanner board :active="episode" :scene="currentScene" :disabled="busy" @use="useEpisode" @page="openPage" @scene="changeScene"/>
  <button :disabled="busy||!active?.page" @click="comparing=true">对照阅读</button><span>镜头编排</span><i/>
  <small role="status">{{busy?'正在保存…':status}} · v{{scene.layoutRevision}}</small>
  <button id="undo" :disabled="!scene.undoId||busy" @click="undo">↶ 撤销编排</button>
  <button class="accent" :disabled="busy||!shots.length" @click="snapshot">保存顺序快照</button>
</header>
<main>
  <div v-if="error" role="alert">{{error}}　<button @click="reload">重新加载</button></div>
  <div v-if="currentScene" class="row"><select aria-label="切换场景" :value="currentScene" :disabled="busy" style="max-width:350px;font-weight:bold" @change="changeScene(($event.target as HTMLSelectElement).value)">
    <option v-for="s in visibleScenes" :key="s.id" :value="s.id">{{s.title}}</option>
  </select>
  <template v-if="episode">
    <button :disabled="busy||!inEpisode.length" :class="{current:onlyEpisode}" @click="toggleEpisode">{{onlyEpisode?'显示全部场景':'只看本集 · '+inEpisode.length}}</button>
    <small v-if="!onlyEpisode">{{episode.scenes.includes(currentScene)?'本集场景':'未归入本集'}}</small>
  </template>
  <SceneTools :scenes="visibleScenes" :active="currentScene" :busy="busy" @choose="changeScene" @renamed="renamed" @remove="open('删除场景')" @trash="showTrash"/>
  <small>{{shots.length}} 镜 · {{groups.length}} 组</small>
  <button :disabled="busy" @click="insertOriginal">＋ 原创补镜</button>
  <button v-if="active" :disabled="busy" @click="materials?.open(true)">场景素材</button>
  <button v-if="active" class="accent" :disabled="busy" @click="workbench?.open()">分镜工作台</button>
  <GenerationDesk ref="generation" v-if="shots.length" :busy="busy" :scene="currentScene" :layout="scene" :index="index"/>
    <i/><small>拖动 ⠿ 换序　·　← → 切镜　·　Alt + ← → 移动</small></div>
  <div v-else class="box row">
    <h2>暂无场景</h2><span>从漫画分格新建场景，或从回收站恢复。</span>
    <button :disabled="busy" @click="showTrash">回收站</button>
  </div>
  <section v-if="shots.length" class="rail" ref="strip" aria-label="镜头顺序">
    <article v-for="(s,i) in shots" :key="s.id" :data-id="s.id"
      :class="{selected:s.id===selected,insert:line===i,append:line===shots.length&&i===shots.length-1}"
      @dragover="over($event,i)" @drop.prevent="drop" @dragend="resetDrag">
      <div class="handle" :draggable="!busy" @dragstart="drag($event,i)" title="拖动调整顺序">
        ⠿ {{number(i)}} <i/> {{s.id.slice(0,5)}}
      </div>
      <button class="thumb" :disabled="busy" @keydown="nav($event,i)" @click="select(s.id)">
        <Still v-if="cards[s.id].page" :key="cards[s.id].crop" :asset="s.id" :alt="s.id" :focus="cards[s.id].focus"/>
        <div v-else class="missing">原创补镜</div>
        <span>{{shotTitle(i)}}</span>
      </button>
      <small :title="groupName(s.groupId)">{{groupName(s.groupId)}}</small>
    </article>
  </section>
  <div v-if="currentScene&&!shots.length" class="box">暂无镜头。可以从漫画分格追加，或从回收站恢复。 <button :disabled="busy" @click="showTrash">回收站</button></div>
  <div v-else-if="active" class="workspace">
    <section class="box original">
      <div class="row"><h2>原作上下文</h2><i/><small v-if="active.page">P.{{active.page}}</small>
        <button v-if="active.book" @click="reading=true">查看原页</button></div>
      <Still v-if="active.page" :asset="active.pageKey||'p'+active.page" alt="漫画整页"/>
      <p v-else class="detail">原创补镜没有漫画原页。可从「漫画分格」补充来源或替换主关键帧。</p>
    </section>
    <section class="box center">
      <div class="row"><small>{{active.id}}</small><h2>{{shotTitle(index)}}</h2><i/><small>{{active.region}}</small></div>
      <div class="stage">
        <Still v-if="active.page" :asset="selected" :alt="shotTitle(index)"/>
        <div v-else class="missing"><h2>原创补镜</h2>可直接添加台词和参考素材</div>
      </div>
      <div class="row"><small>{{active.source}}</small><i/>
        <ShotMaterials ref="materials" :scene="currentScene" :layout="scene" :index="index" :busy="busy" @select="select" @reader="reading=true"/>
        <PromptDesk ref="workbench" :scene="currentScene" :title="title" :layout="scene" :index="index" :busy="busy"
          :episode="episode?.scenes.includes(currentScene)?episode:undefined" @select="select" @assemble="generation?.open(true)"/>
      </div>
      <div class="row buttons">
        <button id="left" :disabled="busy||index===0" @click="move(index-1)">← 左移</button>
        <button id="right" :disabled="busy||index===shots.length-1" @click="move(index+1)">右移 →</button>
        <button :disabled="busy" @click="move(index,true)">移至…</button>
        <button :disabled="busy||!active.page" @click="focus={...active.focus};open('调整缩略图')">调整缩略图</button>
        <button class="danger" :disabled="busy||group?.locked" :title="group?.locked?'请先解锁组界':''" @click="open('删除镜头')">删除镜头</button>
      </div>
      <div class="detail"><small>所在动作组</small><h2>{{group?.label??'未分组'}} {{group?.locked?' · 已锁定':''}}</h2>
        <p>{{group?.note||'可以为动作组记录前一镜的收尾姿势、下一镜的起始动作。'}}</p></div>
    </section>
    <aside class="box">
      <div class="row tabs"><button :class="{solid:side==='board'}" @click="side='board'">动作组</button>
        <button :class="{solid:side==='history'}" @click="side='history'">快照 · {{scene.snapshots.length}}</button></div>
      <template v-if="side==='board'">
        <div class="groups" v-for="(g,i) in groups" :key="g.id">
          <button class="group" :class="{current:g.id===group?.id}" @click="select(shots[g.span[0]].id)">
            <strong>{{g.label}}</strong><i/><small>{{g.locked?'锁定 · ':''}}{{number(g.span[0])}}–{{number(g.span[1])}}</small>
          </button>
          <div class="row boundary" v-if="groups[i+1]?.span[0]===g.span[1]+1">
            <button :disabled="busy||g.locked||groups[i+1].locked||g.span[0]===g.span[1]" @click="boundary(g,i,-1)">←</button>
            <small>移动分界</small>
            <button :disabled="busy||g.locked||groups[i+1].locked||groups[i+1].span[0]===groups[i+1].span[1]" @click="boundary(g,i,1)">→</button>
          </div>
        </div>
        <div class="actions">
          <button class="solid" :disabled="busy" @click="editGroup('新建动作组')">＋ 新建组</button>
          <button :disabled="busy||!group" @click="editGroup('编辑动作组')">编辑当前组</button>
          <button :disabled="busy||!canSplit" @click="splitHere">从本镜拆分</button>
          <button :disabled="busy||!nextGroup||nextGroup.locked||group?.locked" @click="modifyGroup('merge')">合并下一组</button>
          <button :disabled="busy||!group" @click="modifyGroup('lock')">{{group?.locked?'解锁':'锁定'}}组界</button>
          <button :disabled="busy||!group||group.locked" @click="modifyGroup('remove')">解散当前组</button>
        </div>
        <small>锁定组界后，组内仍可换序。移动分界只调整相邻组的成员。</small>
      </template>
      <template v-else>
        <p v-if="!scene.snapshots.length">保存一份当前镜头顺序，供后续调整时对照。</p>
        <div v-for="item in scene.snapshots" class="detail" :key="item.id">
          <b>#{{item.id}} · v{{item.revision}}</b> <small>{{item.created}} UTC</small>
          <p>{{item.shots.map(s=>s.id).join(' › ')}}</p>
        </div>
      </template>
    </aside>
  </div>
</main>
<dialog ref="dialog" :aria-label="mode==='回收站'?mode:'编辑编排'">
  <template v-if="mode==='回收站'">
    <div class="row"><h2>回收站</h2><i/><button :disabled="busy" @click="dialog?.close()">关闭</button></div>
    <div v-if="error" role="alert">{{error}}</div>
    <p v-if="!trash.length">回收站为空。</p>
    <template v-else>
      <small>恢复场景后，可再找回其中单独删除的镜头。</small>
      <div v-for="item in trash" :key="item.scene+':'+item.sid" class="detail">
        <strong>{{item.title}}</strong>
        <p v-if="item.sid">{{item.source}} · {{item.sid}}</p>
        <div class="row"><small>{{item.sid?'单个镜头':item.count+' 个镜头'}}</small><i/>
          <button :disabled="busy" @click="recycle(item)">{{item.sid?'恢复镜头':'恢复场景'}}</button>
        </div>
      </div>
    </template>
  </template>
  <form v-else @submit.prevent="submit">
    <h2>{{mode}}<template v-if="!deleting"> · {{selected}}</template></h2>
    <div v-if="error" role="alert">{{error}}</div>
    <template v-if="deleting">
      <p v-if="mode==='删除场景'">将「{{title}}」移入回收站？包含 {{shots.length}} 个镜头、{{groups.length}} 个动作组。</p>
      <p v-else-if="active">将「{{shotTitle(index)}}」移入回收站？<br>{{active.source}}</p>
      <small>原漫画、分格和快照都会保留。可从回收站恢复。</small>
    </template>
    <template v-else-if="mode==='移动镜头'">
      <label>移动后顺序<select :value="target" @change="changeTarget(Number(($event.target as HTMLSelectElement).value))">
        <option v-for="(_,i) in shots" :key="i" :value="i">第 {{number(i)}} 镜</option></select></label>
      <label>移入<select v-model="gid"><option v-for="id in moveOptions" :key="id??'null'" :value="id">{{groupName(id)}}</option></select></label>
      <p v-if="sourceWillEmpty">原组将变空并归档，可撤销。</p>
    </template>
    <template v-else-if="mode==='调整缩略图'">
      <div class="focus" @pointerdown="pan" @pointermove="pan">
        <Still :asset="selected" :alt="selected" :focus="focus"/>
      </div>
      <small>在图上拖动焦点。填满时，超出卡片的方向可平移。</small>
      <label>显示方式<select v-model="focus.mode"><option value="cover">填满卡片</option><option value="contain">适应全图</option></select></label>
      <label>水平<input type="range" v-model.number="focus.x"></label>
      <label>垂直<input type="range" v-model.number="focus.y"></label>
      <button type="button" @click="focus={x:50,y:50,mode:'cover'}">重置居中</button>
    </template>
    <template v-else>
      <label v-if="mode==='编辑动作组'">组名（选填）<input v-model.trim="name" placeholder="留空使用自动编号" maxlength="60"></label>
      <div class="row">
        <label>从<select v-model="start" :disabled="mode==='编辑动作组'&&group?.locked">
          <option v-for="(s,i) in shots" :key="s.id" :value="i">{{number(i)}} · {{s.id}}</option></select></label>
        <label>至<select v-model="end" :disabled="mode==='编辑动作组'&&group?.locked">
          <option v-for="(s,i) in shots" :key="s.id" :value="i">{{number(i)}} · {{s.id}}</option></select></label>
      </div>
      <label v-if="mode==='编辑动作组'">衔接备注（选填）<textarea v-model="note" rows="4" maxlength="3000"></textarea></label>
    </template>
    <div class="row"><i/><button type="button" @click="dialog?.close();error=''">取消</button>
      <button v-if="deleting" class="danger" type="submit" :disabled="busy">确认删除</button>
      <button v-else class="solid" type="submit" :disabled="busy">保存</button></div>
  </form>
</dialog>
<CompareReader v-if="comparing && active" :main-id="active.book||'sample'" :start-page="active.page"
  :positions="comparable" :shot-index="comparable.findIndex(s=>s.id===selected)" @close="comparing=false"/>
</template>
</template>
