<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,ref} from 'vue'
import {request} from './layout'
import {apiRoot} from './projects'
import {takeFiles} from './books'
import Still from './Still.vue'

defineProps<{disabled:boolean,shot?:string}>()
const emit=defineEmits<{closed:[]}>()
const kinds=['角色','造型','音色','背景','画风','道具','其他'] as const
type Kind=typeof kinds[number]
type Attachment={name:string,key:string,file?:File}
export type Item={id:string,revision:number,kind:Kind,name:string,owner:string,note:string,files:Attachment[]}
const blank=(kind:Kind='角色',owner=''):Item=>({id:'',revision:0,kind,name:'',owner,note:'',files:[]})
const picker=ref<HTMLInputElement>()
const dialog=ref<HTMLDialogElement>(),zoom=ref<HTMLDialogElement>(),large=ref('')
const items=ref<Item[]>([]),draft=ref(blank()),original=ref('')
const query=ref(''),filter=ref<Kind|''>(''),busy=ref(false),opened=ref(false)
const error=ref(''),notice=ref(''),broken=ref(new Set<string>())
const dirty=computed(()=>opened.value&&original.value!==JSON.stringify(draft.value))
const roles=computed(()=>items.value.filter(i=>i.kind==='角色'))
const children=computed(()=>draft.value.id?items.value.filter(i=>i.owner===draft.value.id):[])
const roleMap=computed(()=>new Map(roles.value.map(r=>[r.id,r])))
const ownerName=(i:Item)=>roleMap.value.get(i.owner)?.name
const matches=computed(()=>{
  const words=query.value.trim().toLowerCase().split(/\s+/)
  return items.value.filter(i=>{
    if(filter.value&&filter.value!==i.kind)return false
    const text=[i.name,i.kind,i.note,ownerName(i),
      ...i.files.map(f=>f.name)].join(' ').toLowerCase()
    return words.every(word=>text.includes(word))
  })
})
const voice=computed(()=>draft.value.kind==='音色')
const source=(i:Item,f:Attachment)=>f.file?f.key:apiRoot+'assets/'+i.id+'/'+f.key
function preview(src:string){
  large.value=src
  zoom.value?.showModal()
}
function discard(){
  return !dirty.value||confirm('放弃这条资料尚未保存的修改？')
}
function prevent(e:BeforeUnloadEvent){if(dirty.value||busy.value)e.preventDefault()}
function release(){
  for(const f of draft.value.files)if(f.file)URL.revokeObjectURL(f.key)
  window.removeEventListener('beforeunload',prevent)
}
onBeforeUnmount(release)
function select(item:Item,force=false){
  if(!force&&!discard())return
  release()
  draft.value={...item,files:[...item.files]}
  original.value=JSON.stringify(draft.value)
  error.value=notice.value=''
  broken.value.clear()
  window.addEventListener('beforeunload',prevent)
  nextTick(()=>dialog.value?.querySelector('section')?.scrollTo(0,0))
}
function changeKind(e:Event){
  const el=e.target as HTMLSelectElement
  const item=draft.value
  const kind=el.value as Kind
  const clearFiles=(kind==='音色')!==voice.value
  const clearOwner=kind!=='造型'&&kind!=='音色'
  if(((clearFiles&&item.files.length)||(clearOwner&&item.owner))
      &&!confirm('更换类别将移除不适用的附件或角色关联，继续吗？')){
    el.value=item.kind
    return
  }
  if(clearFiles)while(item.files.length)removeFile(0)
  if(clearOwner)item.owner=''
  item.kind=kind
}
function close(){
  if(busy.value||!discard())return
  release()
  opened.value=false
  dialog.value?.close()
  emit('closed')
}
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true
  error.value=notice.value=''
  try{await action()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false}
}
async function load(id=''){
  items.value=await request('assets')
  select(items.value.find(i=>i.id===id)??items.value[0]??blank(),true)
}
function open(){
  query.value=filter.value=''
  items.value=[]
  select(blank(),true)
  opened.value=true
  dialog.value?.showModal()
  run(()=>load())
}
function addFiles(el:HTMLInputElement){
  const files=takeFiles(el)
  if(!files.length)return
  for(const file of files)draft.value.files.push({name:file.name,key:URL.createObjectURL(file),file})
  if(!draft.value.name.trim())draft.value.name=files[0].name.replace(/\.[^.]+$/,'').slice(0,100)
  notice.value=error.value=''
}
function removeFile(index:number){
  const [file]=draft.value.files.splice(index,1)
  if(file.file)URL.revokeObjectURL(file.key)
}
function save(){
  run(async()=>{
    const {revision,files,...item}=draft.value
    const form=new FormData()
    form.append('draft',JSON.stringify({...item,expected:revision,keep:files.filter(f=>!f.file).map(f=>f.key)}))
    for(const f of files)if(f.file)form.append('files',f.file)
    const {id}=await request('assets','POST',form)
    await load(id)
    if(!matches.value.some(i=>i.id===id))query.value=filter.value=''
    notice.value=files.length>draft.value.files.length?'已保存，重复附件已合并':'已保存到当前项目'
  })
}
function remove(){
  const item=draft.value
  if(!confirm('删除「'+item.name+'」的资料和未保存的修改？无法撤销，原文件与项目副本会保留。'))return
  run(async()=>{
    await request('assets/'+item.id+'?expected='+item.revision,'DELETE')
    await load(item.owner)
    notice.value='资料已删除'
  })
}
</script>

