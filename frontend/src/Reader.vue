<script setup lang="ts">
import {computed, onMounted, onBeforeUnmount, ref, nextTick} from 'vue'
import {request,number,type Card} from './layout'

type Box={id:string,x:number,y:number,r:number,b:number}
type Book={id:string,title:string,pages:number}
type Status='pending'|'fix'|'done'
type Version={revision:number,status:Status,boxes:Box[]}
const props=defineProps<{sceneId:string,sceneTitle:string,target?:Card,revision:number}>()
const emit=defineEmits<{back:[],added:[scene:string,id:string]}>()
const books=ref<Book[]>([]),catalog=ref<string[]>([]),source=ref('')
const book=ref<Book>(),page=ref(1),jump=ref(1),loading=ref(false),notice=ref(''),error=ref('')
const files=ref<HTMLInputElement>(),folder=ref<HTMLInputElement>()
const boxes=ref<Box[]>([]),selected=ref<string[]>([]),versions=ref<Version[]>([])
const states=ref<Record<number,Status>>({}),status=ref<Status>('pending'),history=ref<string[]>([])
const compare=ref<Box[]|null>(null),compareLabel=ref(''),previous=ref(0)
const zoom=ref(100),mode=ref<'edit'|'draw'|'pan'>('edit'),visible=ref(true)
const paper=ref<HTMLElement>(),viewport=ref<HTMLElement>(),ready=ref(false)
const selectedBoxes=computed(()=>boxes.value.filter(b=>selected.value.includes(b.id)))
const focus=computed(()=>selectedBoxes.value[0])
const labels={pending:'待审核',fix:'待修正',done:'已确认'}
const url=computed(()=>'books/'+book.value?.id+'/'+page.value)
const latest=computed(()=>versions.value[0]??{revision:0,status:'pending',boxes:[]})
const dirty=computed(()=>status.value!==latest.value.status||JSON.stringify(boxes.value)!==JSON.stringify(latest.value.boxes))
const done=computed(()=>Object.values(states.value).filter(s=>s==='done').length)
const needsFix=computed(()=>Object.keys(states.value).map(Number).filter(n=>states.value[n]==='fix'))
const id=()=>crypto.randomUUID()
const clone=(items:Box[])=>items.map(b=>({...b}))
const checkpoint=()=>JSON.stringify({boxes:boxes.value,status:status.value})
const guard=()=>!dirty.value||confirm('本页尚未保存。放弃修改并离开？')
function prevent(e:BeforeUnloadEvent){if(dirty.value)e.preventDefault()}
function leave(){if(!loading.value&&guard())emit('back')}
function message(e:unknown){error.value=e instanceof Error?e.message:String(e)}
async function work(task:()=>Promise<void>){
  if(loading.value)return
  loading.value=true;error.value='';notice.value=''
  try{await task()}catch(e){message(e)}finally{loading.value=false}
}
async function library(){
  const result=await request('library')
  books.value=result.books;catalog.value=result.catalog
  source.value ||= catalog.value.find(s=>s.includes('09.pdf'))||catalog.value[0]||''
}
function reset(){
  boxes.value=clone(latest.value.boxes);status.value=latest.value.status
  history.value=[];selected.value=[];compare.value=null;previous.value=0
  mode.value='edit';visible.value=true
}
function fitPage(){
  const img=paper.value?.querySelector('img'), frame=viewport.value
  if(!frame||!img?.naturalHeight)return
  const width=(frame.clientHeight-18)*img.naturalWidth/img.naturalHeight
  zoom.value=Math.max(5,Math.min(100,Math.floor(width*100/(frame.clientWidth-16))))
  frame.scrollTo(0,0)
}
async function read(b:Book,n:number){
  if(!Number.isInteger(n)||n<1||n>b.pages)throw new Error('请输入 1 到 '+b.pages+' 的页码')
  const result=await request('books/'+b.id+'/'+n)
  const changed=b.id!==book.value?.id||n!==page.value
  if(changed){ready.value=false;zoom.value=100}
  book.value=b;page.value=n;jump.value=n;versions.value=result.history;states.value=result.statuses
  reset()
  localStorage.setItem('ph.book',b.id);localStorage.setItem('ph.page.'+b.id,String(n))
  if(changed)await nextTick(()=>{
    viewport.value?.scrollTo(0,0)
    document.querySelector('.pages .here')?.scrollIntoView({block:'nearest'})
  })
}
function resume(b:Book){return Number(localStorage.getItem('ph.page.'+b.id))||1}
function go(n:number,b=book.value){
  if(!b||!guard()){jump.value=page.value;return}
  work(()=>read(b,n))
}
function nextPending(){
  if(!book.value)return
  for(let i=1;i<=book.value.pages;i++){
    const n=(page.value+i-1)%book.value.pages+1
    if(states.value[n]!=='done'){go(n);return}
  }
  notice.value='本卷已全部确认'
}
onMounted(()=>{
  window.addEventListener('beforeunload',prevent)
  work(async()=>{
    await library()
    const b=books.value.find(b=>b.id===(props.target?.book||localStorage.getItem('ph.book')))||books.value[0]
    if(b)await read(b,b.id===props.target?.book?props.target.page:resume(b))
  })
})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
function importSource(el?:HTMLInputElement){
  const list=Array.from(el?.files||[]).filter(f=>(el===folder.value?/\.(png|jpe?g|bmp|webp)$/i:/\.(png|jpe?g|bmp|webp|pdf)$/i).test(f.name))
  if(el)el.value=''
  if(!guard())return
  work(async()=>{
    let result
    if(el){
      if(!list.length)throw new Error('没有支持的图片或 PDF')
      const form=new FormData()
      for(const file of list)form.append('files',file,file.webkitRelativePath||file.name)
      const response=await fetch('/api/books',{method:'POST',headers:{'X-Studio':'1'},body:form})
      result=await response.json()
      if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'导入失败，请检查格式或文件数量')
    }else result=await request('books/local?name='+encodeURIComponent(source.value),'POST')
    await library()
    const b=books.value.find(b=>b.id===result.id)!
    await read(b,resume(b));notice.value=result.reused?'已打开原有记录':'已导入 '+b.pages+' 页'
  })
}
function mark(old:string){
  history.value.push(old)
  if(history.value.length>80)history.value.shift()
  status.value='fix';notice.value='';error.value=''
}
function cancelDrag(e:KeyboardEvent){
  if(e.key==='Escape'){finish(true);mode.value='edit'}
}
onMounted(()=>window.addEventListener('keydown',cancelDrag))
onBeforeUnmount(()=>window.removeEventListener('keydown',cancelDrag))
function apply(items:Box[],selection:string[]=[]){
  mark(checkpoint());boxes.value=items;selected.value=selection;mode.value='edit';visible.value=true
}
function undo(){
  if(!history.value.length)return
  const prior=JSON.parse(history.value.pop()!)
  boxes.value=prior.boxes;status.value=prior.status;selected.value=[];mode.value='edit'
}
function addFull(){
  const b={id:id(),x:0,y:0,r:1,b:1}
  apply([...boxes.value,b],[b.id])
}
function reorder(by:number){
  const items=clone(boxes.value),i=items.findIndex(b=>b.id===focus.value.id)
  items.splice(i+by,0,...items.splice(i,1))
  apply(items,selected.value)
}
function remove(){apply(boxes.value.filter(b=>!selected.value.includes(b.id)))}
function split(dir:'h'|'v'){
  const left={...focus.value,id:id()},right={...focus.value,id:id()}
  if(dir==='h')left.b=right.y=(left.y+left.b)/2
  else right.r=left.x=(left.x+left.r)/2
  const items=clone(boxes.value)
  items.splice(items.findIndex(b=>b.id===focus.value.id),1,left,right)
  apply(items,[left.id])
}
function merge(){
  const sel=selectedBoxes.value
  const box={id:id(),x:Math.min(...sel.map(b=>b.x)),y:Math.min(...sel.map(b=>b.y)),
    r:Math.max(...sel.map(b=>b.r)),b:Math.max(...sel.map(b=>b.b))}
  const items=boxes.value.filter(b=>!selected.value.includes(b.id))
  items.splice(boxes.value.indexOf(sel[0]),0,box)
  apply(items,[box.id])
}
function toggle(k:string){
  selected.value=selected.value.includes(k)?selected.value.filter(v=>v!==k):[...selected.value,k]
}
async function save(s=status.value){
  if(!book.value)return
  const selection=selected.value.slice()
  await request(url.value,'PUT',{expected:latest.value.revision,status:s,boxes:boxes.value})
  await read(book.value,page.value)
  selected.value=selection
  notice.value='本页已保存 · v'+latest.value.revision
}
function detect(){
  work(async()=>{
    const found:Box[]=await request(url.value+'/detect','POST')
    compare.value=found;compareLabel.value='工具候选';visible.value=true
    notice.value='橙色虚线为工具建议，原稿未变'
  })
}
function review(){
  const item=versions.value.find(v=>v.revision===previous.value)
  compare.value=item?clone(item.boxes):null
  compareLabel.value='历史 v'+previous.value;visible.value=true
}
function useSuggestion(){
  if(compare.value===null)return
  apply(clone(compare.value));compare.value=null;previous.value=0
}
function transfer(kind:'new'|'append'|'replace'){
  if(!book.value||!selected.value.length)return
  if(kind==='replace'&&!confirm('仅替换当前镜头 '+props.target?.id+' 的关键帧？原文件和其他镜头不变。'))return
  if(kind==='append'&&!confirm('向「'+props.sceneTitle+'」末尾追加 '+selected.value.length+' 镜？'))return
  work(async()=>{
    if(dirty.value)await save()
    const result=await request(url.value+'/shots','POST',{
      scene:props.sceneId,expectedLayout:props.revision,revision:latest.value.revision,
      newScene:kind==='new',replace:kind==='replace'?props.target?.id:null,ids:selected.value
    })
    emit('added',result.scene,result.ids[0])
  })
}

