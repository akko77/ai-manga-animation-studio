<script setup lang="ts">
import {computed,nextTick,ref,shallowRef} from 'vue'
import {request,number} from './layout'
import {description,type Book} from './books'
import {searchScenes,type SceneInfo} from './scenes'
import {episodeTitle,pageKey,parsePages,type Episode,type PlannedPage} from './episodes'

const props=defineProps<{active?:Episode,disabled:boolean,here?:PlannedPage,scene?:string,board?:boolean}>()
const emit=defineEmits<{use:[episode?:Episode],page:[page:PlannedPage],scene:[id:string]}>()
const dialog=ref<HTMLDialogElement>(),busy=ref(false),error=ref(''),notice=ref('')
const plans=ref<Episode[]>([]),books=ref<Book[]>([]),scenes=ref<SceneInfo[]>([])
const blank=():Episode=>({id:'',number:0,name:'',revision:0,pages:[],scenes:[]})
const draft=ref(blank()),baseline=ref(''),tab=ref<'pages'|'scenes'>('pages')
const source=ref(''),range=ref(''),query=ref('')
const insert=ref<'end'|'start'|'at'>('end'),insertAt=ref<number|''>('')
const entries=ref<HTMLElement>(),selected=ref(new Set<string>()),target=ref<number|''>('')
const previous=shallowRef<PlannedPage[]>()
let anchor=-1
const lastStart=computed(()=>draft.value.pages.length-selected.value.size+1)
const singleBook=computed(()=>draft.value.pages.every(p=>p.book===draft.value.pages[0].book))
const dirty=computed(()=>!!range.value.trim()||baseline.value!==JSON.stringify(draft.value))
const selectedBook=computed(()=>books.value.find(b=>b.id===source.value))
const sceneMap=computed(()=>new Map(scenes.value.map(s=>[s.id,s.title])))
const bookMap=computed(()=>new Map(books.value.map(b=>[b.id,[b.title,description(b)].filter(Boolean).join(' · ')])))
const available=computed(()=>searchScenes(scenes.value,query.value).filter(s=>!draft.value.scenes.includes(s.id)))
const rows=computed(()=>tab.value==='pages'
  ?draft.value.pages.map(p=>({key:pageKey(p),title:bookMap.value.get(p.book)+' · P'+p.page,current:!!props.here&&pageKey(p)===pageKey(props.here),hidden:false}))
  :draft.value.scenes.map(id=>({key:id,title:sceneMap.value.get(id)||'场景已在回收站',current:props.scene===id,hidden:!sceneMap.value.has(id)})))