<template>
<button :disabled="disabled" @click="open">角色与素材</button>
<Teleport to="body">
<dialog ref="dialog" class="catalog" aria-label="角色与素材" @cancel.prevent="close" @keydown.stop>
  <div class="row top">
    <h2>角色与素材</h2><small>项目共享 · {{items.length}} 条</small><i/>
    <button :disabled="busy" @click="close">关闭</button>
  </div>
  <fieldset v-if="opened" :disabled="busy" class="columns">
    <nav>
      <input type="search" aria-label="搜索素材" v-model="query" placeholder="搜索名称、角色、备注或文件名">
      <div class="row">
        <select v-model="filter" aria-label="筛选类别">
          <option value="">全部类别</option><option v-for="k in kinds" :key="k">{{k}}</option>
        </select>
        <button class="solid" @click="select(blank(filter||'角色'))">＋ 新建{{filter||'资料'}}</button>
      </div>
      <div class="list">
        <button v-for="i in matches" :key="i.id" class="entry" :class="{current:i.id===draft.id}" @click="select(i)">
          <img v-if="i.kind!=='音色'&&i.files.length" :src="source(i,i.files[0])" loading="lazy" alt="">
          <strong v-else>{{i.kind}}</strong>
          <span><b>{{i.name}}</b><small>{{[i.kind,ownerName(i),i.files.length+' 个附件'].filter(Boolean).join(' · ')}}</small></span>
        </button>
        <p v-if="!matches.length&&!busy">{{items.length?'没有找到匹配的资料':'从右侧开始，先建角色或添加一份参考资料。'}}</p>
      </div>
      <button v-if="shot" class="reference" aria-label="查看当前分镜" @click="preview(apiRoot+'media/'+shot)">
        <Still :asset="shot" alt="当前分镜"/>当前分镜 · 点击放大
      </button>
    </nav>
    <form @submit.prevent="save">
      <section>
        <div class="row"><h2>{{draft.id?'编辑'+draft.kind:'新建资料'}}</h2>
          <small v-if="dirty">有未保存的修改</small><i/>
          <button type="button" v-if="draft.owner" @click="select(roleMap.get(draft.owner)!)">查看所属角色</button>
        </div>
        <div class="fields">
          <label>类别<select :value="draft.kind" :disabled="!!draft.id" @change="changeKind">
            <option v-for="k in kinds" :key="k">{{k}}</option>
          </select></label>
          <label>名称<input v-model="draft.name" maxlength="100" required :placeholder="draft.kind+'名称'"></label>
          <label v-if="draft.kind==='造型'||voice">所属角色<select v-model="draft.owner">
            <option value="">不指定角色</option><option v-for="r in roles" :key="r.id" :value="r.id">{{r.name}}</option>
          </select></label>
        </div>
        <label>备注<textarea v-model="draft.note" maxlength="5000" rows="3"
          :placeholder="voice?'可记录语言、参考台词、语气等':'可记录外观特征、适用场景或使用限制'"></textarea></label>
        <div v-if="draft.kind==='角色'&&draft.id" class="links row">
          <b>关联资料</b>
          <button type="button" @click="select(blank('造型',draft.id))">＋ 添加造型</button>
          <button type="button" @click="select(blank('音色',draft.id))">＋ 添加音色</button>
          <button type="button" class="current" v-for="i in children" :key="i.id" @click="select(i)">{{i.kind}} · {{i.name}}</button>
        </div>
        <div class="row">
          <b>{{voice?'音色参考':draft.kind==='角色'?'人设图':'参考图'}} · {{draft.files.length}}</b><i/>
          <button type="button" @click="picker?.click()">＋ 添加{{voice?'音频':'图片'}}</button>
          <input ref="picker" type="file" hidden multiple :accept="voice?'.wav,.mp3,.flac,.ogg':'.png,.jpg,.jpeg,.webp'"
            @change="addFiles($event.target as HTMLInputElement)">
        </div>
        <small>保存时复制到项目，原件保留。{{voice?'WAV、MP3、FLAC、OGG':'PNG、JPEG、WebP'}}，单个最多 32 MB。</small>
        <div class="files" :class="{audio:voice}">
          <div v-for="(f,index) in draft.files" :key="f.key" class="file">
            <p v-if="broken.has(f.key)">无法预览，请检查格式或重新添加文件</p>
            <audio v-else-if="voice" :src="source(draft,f)" preload="metadata" controls @error="broken.add(f.key)"></audio>
            <button type="button" v-else class="picture" @click="preview(source(draft,f))">
              <img :src="source(draft,f)" :alt="f.name" @error="broken.add(f.key)">
            </button>
            <div class="row"><span>{{f.name}}</span><button type="button" class="danger" @click="removeFile(index)">移除</button></div>
          </div>
        </div>
      </section>
      <footer>
        <div v-if="error" role="alert">{{error}}</div>
        <div class="row">
          <button type="button" v-if="draft.id" class="danger" @click="remove">删除资料</button>
          <i/><small role="status">{{busy?'处理中…':dirty?'':notice}}</small>
          <button class="solid" :disabled="!draft.name.trim()||!dirty">保存资料</button>
        </div>
      </footer>
    </form>
  </fieldset>