type Drag={action:string,rect:DOMRect,x:number,y:number,scrollX:number,scrollY:number,box?:Box,original?:Box,before:string}
let drag:Drag|undefined
const limit=(v:number,min=0,max=1)=>Math.min(max,Math.max(min,v))
function down(e:PointerEvent,b?:Box,action='move'){
  if(loading.value||!ready.value||drag||e.button>1)return
  if(mode.value==='pan'||e.button===1)action='pan'
  else if(mode.value==='draw')action='draw'
  else if(!b){selected.value=[];return}
  else if(e.ctrlKey||e.shiftKey){toggle(b.id);return}
  const rect=paper.value!.getBoundingClientRect()
  const before=checkpoint()
  const x=limit((e.clientX-rect.left)/rect.width),y=limit((e.clientY-rect.top)/rect.height)
  if(action==='draw'){
    const draft={id:id(),x,y,r:x,b:y}
    boxes.value.push(draft);b=boxes.value.at(-1)
  }
  if(b&&action!=='pan')selected.value=[b.id]
  drag={action,rect,x:e.clientX,y:e.clientY,scrollX:viewport.value!.scrollLeft,scrollY:viewport.value!.scrollTop,
    box:b,original:b?{...b}:undefined,before}
  paper.value!.setPointerCapture(e.pointerId)
}
function move(e:PointerEvent){
  if(!drag)return
  const {rect,action,original:o,box:b}=drag
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y
  if(action==='pan'){viewport.value!.scrollTo(drag.scrollX-dx,drag.scrollY-dy);return}
  if(!b||!o)return
  const x=limit((e.clientX-rect.left)/rect.width),y=limit((e.clientY-rect.top)/rect.height)
  if(action==='draw'){
    b.x=Math.min(x,o.x);b.r=Math.max(x,o.x);b.y=Math.min(y,o.y);b.b=Math.max(y,o.y)
  }else if(action==='move'){
    const a=limit(dx/rect.width,-o.x,1-o.r),c=limit(dy/rect.height,-o.y,1-o.b)
    Object.assign(b,{x:limit(o.x+a),y:limit(o.y+c),r:limit(o.r+a),b:limit(o.b+c)})
  }else{
    if(action.includes('w'))b.x=limit(x,0,Math.max(0,o.r-.004))
    if(action.includes('e'))b.r=limit(x,Math.min(1,o.x+.004),1)
    if(action.includes('n'))b.y=limit(y,0,Math.max(0,o.b-.004))
    if(action.includes('s'))b.b=limit(y,Math.min(1,o.y+.004),1)
  }
}
function finish(cancel=false){
  if(!drag)return
  const {box:b,before,action}=drag
  drag=undefined
  if(cancel||(action==='draw'&&b&&(b.r-b.x<.005||b.b-b.y<.005))){
    boxes.value=JSON.parse(before).boxes;selected.value=[]
  }else if(before!==checkpoint())mark(before)
  if(action==='draw')mode.value='edit'
}
function position(b:Box){
  return {left:b.x*100+'%',top:b.y*100+'%',width:(b.r-b.x)*100+'%',height:(b.b-b.y)*100+'%'}
}
function tool(next:typeof mode.value){mode.value=next;visible.value=true}
</script>
<template>
<header><strong>PH <em>STUDIO</em></strong><span>漫画分格</span>
  <button :disabled="loading" @click="leave">返回镜头编排</button><i/>
  <small>{{loading?'本机处理中…':dirty?'本页有未保存的修改':notice||'本地书库'}}</small>
  <button :disabled="!book||loading" @click="work(()=>save())">保存本页</button>
  <button class="accent" :disabled="!book||loading||!ready" @click="work(()=>save('done'))">✓ 确认整页</button>
