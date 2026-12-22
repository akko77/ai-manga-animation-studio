<script setup lang="ts">
import {computed,nextTick,onMounted,ref} from 'vue'
import {request,number} from './layout'
import {apiRoot} from './projects'
import PageView from './PageView.vue'
import Still from './Still.vue'

import BookPicker from './BookPicker.vue'
import {importBook,pickBook,takeFiles,type Book} from './books'
type Position={id:string,book:string,page:number,index:number}
type Pair={owner:string,page:number,reference:string,target:number,category:string,note:string}
type Mark={id:string,reference:string,target:number,label:string,note:string,zoom:number,x:number,y:number}
const props=defineProps<{mainId:string,startPage:number,positions?:Position[],shotIndex?:number}>()
const emit=defineEmits<{close:[]}>()
const dlg=ref<HTMLDialogElement>(),right=ref<InstanceType<typeof PageView>>()
const books=ref<Book[]>([]),catalog=ref<string[]>([])
const reading=ref<{pairs:Pair[],marks:Mark[]}>({pairs:[],marks:[]})
const error=ref(''),busy=ref(false),showRight=ref(false)
const title=ref(''),note=ref(''),leftReady=ref(false),rightReady=ref(false)
const owner=ref(props.mainId),page=ref(props.startPage),shot=ref(props.shotIndex??0)
const reference=ref(''),target=ref(0)
const files=ref<HTMLInputElement>(),folder=ref<HTMLInputElement>()
const modes=['自由翻阅','同步翻页','固定参考页'] as const
const mode=ref<typeof modes[number]>('自由翻阅')
const fixed=computed(()=>mode.value==='固定参考页')
const find=(id:string)=>books.value.find(b=>b.id===id)
const preview=ref<number[]>([])
const main=computed(()=>owner.value==='sample'?{title:'示例原页',pages:preview.value.at(-1)||page.value}:find(owner.value))
const refBook=computed(()=>find(reference.value))
const src=(id:string,n:number)=>!n?'':id==='sample'?apiRoot+'media/p'+n:apiRoot+'books/'+id+'/'+n+'/image'
const links=computed(()=>reading.value.pairs.filter(p=>p.owner===owner.value&&p.page===page.value))
const current=computed(()=>links.value.find(p=>p.reference===reference.value&&p.target===target.value))
const drawer=ref<'links'|'marks'|''>('')
const editor=ref<HTMLDialogElement>(),draft=ref<Pair>(),editing=ref(false)
const notice=ref(''),saveError=ref('')
const mainMin=computed(()=>owner.value==='sample'?(preview.value[0]||page.value):1)
function changeMode(m:typeof modes[number]){
  mode.value=m
  notice.value=''
}
// A turn moves both pages by the same distance. It never looks up a relationship.
function navigate(n:number,fromRight=false){
  notice.value=''
  const delta=n-(fromRight?target.value:page.value)
  if(mode.value==='同步翻页'){
    const other=(fromRight?page.value:target.value)+delta
    const max=fromRight?main.value?.pages:refBook.value?.pages
    if(other<(fromRight?mainMin.value:1)||other>(max||0)){
      changeMode('自由翻阅')
      notice.value='另一侧超出页数，已停在原位并切回自由翻阅'
    }else if(fromRight)page.value=other
    else target.value=other
  }
  if(fromRight)target.value=n
  else page.value=n
}
function changeMain(id:string,n:number){
  if(owner.value!==id&&mode.value==='同步翻页')changeMode('自由翻阅')
  owner.value=id
  navigate(n)
}
function switchShot(i:number){
  const pos=props.positions?.[i]
  if(!pos)return
  shot.value=i
  changeMain(pos.book,pos.page)
}
async function work(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true;error.value='';notice.value=''
  try{await action()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function loadBooks(){
  const data=await request('library')
  books.value=data.books;catalog.value=data.catalog;preview.value=data.preview
}
function choose(id:string,n=1){
  changeMode('自由翻阅')
  reference.value=id
  target.value=n
  showRight.value=true
  drawer.value=''
  error.value=''
}
function openBook(source:string|File[],asMain=false){
  work(async()=>{
    let id:string
    if(typeof source==='string'&&!source.includes(':'))id=source
    else{
      const result=typeof source==='string'&&source.startsWith('pick:')
        ?await pickBook(source==='pick:folder')
        :await importBook(typeof source==='string'?source.slice(6):source,true)
      if(!result)return
      await loadBooks()
      id=result.id
    }
    if(asMain)changeMain(id,1)
    else choose(id)
  })
}
function upload(el:HTMLInputElement){
  if(el.files?.length)openBook(takeFiles(el))
}
function close(){
  dlg.value?.close()
  emit('close')
}
function editPair(pair?:Pair){
  editing.value=!!pair
  draft.value=pair?{...pair}:{owner:owner.value,page:page.value,reference:reference.value,
    target:target.value,category:'',note:''}
  saveError.value=''
  editor.value?.showModal()
}
async function savePair(){
  if(!draft.value||busy.value)return
  busy.value=true
  saveError.value=''
  try{
    reading.value=await request('reading/pair','PUT',{...draft.value,linked:true})
    editor.value?.close()
    notice.value='已保存页面关联'
  }catch(e){saveError.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
function removePair(pair:Pair){
  if(confirm('解除与「'+find(pair.reference)?.title+'」第 '+pair.target+' 页的关联及备注？漫画和书签会保留。')){
    work(async()=>{reading.value=await request('reading/pair','PUT',{...pair,linked:false})})
  }
}
function addMark(){
  work(async()=>{
    reading.value=await request('reading/marks','POST',{reference:reference.value,target:target.value,
      label:title.value.trim(),note:note.value.trim(),...right.value!.locate()})
    title.value='';note.value=''
  })
}
function removeMark(id:string){
  if(confirm('删除这条书签及备注？'))work(async()=>{reading.value=await request('reading/marks/'+id,'DELETE')})
}
async function restore(mark:Mark){
  choose(mark.reference,mark.target)
  mode.value='固定参考页'
  await nextTick()
  await right.value?.restore(mark)
}
onMounted(()=>{
  dlg.value!.showModal()
  work(async()=>{
    await loadBooks()
    reading.value=await request('reading')
  })
})
</script>
<template>
<dialog class="comparison" ref="dlg" aria-label="对照阅读" @cancel.prevent="close">
  <header>
    <h2>对照阅读</h2>
    <div class="row" v-if="positions">
      <button :disabled="shot===0||busy" @click="switchShot(shot-1)">上一镜</button>
      <Still class="shot" :asset="positions[shot].id" alt="当前镜头"/>
      <span>第 {{number(positions[shot].index)}} 镜</span>
      <button :disabled="shot===positions.length-1||busy" @click="switchShot(shot+1)">下一镜</button>
    </div>
    <i/>
    <button v-for="m in modes" :key="m" :aria-pressed="mode===m" :class="{current:mode===m}"
      :disabled="busy||!reference||(m==='固定参考页'&&!target)" @click="changeMode(m)">{{m}}</button>
    <i/>
    <button @click="drawer=drawer==='marks'?'':'marks'" :aria-expanded="drawer==='marks'">书签 · {{reading.marks.length}}</button>
    <button class="accent" @click="close">关闭对照</button>
  </header>
  <div class="row mobile">
    <button :class="{solid:!showRight}" @click="showRight=false">原作</button>
    <button :class="{solid:showRight}" @click="showRight=true">{{reference?'参考':'添加参考漫画'}}</button>
  </div>
  <div v-if="error" role="alert">{{error}}</div>
  <div class="pages" :class="{rightOnly:showRight}">
    <PageView side="原作" :rtl="find(owner)?.direction==='rtl'" :page="page" :min="mainMin" :total="main?.pages||0"
      :src="src(owner,page)" :locked="busy" @go="navigate" @ready="leftReady=$event">
      <BookPicker aria-label="原作卷册" :books="books" :catalog="catalog" :value="owner"
        :disabled="busy" @choose="openBook($event,true)"/>
      <small>第 {{page}} 页</small>
      <button v-if="owner!==mainId||page!==startPage" :disabled="busy" @click="shot=shotIndex??0;changeMain(mainId,startPage)">回到原页</button>
    </PageView>
    <PageView side="参考" :rtl="refBook?.direction==='rtl'" :page="target" :min="1" :total="refBook?.pages||0" ref="right"
      :src="src(reference,target)" :locked="busy||fixed" @go="navigate($event,true)" @ready="rightReady=$event">
      <BookPicker aria-label="参考卷册" :books="books" :catalog="catalog" :value="reference"
        :disabled="busy||fixed" @choose="openBook($event)"/>
      <small v-if="target">第 {{target}} 页</small>
      <button v-if="fixed" @click="changeMode('自由翻阅')">解除固定</button>
      <template v-else-if="reference">
        <button class="solid" :disabled="busy" @click="files?.click()">＋ 导入漫画</button>
        <button :disabled="busy" @click="folder?.click()">图片文件夹</button>
        <button :disabled="busy" title="清空参考栏，保留书库和关联" aria-label="清空参考栏" @click="choose('',0)">×</button>
      </template>
      <template #empty>
        <div class="empty">
          <svg width="54" height="46" viewBox="0 0 54 46" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round">
            <path d="M27 10Q17 4 4 6V36Q17 34 27 40Q37 34 50 36V6Q37 4 27 10V40"/>
            <path d="M10 15L21 17M10 22L21 24M34 21H44M39 16V26"/>
          </svg>
          <h2>添加参考漫画</h2>
          <p>从上方书库选择，或从本机导入</p>
          <button class="solid" :disabled="busy" @click="files?.click()">＋ 导入参考漫画</button>
          <small>PDF、图像型 MOBI 或一张、多张图片</small>
          <div class="row">
            <button :disabled="busy" @click="folder?.click()">导入图片文件夹</button>
            <button v-if="owner!=='sample'" :disabled="busy" @click="choose(owner,page)">使用当前漫画</button>
          </div>
          <small>文件保存在本机，不会替换左侧原稿</small>
        </div>
      </template>
    </PageView>
  </div>
  <input hidden type="file" ref="files" aria-label="参考漫画文件" multiple accept=".pdf,.mobi,.jpg,.jpeg,.png,.webp,.bmp" @change="upload($event.target as HTMLInputElement)">
  <input hidden type="file" ref="folder" aria-label="参考图片文件夹" webkitdirectory multiple @change="upload($event.target as HTMLInputElement)">
  <footer class="row">
    <button @click="drawer=drawer==='links'?'':'links'" :aria-expanded="drawer==='links'">查看关联 · {{links.length}}</button>
    <template v-if="reference">
      <strong>{{page}} → {{target}}</strong>
      <template v-if="current">
        <span class="name">已关联{{current.category?' · '+current.category:''}}</span>
        <button :disabled="busy" @click="editPair(current)">编辑关联</button>
        <button :disabled="busy" @click="removePair(current)">解除关联</button>
      </template>
      <button v-else class="solid" :disabled="busy||!leftReady||!rightReady" @click="editPair()">建立页面关联</button>
    </template>
    <i/>
    <span v-if="busy||notice" role="status">{{busy?'本机处理中…':notice}}</span>
    <small v-else class="help">{{fixed?'已固定 · 翻原作或切镜不会改变参考页':mode==='同步翻页'?'两侧同步前后翻页，不会自动建立关联':reference?'两侧独立翻页，选好起点后可开启同步':'选择参考漫画后可同步翻页或固定参考页'}}</small>
  </footer>
  <section v-if="drawer==='links'" class="marks links" aria-label="当前页的关联">
    <div class="row"><h2>页面关联 · {{links.length}}</h2><i/><button @click="drawer=''">收起</button></div>
    <p>{{main?.title}} · 第 {{page}} 页</p>
    <small v-if="!links.length">此页暂无关联。选好两页，点击底部「建立页面关联」。</small>
    <div v-for="p in links" :key="p.reference+':'+p.target" class="relation">
      <button class="entry" :disabled="busy" @click="choose(p.reference,p.target)">
        <strong>{{find(p.reference)?.title}} · 第 {{p.target}} 页</strong>
        <div v-if="p.category">{{p.category}}</div>
        <small v-if="p.note">{{p.note}}</small>
      </button>
      <div class="row"><button :disabled="busy" @click="editPair(p)">编辑</button>
        <button :disabled="busy" @click="removePair(p)">解除</button></div>
    </div>
  </section>
  <dialog class="editor" ref="editor" aria-label="页面关联" @cancel.stop>
    <form v-if="draft" @submit.prevent="savePair">
      <h2>{{editing?'编辑关联':'建立页面关联'}}</h2>
      <p>{{main?.title}} · 第 {{draft.page}} 页<br>→ {{find(draft.reference)?.title}} · 第 {{draft.target}} 页</p>
      <label>关联类型（选填）<input list="link-types" maxlength="60" placeholder="选择或输入自定义类型" v-model="draft.category"></label>
      <datalist id="link-types">
        <option v-for="k in ['台词核对','伏笔参考','服装连续性','人物设定','场景细节','镜头参考']" :key="k" :value="k"></option>
      </datalist>
      <label>关联备注（选填）<textarea rows="4" maxlength="1000" v-model="draft.note"></textarea></label>
      <div v-if="saveError" role="alert">{{saveError}}</div>
      <div class="row"><i/><button type="button" :disabled="busy" @click="editor?.close()">取消</button>
        <button class="solid" :disabled="busy">保存关联</button></div>
    </form>
  </dialog>
  <section v-if="drawer==='marks'" class="marks">
    <div class="row"><h2>参考页书签</h2><i/><button @click="drawer=''">收起</button></div>
    <p>{{refBook?.title}} {{target?' · 第 '+target+' 页':''}}</p>
    <input aria-label="书签名称" placeholder="名称（可选）" maxlength="80" v-model="title">
    <textarea aria-label="书签备注" placeholder="记录伏笔或台词差异（可选）" rows="3" maxlength="1000" v-model="note"></textarea>
    <button class="solid" :disabled="busy||!target||!rightReady" @click="addMark">保存参考页与当前位置</button>
    <small>点击书签回到局部并固定参考页</small>
    <div v-for="mark in reading.marks" :key="mark.id" class="row">
      <button class="entry" :disabled="busy" @click="restore(mark)">
        <strong v-if="mark.label">{{mark.label}}</strong>
        <div>{{find(mark.reference)?.title}} · P.{{mark.target}} · {{Math.round(mark.zoom*100)}}%</div>
        <small>{{mark.note}}</small>
      </button>
      <button :disabled="busy" @click="removeMark(mark.id)">删除</button>
    </div>
  </section>
</dialog>
</template>
<style scoped>
.comparison[open]{display:flex;flex-direction:column;width:100vw;height:100dvh;max-width:none;max-height:none;border-radius:0;padding:0;background:#edf0ec;gap:10px}
header,footer{padding:10px 16px;gap:7px}
header .current{background:#d3eee4;color:#164f42}
.shot{width:64px;height:42px;object-fit:contain;overflow:hidden}
button,select{padding:5px 10px}
.pages{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;flex:1;min-height:250px;margin:0 10px}
.name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}small{white-space:nowrap}
footer{background:white;color:var(--teal);max-height:22vh;overflow:auto}
.empty{display:grid;gap:12px;justify-items:center;text-align:center;background:white;padding:clamp(14px,3vw,38px);border-radius:12px;max-width:95%;color:#38544e}
.empty h2{font-size:20px}.empty svg{color:var(--teal)}
.empty .solid{padding:10px 20px;width:100%}
.empty .row{justify-content:center}.empty small{white-space:normal}
.relation{display:grid;gap:6px}.relation .row{justify-content:flex-end}
.editor{overflow-wrap:anywhere}.editor textarea{resize:vertical}
.name{max-width:28vw}
@media(max-width:1120px){.pages small:not(.empty small){display:none}.pages :deep(.title){flex-wrap:wrap}.pages :deep(select){min-width:130px}}
.marks{position:absolute;right:8px;top:64px;max-height:calc(100% - 76px);width:min(390px,96vw);display:grid;gap:12px;padding:16px;background:white;border-radius:12px;box-shadow:0 6px 34px #16372e45;overflow:auto;z-index:3;overflow-wrap:anywhere}
.entry{text-align:left;flex:1}.entry small{white-space:pre-wrap}
.mobile{display:none}
@media(max-width:840px){
  .mobile{display:flex;justify-content:center}
  .pages{grid-template-columns:100%;grid-template-rows:100%}
  .pages>section{grid-area:1/1}
  .rightOnly>section:first-child,.pages:not(.rightOnly)>section:last-child{visibility:hidden}
  .help,header i{display:none}
  .pages :deep(.title){flex-wrap:wrap}
  .empty{gap:7px}.empty svg{display:none}
  header,footer{padding:7px;justify-content:center}
  button{padding:4px 6px}
}
</style>