</dialog>
<dialog ref="zoom" class="zoom" aria-label="查看大图" @click="zoom?.close()" @keydown.stop>
  <img :src="large||undefined" alt="图片预览"><button @click="zoom?.close()">关闭大图</button>
</dialog>
</Teleport>
</template>

<style scoped>
.catalog{width:min(1080px,96vw);padding:0}
.top,footer{padding:14px 22px}
.top{border-bottom:1px solid var(--line)}
.reference{margin-top:auto;padding:6px;font-size:13px}
.reference :deep(img),.reference :deep(.missing){height:min(18vh,180px);object-fit:contain;margin-bottom:5px}
.columns{display:grid;grid-template-columns:31% 1fr;height:min(72vh,740px);padding:0;margin:0;border:0}
nav,form,section,.fields label{min-width:0;min-height:0}
nav{padding:18px 14px;background:#f4f6f4;display:flex;flex-direction:column;gap:12px;border-right:1px solid var(--line)}
nav select,.file span{flex:1;min-width:0}
.list,section{overflow:auto;scrollbar-width:thin}
.list p{padding:16px;color:#607570}
.entry{display:flex;align-items:center;width:100%;gap:12px;padding:9px;text-align:left;margin-bottom:6px}
.entry img,strong{width:48px;height:50px;object-fit:contain;background:#edf1ed;border-radius:4px;flex:none}
strong{display:grid;place-items:center;color:var(--teal);font-size:13px}
.entry small{display:block}
form{grid-template-rows:1fr auto;gap:0}
section{padding:20px 24px}
.fields{display:grid;grid-template-columns:110px 1fr 1fr;gap:12px;margin:17px 0 12px}
.fields label:nth-child(2):last-child{grid-column:span 2}
textarea{resize:vertical;margin-bottom:18px}
.links{padding:11px;background:#eff6f3;margin-bottom:16px;border-radius:7px}
.links button,.file .danger{padding:4px 9px;font-size:13px}
.files{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(190px,100%),1fr));gap:12px;margin-top:12px}
.file{padding:7px;border:1px solid var(--line);border-radius:7px;font-size:13px;min-width:0}
.file .row{margin-top:6px}
.picture{width:100%;background:#f6f5f1;border:none;padding:0}
.picture img{object-fit:contain;height:clamp(110px,15vh,180px)}
.audio{grid-template-columns:1fr}
audio{width:100%;height:40px}
footer{border-top:1px solid var(--line)}
.zoom{width:fit-content;padding:10px;background:#142927}
.zoom img{max-height:82vh;max-width:88vw;object-fit:contain;width:auto}
.zoom button{position:absolute;right:16px;top:16px}
@media(max-width:800px){
  .columns{grid-template-columns:1fr;grid-template-rows:34% 1fr;height:77vh}
  nav:has(.reference){display:grid;grid-template-columns:2fr 1fr;grid-template-rows:auto auto 1fr}
  .reference{grid-column:2;grid-row:1/4;margin:0}
  .reference :deep(img),.reference :deep(.missing){height:12vh}
  nav,.top,section,footer{padding:10px}
  nav{gap:5px}
  .fields{grid-template-columns:1fr 2fr}
  .fields label:nth-child(3){grid-column:span 2}
}
</style>