</header>
<main class="reader">
  <div role="alert" v-if="error">{{error}} <button @click="error=''">关闭</button></div>
  <fieldset :disabled="loading" class="reader-grid">
  <section class="box shelf">
    <h2>我的书库</h2>
    <div v-if="catalog.length" class="catalog">
      <small>本机原卷 · 只读引用</small>
      <select v-model="source" aria-label="本机原卷"><option v-for="s in catalog" :key="s">{{s}}</option></select>
      <button class="solid" @click="importSource()">打开本机卷册</button>
    </div>
    <input hidden type="file" ref="files" multiple accept=".pdf,.jpg,.jpeg,.png,.webp,.bmp" @change="importSource(files)">
    <input hidden type="file" ref="folder" webkitdirectory multiple @change="importSource(folder)">
    <div class="catalog">
      <button @click="files?.click()">＋ PDF 或图片</button>
      <button @click="folder?.click()">＋ 图片文件夹</button>
      <small>手选文件在本机保存一份副本，重复内容复用。文件夹含子目录。</small>
    </div>
    <div class="book-list">
      <button v-for="b in books" :key="b.id" :class="{current:b.id===book?.id}" @click="go(resume(b),b)">{{b.title}} <small>{{b.pages}} 页</small></button>
    </div>
    <template v-if="book">
      <h2>审核进度</h2>
      <small>{{done}} / {{book.pages}} 页已确认 · {{needsFix.length}} 页待修正</small>
      <progress :value="done" :max="book.pages"></progress>
      <button @click="nextPending">下一个未确认页 ›</button>
      <div class="row"><button v-for="n in needsFix" :key="n" @click="go(n)">P.{{n}}</button></div>
      <div class="pages"><button v-for="n in book.pages" :key="n" :class="[states[n],{here:page===n}]" @click="go(n)">{{n}}</button></div>
    </template>
  </section>
  <section v-if="!book" class="box welcome">
    <h1>打开一卷漫画</h1><p>从左侧选取 PDF 或图片，翻到需要的页面。</p>
    <p>可以先试自动分格，也可以直接在原页画框。选好的分格会按阅读顺序加入镜头编排。</p>
  </section>
  <template v-else>
    <section class="box canvas">
      <div class="row"><strong>{{book.title}}</strong><i/>
        <button :disabled="page===1" @click="go(page-1)">‹</button>
        <input type="number" aria-label="页码" min="1" :max="book.pages" v-model.number="jump" @keydown.enter="go(jump)">
        <span>/ {{book.pages}}</span><button @click="go(jump)">跳页</button>
        <button :disabled="page===book.pages" @click="go(page+1)">›</button>
      </div>
      <div class="row tools">
        <button :class="{solid:mode==='edit'}" @click="tool('edit')">调整</button>
        <button :class="{solid:mode==='draw'}" @click="tool('draw')">＋ 框选</button>
        <button :class="{solid:mode==='pan'}" @click="tool('pan')">平移</button>
        <button @click="visible=!visible">{{visible?'隐框':'显框'}}</button><i/>
        <button @click="fitPage" :disabled="!ready">适应整页</button>
        <button :disabled="zoom<=25" @click="zoom=Math.max(25,zoom-25)">−</button>
        <button title="适应宽度" @click="zoom=100">{{zoom}}%</button>
        <button :disabled="zoom>=350" @click="zoom=Math.min(350,zoom+25)">＋</button>
      </div>
      <div ref="viewport" class="viewport">
        <div ref="paper" :class="['paper',mode]" :style="{width:zoom+'%'}"
          @pointerdown.prevent="down($event)" @pointermove="move" @pointerup="finish()" @pointercancel="finish(true)">
          <img draggable="false" :key="url" :src="'/api/'+url+'/image'" alt="原页"
            @load="ready=true;fitPage()" @error="ready=false;error='页面无法读取。请核对本机原卷或重新导入。'">
          <template v-if="visible&&ready">
            <div v-for="(b,i) in boxes" :key="b.id" :class="['region',{chosen:selected.includes(b.id)}]"
              :style="position(b)" @pointerdown.stop.prevent="down($event,b)">
              <span>{{i+1}}</span>
              <template v-if="selected.length===1&&selected[0]===b.id&&mode==='edit'">
                <b v-for="corner in ['nw','ne','sw','se']" :key="corner" :class="corner" @pointerdown.stop.prevent="down($event,b,corner)"></b>
              </template>
            </div>
            <div class="suggest" v-for="b in compare||[]" :key="'c'+b.id" :style="position(b)"></div>
          </template>
        </div>
      </div>
      <small>{{mode==='draw'?'在原页拖出新分格。':mode==='pan'?'拖动画面查看细节。':'拖动框或四角调整范围。按 Ctrl 多选，鼠标中键平移。'}}　100% 为适应宽度。</small>
    </section>
    <section class="box inspector">
      <div class="row"><h2>第 {{page}} 页</h2><i/><small>v{{latest.revision}}</small>
        <select v-model="status" aria-label="审核状态"><option v-for="(text,k) in labels" :key="k" :value="k">{{text}}</option></select>
      </div>
      <div class="row"><button class="solid" @click="detect" :disabled="!ready">自动分格</button>
        <button @click="addFull" :disabled="!ready">整页作一格</button>
        <button @click="undo" :disabled="!history.length">撤销</button></div>
      <select v-if="versions.length" aria-label="历史版本" v-model="previous" @change="review">
        <option :value="0">对照已保存版本…</option>
        <option v-for="v in versions" :key="v.revision" :value="v.revision">v{{v.revision}} · {{v.boxes.length}} 格 · {{labels[v.status]}}</option>
      </select>
      <div v-if="compare!==null" class="suggestions">
        <p>橙色虚线 · {{compareLabel}} {{compare.length}} 格</p>
        <small>采用后先替换当前草稿，保存后才产生新版本。</small>
        <div class="row"><button @click="useSuggestion">采用为草稿</button><button @click="compare=null;previous=0">保留当前</button></div>
      </div>
      <div class="row"><h2>阅读顺序 · {{boxes.length}} 格</h2><i/>
        <button @click="selected=boxes.map(b=>b.id)">全选</button><button @click="selected=[]">清空选择</button></div>
      <div class="choices">
        <button v-for="(b,i) in boxes" :key="b.id" :aria-pressed="selected.includes(b.id)" :class="{solid:selected.includes(b.id)}" @click="toggle(b.id)">{{number(i)}}</button>
        <small v-if="!boxes.length">暂无分格，试试「自动分格」或「＋ 框选」。</small>
      </div>
      <div class="edits">
        <button :disabled="selected.length!==1||boxes[0]===focus" @click="reorder(-1)">提前</button>
        <button :disabled="selected.length!==1||boxes.at(-1)===focus" @click="reorder(1)">延后</button>
        <button :disabled="selected.length!==1" @click="split('h')">拆成上下</button>
        <button :disabled="selected.length!==1" @click="split('v')">拆成左右</button>
        <button :disabled="selected.length<2" @click="merge">合并所选</button>
        <button :disabled="!selected.length" @click="remove">删除所选</button>
      </div>
      <h2>制作镜头 · 已选 {{selected.length}} 格</h2>
      <small>按阅读顺序入镜，自动保存当前页。新镜头不要求命名。</small>
      <button class="solid" :disabled="!selected.length||!ready" @click="transfer('new')">新建场景并加入</button>
      <button :disabled="!selected.length||!ready" @click="transfer('append')">追加到 {{sceneTitle}}</button>
      <button v-if="target" :disabled="selected.length!==1||!ready" @click="transfer('replace')">替换当前镜头 {{target.id.slice(0,5)}} 的关键帧</button>
    </section>
  </template>
  </fieldset>
