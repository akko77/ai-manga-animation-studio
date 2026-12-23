<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref} from 'vue'
import {request} from './layout'
import {apiRoot} from './projects'
import {pageKey,type PlannedPage} from './episodes'
import type {Book} from './books'
import PageView from './PageView.vue'
import Still from './Still.vue'
import LineImport from './LineImport.vue'
import CompareReader from './CompareReader.vue'

type Shot=PlannedPage & {id:string,title:string}
type Text={language:string,text:string}
export type Line=Text & {kind:string,role:string,speaker:string,offscreen:boolean,emotion:string,note:string,
  subtitle:string,translations:Text[],pages:PlannedPage[],shots:string[]}
type Entry={id:string,revision:number,position:number|null,archived:boolean,line:Line,
  first:number,last:number,source:string|null}
type Desk={items:Entry[],roles:{id:string,name:string}[],books:Book[],sample:number[],shots:Shot[]}
const props=defineProps<{here?:PlannedPage,shot?:string}>()
const emit=defineEmits<{close:[]}>()
const dialog=ref<HTMLDialogElement>(),history=ref<HTMLDialogElement>(),editor=ref<HTMLElement>()
const importing=ref(false),comparing=ref(false),busy=ref(false),error=ref(''),notice=ref('')
const data=ref<Desk>({items:[],roles:[],books:[],sample:[],shots:[]})
const shotMap=computed(()=>new Map(data.value.shots.map(s=>[s.id,s])))
const names=computed(()=>new Map(data.value.roles.map(r=>[r.id,r.name])))
const book=ref(''),page=ref(1),shot=ref('')
const volume=computed(()=>data.value.books.find(b=>b.id===book.value))
const sample=computed(()=>book.value==='sample')
const here=computed(()=>({book:book.value,page:page.value}))
const src=computed(()=>!book.value?'':sample.value?apiRoot+'media/p'+page.value:apiRoot+'books/'+book.value+'/'+page.value+'/image')
const pageShots=computed(()=>data.value.shots.filter(s=>samePage(s)||!s.page&&!book.value))
const booksById=computed(()=>new Map(data.value.books.map(b=>[b.id,b.title])))
const pageName=(p:PlannedPage)=>(booksById.value.get(p.book)||'示例')+' · P'+p.page
const samePage=(p:PlannedPage)=>p.book===book.value&&p.page===page.value
function go(p:PlannedPage,sid=''){
  book.value=p.book;page.value=p.page;shot.value=sid
  if(!sid&&scope.value==='本镜')scope.value='本页'
}
const query=ref(''),scope=ref('全部')
const count=computed(()=>data.value.items.filter(i=>!i.archived).length)
const who=(l:Line)=>names.value.get(l.role)||l.speaker||l.kind
const matches=computed(()=>{
  const q=query.value.trim().toLowerCase()
  return data.value.items.filter(i=>{
    if(i.archived!==(scope.value==='已归档'))return false
    const l=i.line
    if(scope.value==='待整理'&&l.kind!=='待整理')return false
    if(scope.value==='待关联'&&(l.pages.length||l.shots.length))return false
    if(scope.value==='本镜'&&!l.shots.includes(shot.value))return false
    if(scope.value==='本页'&&!l.pages.some(samePage)&&!l.shots.some(s=>{
      const card=shotMap.value.get(s)
      return card&&samePage(card)
    }))return false
    return !q||[who(l),l.kind,l.text,l.emotion,l.note,l.subtitle,i.source,...l.translations.map(t=>t.text)]
      .join(' ').toLowerCase().includes(q)
  })
})
function blank():Line{
  return {kind:'对白',role:'',speaker:'',offscreen:false,emotion:'',text:'',language:'',subtitle:'',note:'',
    translations:[],pages:book.value?[here.value]:[],shots:shot.value?[shot.value]:[]}
}
const current=ref<Entry>(),line=ref<Line>(blank()),position=ref<number>(),initial=ref('')
const snapshot=computed(()=>JSON.stringify([line.value,position.value]))
const dirty=computed(()=>!!initial.value&&snapshot.value!==initial.value)
const archived=computed(()=>!!current.value?.archived)
const canSave=computed(()=>dirty.value&&!!line.value.text.trim()&&line.value.translations.every(t=>t.text.trim()))
const nextLine=computed(()=>{
  const i=matches.value.findIndex(entry=>entry.id===current.value?.id)
  return i<0?undefined:matches.value[i+1]
})
const onPage=computed(()=>line.value.pages.some(samePage))
const onShot=computed(()=>line.value.shots.includes(shot.value))
function canLeave(){return !dirty.value||confirm('放弃当前台词未保存的修改？')}
function prevent(e:BeforeUnloadEvent){if(dirty.value||busy.value||importing.value)e.preventDefault()}
function close(){
  if(!busy.value&&canLeave())emit('close')
}
function select(item?:Entry){
  current.value=item
  line.value=item?JSON.parse(JSON.stringify(item.line)):blank()
  position.value=item?.position??count.value+1
  initial.value=snapshot.value
  notice.value=error.value=''
  editor.value?.scrollTo(0,0)
  nextTick(()=>dialog.value?.querySelector('.cue.current')?.scrollIntoView({block:'nearest'}))
}
async function work(fn:()=>Promise<void>){
  if(busy.value)return
  busy.value=true
  error.value=notice.value=''
  try{await fn()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function load(id?:string){
  data.value=await request('lines')
  if(!id){
    const card=shotMap.value.get(props.shot||'')
    const start=card||props.here
    if(start)go(start,card?.id)
    scope.value=card?'本镜':start?'本页':'全部'
    select(matches.value[0])
    return
  }
  const saved=data.value.items.find(i=>i.id===id)
  if(!matches.value.includes(saved!)){
    query.value=''
    scope.value=saved?.archived?'已归档':'全部'
  }
  select(saved)
}
function save(archive=false,next?:Entry){
  if(archive&&!confirm('归档这句台词？可从「已归档」恢复。'))return
  work(async()=>{
    const item=current.value
    const max=count.value+(item?0:1)
    if(!archive&&!archived.value&&(!position.value||!Number.isInteger(position.value)||position.value<1||position.value>max)){
      throw new Error('台本序号须为 1 到 '+max+' 的整数')
    }
    const result=await request('lines','POST',{line:line.value,expected:item?.revision??0,id:item?.id??'',
      archived:archive,move:!archive&&!archived.value&&position.value!==(item?.position??count.value+1)?position.value:undefined})
    await load(next?.id??result.id)
    notice.value=next?'上一句已保存':archive?'已归档':item?.archived?'已恢复到台本末尾':'台词已保存'
  })
}
function imported(id:string,total:number){
  importing.value=false
  work(async()=>{
    scope.value='待关联';query.value=''
    await load(id)
    notice.value='已导入 '+total+' 句，请核对并关联'
  })
}
function swap(t:Text){
  const {text,language}=line.value
  line.value.text=t.text;line.value.language=t.language
  t.text=text;t.language=language
}
const previous=ref<{raw:string|null,versions:{revision:number,line:Line}[]}>({raw:null,versions:[]})
function showHistory(){
  work(async()=>{
    previous.value=await request('lines/'+current.value!.id+'/history')
    history.value?.showModal()
  })
}
function restore(old:Line){
  if(!canLeave())return
  line.value=JSON.parse(JSON.stringify(old))
  if(line.value.role&&!names.value.has(line.value.role))line.value.role=''
  history.value?.close()
  notice.value='已载入旧稿，请核对后再保存'
}
onMounted(()=>{
  dialog.value?.showModal()
  window.addEventListener('beforeunload',prevent)
  work(()=>load())
})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
</script>

<template>
<dialog ref="dialog" class="desk" aria-label="台词管理" @cancel.prevent="close" @keydown.stop>
  <div class="row top">
    <h2>台词管理</h2><small>项目台本 · {{count}} 句</small>
    <button :disabled="busy" @click="canLeave()&&(importing=true)">导入台本</button>
    <i/><button :disabled="busy||!book" @click="comparing=true">对照阅读</button>
    <button :disabled="busy" @click="close">关闭台词</button>
  </div>
  <fieldset class="panes" :disabled="busy">
    <nav>
      <input type="search" v-model="query" aria-label="搜索台词" placeholder="搜索台词、译文或角色">
      <div class="row">
        <select v-model="scope" aria-label="台词范围">
          <option>全部</option><option :disabled="!book">本页</option><option :disabled="!shot">本镜</option>
          <option>待关联</option><option>待整理</option><option>已归档</option>
        </select>
        <button class="solid" @click="canLeave()&&select()">＋ 新建台词</button>
      </div>
      <small>{{scope}} · {{matches.length}} 句</small>
      <div class="list">
        <button v-for="i in matches" :key="i.id" class="cue" :class="{current:current?.id===i.id}" @click="canLeave()&&select(i)">
          <small>{{i.position??'已归档'}}　{{who(i.line)}}{{i.line.offscreen?' · 画外':''}}　{{i.line.emotion}}</small>
          <b>{{i.line.text}}</b>
          <small v-if="i.line.translations.length">{{i.line.translations[0].text}}</small>
        </button>
        <small v-if="!matches.length&&!busy">没有匹配的台词。可新建，或选择「全部」查看项目台本。</small>
      </div>
    </nav>

    <div class="context">
      <PageView side="原页" :src="src" :page="page" :min="sample?data.sample[0]:1" :total="volume?.pages||data.sample.at(-1)||0"
        :rtl="volume?.direction==='rtl'" @go="go({book,page:$event})">
        <select aria-label="台词参考书" :value="book" @change="go({book:($event.target as HTMLSelectElement).value,page:($event.target as HTMLSelectElement).value==='sample'?data.sample[0]:1})">
          <option value="">未选漫画</option>
          <option v-if="data.sample.length" value="sample">示例原页</option>
          <option v-for="b in data.books" :key="b.id" :value="b.id">{{b.title}}</option>
        </select>
        <template #empty><small>可以先录入或导入台本，稍后再关联漫画。</small></template>
      </PageView>
      <div v-if="pageShots.length" class="shot">
        <select aria-label="台词参考镜头" :value="shot" @change="go(here,($event.target as HTMLSelectElement).value)">
          <option value="">{{book?'选择本页镜头':'选择原创补镜'}} · {{pageShots.length}}</option>
          <option v-for="s in pageShots" :key="s.id" :value="s.id">{{s.title}}</option>
        </select>
        <Still v-if="shot&&book" :asset="shot" alt="参考镜头"/>
      </div>
    </div>

    <div class="edit">
      <section ref="editor">
        <div class="row">
          <h2>{{current?'编辑台词':'新建台词'}}</h2>
          <small>{{dirty?'未保存':current?'v'+current.revision:''}}</small><i/>
          <button v-if="current" @click="showHistory">原稿与历史</button>
        </div>
        <small v-if="current?.source">{{current.source}} · 第 {{current.first}}{{current.last===current.first?'':'–'+current.last}} 行</small>
        <fieldset :disabled="archived" class="fields">
          <div class="row">
            <label>类型<select v-model="line.kind"><option v-for="k in ['对白','独白','旁白','音效','待整理']" :key="k">{{k}}</option></select></label>
            <label class="grow">发声者<select v-model="line.role" @change="line.speaker=''">
              <option value="">未知 / 手填</option>
              <option v-for="r in data.roles" :key="r.id" :value="r.id">{{r.name}}</option>
            </select></label>
            <label class="row"><input type="checkbox" v-model="line.offscreen">画外</label>
          </div>
          <div class="row">
            <label v-if="!line.role" class="grow">手填发声者<input v-model="line.speaker" maxlength="100" placeholder="可留空"></label>
            <label class="grow">情绪 / 语气<input v-model="line.emotion" maxlength="200" placeholder="选填"></label>
          </div>
          <div class="row"><b>演出文本</b><i/><input v-model="line.language" aria-label="演出语言" placeholder="语言（选填）" maxlength="40"></div>
          <textarea v-model="line.text" aria-label="演出文本" rows="3" maxlength="12000" placeholder="台词或音效说明"></textarea>
          <div v-for="(t,i) in line.translations" :key="i" class="translation">
            <div class="row">
              <input class="grow" v-model="t.language" aria-label="译文语言" maxlength="40" placeholder="译文语言">
              <button @click="swap(t)">与演出文本互换</button>
              <button class="danger" @click="line.translations.splice(i,1)">移除译文</button>
            </div>
            <textarea v-model="t.text" aria-label="译文" rows="2" maxlength="12000"></textarea>
          </div>
          <div class="row">
            <button @click="line.translations.push({text:'',language:''})">＋ 添加译文</button>
            <i/><label class="row">台本序号<input type="number" v-model.number="position" min="1" :max="count+(current?0:1)"></label>
          </div>
          <details :open="!!current?.line.note||!!current?.line.subtitle">
            <summary>字幕与演出备注</summary>
            <label>字幕<textarea v-model="line.subtitle" maxlength="12000" rows="2"></textarea></label>
            <label>演出备注<textarea v-model="line.note" maxlength="3000" rows="2" placeholder="停顿、语气依据、前后镜衔接等"></textarea></label>
          </details>
          <div class="row">
            <b>关联</b><i/>
            <button :disabled="!book||onPage" @click="line.pages.push(here)">＋ 关联本页</button>
            <button :disabled="!shot||onShot" @click="line.shots.push(shot)">＋ 关联本镜</button>
          </div>
          <small v-if="!line.pages.length&&!line.shots.length">尚未关联。翻页和切镜只用于查看。</small>
          <div v-for="(p,i) in line.pages" :key="pageKey(p)" class="row binding">
            <button @click="go(p)">{{pageName(p)}}</button>
            <button @click="line.pages.splice(i,1)">解除页</button>
          </div>
          <div v-for="(id,i) in line.shots" :key="id" class="row binding">
            <button :disabled="!shotMap.has(id)" @click="go(shotMap.get(id)!,id)">{{shotMap.get(id)?.title||'镜头已移入回收站'}}</button>
            <button @click="line.shots.splice(i,1)">解除镜头</button>
          </div>
        </fieldset>
      </section>
      <footer>
        <div v-if="error" role="alert">{{error}}</div>
        <div class="row">
          <button v-if="current&&!archived" class="danger" :disabled="dirty" @click="save(true)">归档</button>
          <small role="status">{{busy?'处理中…':dirty?'':notice}}</small><i/>
          <button v-if="dirty" @click="canLeave()&&select(current)">放弃修改</button>
          <button v-if="nextLine&&!archived" :disabled="!canSave" @click="save(false,nextLine)">保存并下一句</button>
          <button class="solid" :disabled="!archived&&!canSave" @click="save()">{{archived?'恢复台词':'保存台词'}}</button>
        </div>
      </footer>
    </div>
  </fieldset>
  <LineImport v-if="importing" @close="importing=false" @done="imported"/>
  <CompareReader v-if="comparing" :main-id="book" :start-page="page" @close="comparing=false"/>
  <dialog ref="history" aria-label="原稿与历史" class="history" @cancel.stop>
    <div class="row"><h2>原稿与历史</h2><i/><button @click="history?.close()">返回台词</button></div>
    <template v-if="current?.source">
      <p>{{current.source}} · 第 {{current.first}}–{{current.last}} 行</p>
      <pre>{{previous.raw?.split(/\r\n?|\n/).slice(current.first-1,current.last).join('\n')}}</pre>
      <details><summary>完整导入原稿</summary><pre>{{previous.raw}}</pre></details>
    </template>
    <p v-if="!previous.versions.length">暂无更早修订。</p>
    <div v-for="v in previous.versions" :key="v.revision" class="detail">
      <div class="row"><b>v{{v.revision}} · {{who(v.line)}} · {{v.line.kind}}</b><small>{{v.line.emotion}}</small><i/>
        <button v-if="!archived" @click="restore(v.line)">载入此版</button></div>
      <p>{{v.line.text}}</p>
      <p v-for="t in v.line.translations">{{t.language}}　{{t.text}}</p>
      <p v-if="v.line.subtitle">字幕　{{v.line.subtitle}}</p>
      <p v-if="v.line.note">{{v.line.note}}</p>
    </div>
  </dialog>
</dialog>
</template>
<style scoped>
.desk{width:min(1660px,98vw);padding:0}
.top,footer{padding:12px 18px}
.top{border-bottom:1px solid var(--line)}
fieldset{border:0;min-width:0;padding:0;margin:0}
.panes{display:grid;grid-template-columns:22% minmax(0,1fr) minmax(410px,36%);background:#eef1ed;gap:10px;height:82vh;padding:10px}
nav,.edit,.context,.shot{min-height:0;min-width:0;display:flex;flex-direction:column;gap:10px}
nav,.edit,.shot{background:white;border-radius:9px}
nav{padding:14px}
.list,.edit section{overflow:auto;scrollbar-width:thin}
.cue{display:grid;text-align:left;width:100%;gap:5px;margin-bottom:6px;overflow-wrap:anywhere}
.cue b,.cue small{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.grow,nav select,.context select,.binding button:first-child{flex:1;min-width:0}
.context .page-view{flex:1}
.shot{padding:8px;flex:none}
.shot :deep(img),.shot :deep(.missing){height:19vh;object-fit:contain;background:#f7f6f3}
.edit{gap:0}
.edit section{flex:1;padding:16px 18px}
.fields{display:grid;gap:10px;margin-top:12px}
.fields button,.edit section button{padding:5px 9px;font-size:13px}
.fields input[type=number]{width:74px}
.fields textarea{resize:vertical;width:100%}
.fields input[aria-label=演出语言]{width:45%}
.translation{display:grid;gap:6px}
summary{cursor:pointer;color:var(--teal)}
details label{margin-top:8px}
.binding button:first-child{text-align:left;background:#eef6f3;overflow-wrap:anywhere}
footer{border-top:1px solid var(--line)}
.history{width:min(720px,92vw)}
.history pre{white-space:pre-wrap;font:inherit;background:#f2f6f3;padding:12px}
.history>p{margin-top:14px}
@media(max-width:1100px){
  .panes{grid-template-columns:minmax(0,1fr) minmax(380px,48%);grid-template-rows:35% 1fr}
  .edit{grid-area:1/2/3/3}
  .shot :deep(img){height:10vh}
}
@media(max-width:760px){
  .panes{display:flex;flex-direction:column;overflow:auto}
  nav{min-height:260px}.context{min-height:460px}.edit{min-height:72vh}
}
</style>