const sceneCount=computed(()=>draft.value.scenes.filter(id=>sceneMap.value.has(id)).length)
function reset(plan?:Episode){
  draft.value=plan?{...plan,pages:[...plan.pages],scenes:[...plan.scenes]}:blank()
  baseline.value=JSON.stringify(draft.value)
  error.value=notice.value=range.value=query.value=''
  clearSelection()
  previous.value=undefined;insert.value='end';insertAt.value=''
  if(entries.value)entries.value.scrollTop=0
}
function discard(){
  return !busy.value&&(!dirty.value||confirm('放弃尚未保存的剧集规划？'))
}
function switchPlan(el:HTMLSelectElement){
  if(discard())reset(plans.value.find(e=>e.id===el.value))
  el.value=draft.value.id
}
function switchBook(el:HTMLSelectElement){
  if(!range.value.trim()||confirm('尚有未添加的页码。放弃这段输入并切换书籍？')){
    source.value=el.value;range.value=''
  }
  el.value=source.value
}
function close(exit=false){
  if(!discard())return
  if(exit)emit('use')
  dialog.value?.close()
}
async function work(task:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value=notice.value=''
  try{await task()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
function open(){
  reset()
  tab.value=props.board?'scenes':'pages'
  dialog.value?.showModal()
  work(async()=>{
    const data=await request('library')
    plans.value=data.episodes;scenes.value=data.scenes;books.value=data.books
    source.value=props.here?.book||books.value[0]?.id||''
    reset(plans.value.find(e=>e.id===props.active?.id)??plans.value[0])
  })
}
function clearSelection(){
  selected.value.clear();target.value='';anchor=-1
}
function togglePage(i:number,event:MouseEvent){
  const checked=(event.target as HTMLInputElement).checked
  const from=event.shiftKey&&anchor>=0?anchor:i
  for(let j=Math.min(from,i);j<=Math.max(from,i);j++){
    const key=rows.value[j].key
    if(checked)selected.value.add(key)
    else selected.value.delete(key)
  }
  anchor=i
  error.value=notice.value=''
}
function setPages(pages:PlannedPage[],index:number,message:string){
  if(pages.length===draft.value.pages.length&&pages.every((p,i)=>p===draft.value.pages[i])){
    error.value='';notice.value='顺序没有变化'
    return
  }
  previous.value=draft.value.pages
  draft.value.pages=pages
  if(!pages.length){insert.value='end';insertAt.value=''}
  clearSelection()
  error.value='';notice.value=message
  if(tab.value==='pages')nextTick(()=>entries.value?.children[index]?.scrollIntoView({block:'nearest'}))
}
function undoPages(){
  if(!previous.value)return
  const old=previous.value
  const first=old.findIndex((p,i)=>p!==draft.value.pages[i])
  setPages(old,Math.max(0,first),'已撤销上次用页修改')
  previous.value=undefined
}
function relocate(position:number|''){
  if(!position||!Number.isInteger(position)||position<1||position>lastStart.value){
    error.value='起始位置须为 1 到 '+lastStart.value+' 的整数'
    return
  }
  const moving:PlannedPage[]=[],rest:PlannedPage[]=[]
  for(const p of draft.value.pages){
    if(selected.value.has(pageKey(p)))moving.push(p)
    else rest.push(p)
  }
  rest.splice(position-1,0,...moving)
  setPages(rest,position-1,moving.length+' 页已移动，从第 '+position+' 位开始')
}
function addPages(here=false){
  error.value=notice.value=''
  try{
    const pages=here&&props.here?[props.here]:parsePages(range.value,selectedBook.value!.pages).map(page=>({book:source.value,page}))
    const keys=new Set(draft.value.pages.map(pageKey))
    const extra=pages.filter(p=>!keys.has(pageKey(p)))
    const list=draft.value.pages.slice()
    const pos=insert.value==='end'?list.length+1:insert.value==='start'?1:insertAt.value
    if(!pos||!Number.isInteger(pos)||pos<1||pos>list.length+1)throw new Error('插入位置须为 1 到 '+(list.length+1)+' 的整数')
    if(extra.length){
      list.splice(pos-1,0,...extra)
      setPages(list,pos-1,'新增 '+extra.length+' 页，从第 '+pos+' 位开始')
      insert.value='end';insertAt.value=''
    }else notice.value='这些页已在本集，勾选后可移动'
    if(!here)range.value=''
  }catch(e){error.value=(e as Error).message}
}
function addScene(id:string){
  draft.value.scenes.push(id)
  error.value=notice.value=''
}
function move(i:number,delta:number){
  const items=tab.value==='pages'?draft.value.pages.slice():draft.value.scenes
  if(!delta)items.splice(i,1)
  else [items[i],items[i+delta]]=[items[i+delta],items[i]]
  if(tab.value==='pages')setPages(items as PlannedPage[],i+delta,'')
  else notice.value=''
}
function save(openAt?:number){
  const clicked=openAt===undefined?undefined:draft.value[tab.value][openAt]
  if(range.value.trim()){
    addPages()
    if(error.value){tab.value='pages';return}
  }
  work(async()=>{
    const {id,revision,name,pages,scenes}=draft.value
    const plan:Episode=dirty.value||!id
      ?await request(id?'episodes/'+id:'episodes',id?'PUT':'POST',{name,pages,scenes,expected:revision})
      :draft.value
    emit('use',plan)
    dialog.value?.close()
    if(typeof clicked==='string')emit('scene',clicked)
    else if(clicked)emit('page',clicked)
  })
}
function remove(){
  const plan=draft.value
  if(!confirm('删除「'+episodeTitle(plan)+'」的选页和场景关联？此操作无法撤销。漫画、分格、场景与镜头都会保留。'))return
  work(async()=>{
    await request('episodes/'+plan.id+'?expected='+plan.revision,'DELETE')
    if(props.active?.id===plan.id)emit('use')
    dialog.value?.close()
  })
}
</script>
<template>
<button class="planner" :disabled="disabled||busy" aria-label="剧集规划" :title="active&&episodeTitle(active)" @click="open">
  剧集规划<span v-if="active"> · {{episodeTitle(active)}}</span>
</button>
<Teleport to="body">
<dialog ref="dialog" aria-label="剧集规划" @cancel.prevent="close()">
  <div class="row"><h2>剧集规划</h2><i/><button :disabled="busy" @click="close()">关闭</button></div>
  <fieldset :disabled="busy">
    <div class="row top">
      <select aria-label="选择剧集" :value="draft.id" @change="switchPlan($event.target as HTMLSelectElement)">
        <option value="">新建剧集 · 自动编号</option>
        <option v-for="e in plans" :key="e.id" :value="e.id">{{episodeTitle(e)}}</option>
      </select>
      <input v-model.trim="draft.name" maxlength="80" aria-label="剧集名称" placeholder="剧集名称（选填）">
      <button :disabled="!draft.id" @click="discard()&&reset()">＋ 新建剧集</button>
    </div>
    <div class="row tabs">
      <button :class="{solid:tab==='pages'}" @click="tab='pages';notice=error=''">本集用页 · {{draft.pages.length}}</button>
      <button :class="{solid:tab==='scenes'}" @click="tab='scenes';notice=error=''">本集场景 · {{sceneCount}}</button>
    </div>
    <div class="columns">
      <section v-if="tab==='pages'">
        <h2>从书库选页</h2>
        <template v-if="books.length">
          <select aria-label="选页书籍" :value="source" @change="switchBook($event.target as HTMLSelectElement)">
            <option v-for="b in books" :value="b.id" :key="b.id">{{bookMap.get(b.id)}} · {{b.pages}} 页</option>
          </select>
          <input aria-label="本集页码" v-model="range" placeholder="例如 1-5，8，12" @keydown.enter.prevent="addPages()">
          <div v-if="draft.pages.length" class="row placement">
            <label for="placement">添加位置</label>
            <select id="placement" v-model="insert">
              <option value="end">末尾</option>
              <option value="start">开头</option>
              <option value="at">指定位置</option>
            </select>
            <input v-if="insert==='at'" type="number" aria-label="插入位置" min="1" :max="draft.pages.length+1"
              v-model.number="insertAt" placeholder="序号" @keydown.enter.prevent="addPages()">
          </div>
          <button class="solid" :disabled="!range.trim()" @click="addPages()">添加页码</button>
          <button v-if="here" @click="addPages(true)">加入当前页 · P{{here.page}}</button>
          <small>按输入顺序加入，重复页会跳过。位置按本集列表序号计算。保存时会一并加入已填页码。</small>
        </template>
        <p v-else>先在漫画分格中导入一本书。</p>
      </section>
      <section v-else>
        <h2>已有场景</h2>
        <button v-if="scene&&sceneMap.has(scene)" :disabled="draft.scenes.includes(scene)" @click="addScene(scene)">加入当前场景</button>
        <input type="search" v-model="query" aria-label="筛选已有场景" placeholder="页码、卷号或场景名">
        <small>同一场景可用于多集。编辑镜头时各集共享变更。</small>
        <div class="choices">
          <button v-for="s in available" :key="s.id" @click="addScene(s.id)">＋ {{s.title}}</button>
          <small v-if="!available.length">没有可添加的匹配场景</small>
        </div>
      </section>
      <section class="list">
        <div v-if="tab==='pages'&&(rows.length||previous)" class="row order">
          <template v-if="selected.size">
            <b>已选 {{selected.size}} 页</b>
            <button @click="relocate(1)">置顶</button>
            <button @click="relocate(lastStart)">置底</button>
            <i/>
            <label>移到第<input type="number" aria-label="移动到位置" v-model.number="target"
              min="1" :max="lastStart" @keydown.enter.prevent="relocate(target)">位</label>
            <button class="solid" @click="relocate(target)">移动</button>
            <button @click="clearSelection();error=''">取消选择</button>
          </template>
          <template v-else>
            <b>制作顺序</b><i/>
            <button v-if="singleBook&&rows.length>1" @click="setPages(draft.pages.slice().sort((a,b)=>a.page-b.page),0,'已按页码升序排列')">按页码升序</button>
            <button :disabled="!previous" @click="undoPages">撤销上一步</button>
          </template>
        </div>
        <small>{{tab==='pages'?'勾选可批量移动，按住 Shift 连选。':'按制作顺序排列。'}}点击名称可保存并打开。</small>
        <p v-if="!rows.length" class="empty">{{tab==='pages'?'从左侧添加漫画页':'可加入已有场景，也可以先选页再去分格建场。'}}</p>
        <div class="entries" ref="entries">
          <div class="entry" v-for="(r,i) in rows" :key="r.key" :class="{current:r.current,chosen:selected.has(r.key)}">
            <input v-if="tab==='pages'" type="checkbox" :aria-label="'选择第 '+(i+1)+' 位 · '+r.title"
              :checked="selected.has(r.key)" @click="togglePage(i,$event)">
            <small>{{number(i)}}</small>
            <button class="label" :disabled="r.hidden" @click="save(i)">{{r.title}}</button>
            <button aria-label="上移" :disabled="!i" @click="move(i,-1)">↑</button>
            <button aria-label="下移" :disabled="i===rows.length-1" @click="move(i,1)">↓</button>
            <button @click="move(i,0)">移出</button>
          </div>
        </div>
      </section>
    </div>
    <div v-if="error" role="alert">{{error}}</div>
    <div class="row">
      <button v-if="draft.id" class="danger" @click="remove">删除剧集</button>
      <small>{{busy?'处理中…':notice}}</small><i/>
      <button v-if="active" @click="close(true)">退出剧集</button>
      <button class="solid" @click="save()">保存并使用</button>
    </div>
  </fieldset>
</dialog>
</Teleport>
</template>
<style scoped>
.planner{max-width:210px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
dialog{width:min(920px,96vw)}
fieldset{border:0;min-width:0;margin:14px 0 0;padding:0}
.top>*{flex:1}.top button{flex:0 0 auto}
.tabs{margin:16px 0 10px}.tabs button{flex:1}
.columns{display:grid;grid-template-columns:2fr 3fr;gap:12px;margin-bottom:15px}
section{background:#f3f6f4;border-radius:9px;display:flex;flex-direction:column;gap:10px;padding:14px;min-width:0;height:clamp(345px,50vh,540px);overflow:auto}
.list{background:white;border:1px solid var(--line)}
.placement select{flex:1}
.placement input{width:85px}
.order{gap:6px;font-size:13px;min-height:34px}
.order button,.order input{padding:5px 8px}
.order label{display:flex;align-items:center;gap:4px}
.order input{width:66px}
.entries,.choices{overflow:auto;overscroll-behavior:contain}
.entry input{width:16px;height:16px;accent-color:var(--teal);cursor:pointer;flex-shrink:0}
.entry.chosen{background:#e1eeff}
.entry{display:flex;align-items:center;gap:4px;padding:5px;border-bottom:1px solid var(--line)}
.entry button{padding:5px 8px;font-size:13px;flex-shrink:0}
.entry .label{flex:1;background:transparent;border:0}
.label,.choices button{text-align:left;overflow-wrap:anywhere}
.choices button{display:block;width:100%;margin-bottom:6px}
.empty{margin:auto;text-align:center;color:#637570}
@media(max-width:650px){.columns{grid-template-columns:1fr}section{height:auto;max-height:38vh}.top{display:grid}}
</style>