</main>
</template>
<style scoped>
.reader{padding:12px 1.5vw}
.reader-grid{border:0;margin:0;padding:0;display:grid;grid-template-columns:clamp(185px,17vw,265px) minmax(0,1fr) clamp(270px,24vw,360px);gap:12px;min-width:0}
.box{padding:14px;display:flex;flex-direction:column;gap:12px;max-height:calc(100vh - 98px);overflow:auto}
.welcome{grid-column:span 2;justify-content:center;align-items:center;min-height:50vh}
.shelf .catalog,.book-list{display:grid;gap:6px;grid-template-columns:minmax(0,1fr)}
.book-list{max-height:21vh;overflow:auto;flex-shrink:0}
.book-list button{text-align:left;overflow-wrap:anywhere}
.pages{display:grid;grid-template-columns:repeat(auto-fit,minmax(37px,1fr));gap:4px;overflow:auto;min-height:115px}
.pages button{font:13px/1.6 Consolas;padding:5px 0}
.pages .done{background:#ceebe0}.pages .fix,.suggestions{background:#fff1d5;color:#7a4a12}
.pages .here{border:2px solid #216960;font-weight:bold}
progress{accent-color:#17635e;width:100%}
button,select{padding:6px 9px;font-size:13px;overflow-wrap:anywhere}
.row{gap:6px}.canvas .row strong{max-width:50%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
input[type=number]{width:68px;padding:5px}
.canvas{height:calc(100vh - 98px)}
.viewport{overflow:auto;flex:1;min-height:240px;background:#dde2de;border-radius:5px;padding:8px}
.paper{margin:auto;position:relative;user-select:none;touch-action:none}
.region,.suggest{position:absolute;border:2px solid #167769;background:#17635e0b;cursor:move}
.region span{position:absolute;top:0;left:0;padding:0 5px;background:#17635e;color:white;font-size:12px;pointer-events:none}
.region.chosen{z-index:2;background:#2c66c824;border-color:#2659bb}
.chosen span{background:#2659bb}
.suggest{z-index:3;border:3px dashed #ec8324;pointer-events:none}
.region b{position:absolute;background:white;border:2px solid #2659bb;width:13px;height:13px;border-radius:3px;cursor:nwse-resize}
.nw,.ne{top:-7px}.sw,.se{bottom:-7px}.nw,.sw{left:-7px}.ne,.se{right:-7px}
.region .ne,.region .sw{cursor:nesw-resize}
.draw,.draw .region{cursor:crosshair}.pan,.pan .region{cursor:grab}
.choices,.edits{display:grid;grid-template-columns:repeat(2,1fr);gap:6px}
.choices{grid-template-columns:repeat(auto-fit,minmax(45px,1fr))}
.suggestions{padding:10px;border-radius:6px}.suggestions .row{margin-top:6px}
@media(max-width:940px){.reader-grid{grid-template-columns:1fr 270px}.shelf{grid-column:1/-1;max-height:240px}.pages{min-height:75px}.box{max-height:none}.shelf{max-height:220px}}
@media(max-width:670px){.reader-grid{display:flex;flex-direction:column}.canvas{height:75vh}}
</style>
