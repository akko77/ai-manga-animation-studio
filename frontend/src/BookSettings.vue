<script setup lang="ts">
import {onMounted,ref} from 'vue'
import {request} from './layout'
import {pickBook,type Book} from './books'

type Source={revision:number,external:boolean,name:string,path:string,count:number,missing:number,firstMissing:string}
const props=defineProps<{book:Book}>()
const emit=defineEmits<{close:[changed:boolean]}>()
const dialog=ref<HTMLDialogElement>(),error=ref(''),busy=ref(''),notice=ref('')
const source=ref<Source>(),changed=ref(false)
const {id,title,volume,chapter,edition,language,direction,tags}=props.book
const draft=ref({title,volume,chapter,edition,language,direction,tags})
const revision=ref(props.book.revision)
const url='books/'+id
function close(){if(!busy.value)emit('close',changed.value)}
async function work(label:string,task:()=>Promise<void>){
  if(busy.value)return
  busy.value=label;error.value='';notice.value=''
  try{await task()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=''}
}
async function inspect(){
  source.value=await request(url+'/source')
  if(source.value?.revision!==revision.value)throw new Error('其他窗口已修改，关闭后重新打开书籍设置。')
}
onMounted(()=>{
  dialog.value?.showModal()
  work('正在检查文件…',inspect)
})
function save(){
  work('正在保存…',async()=>{
    await request(url,'PATCH',{...draft.value,expected:revision.value})
    emit('close',true)
  })
}
function change(kind:'file'|'folder'|'copy'){
  const copy=kind==='copy'
  if(copy&&!confirm('复制原件到本项目并改用副本？外部文件会保留。'))return
  work(copy?'正在复制并核对内容…':'请在系统窗口选择相同原件，随后将核对整本内容…',async()=>{
    const result=copy?await request(url+'/copy?expected='+revision.value,'POST')
      :await pickBook(kind==='folder',id,revision.value)
    if(!result)return
    changed.value=true;revision.value++
    await inspect()
    notice.value=copy?'已改用项目副本':'已重新连接原件'
  })
}
</script>
<template>
<dialog ref="dialog" aria-label="书籍设置" @cancel.prevent="close">
  <div class="row"><h2>书籍设置</h2><small>{{book.kind==='images'?'图片':book.kind.toUpperCase()}} · {{book.pages}} 页</small>
    <i/><button :disabled="!!busy" @click="close">关闭</button></div>
  <form @submit.prevent="save">
    <label class="wide">书名<input v-model.trim="draft.title" required maxlength="300"></label>
    <label>卷<input v-model.trim="draft.volume" maxlength="60" placeholder="选填"></label>
    <label>话<input v-model.trim="draft.chapter" maxlength="60" placeholder="选填"></label>
    <label>版别<input v-model.trim="draft.edition" maxlength="80" placeholder="如 单行本"></label>
    <label>语言<input v-model.trim="draft.language" maxlength="60" placeholder="如 日语"></label>
    <label>阅读方向<select v-model="draft.direction">
      <option value="">保持默认</option><option value="rtl">从右往左</option><option value="ltr">从左往右</option>
    </select></label>
    <label>标签<input v-model.trim="draft.tags" maxlength="300" placeholder="用空格或逗号分隔"></label>
    <div class="row wide"><small>方向只影响翻页与新分格，保留已有顺序。</small><i/>
      <button class="solid" :disabled="!!busy||!draft.title">保存资料</button></div>
  </form>
  <section v-if="source" class="detail">
    <div class="row"><b>文件来源 · {{source.external?'引用原件':'项目副本'}}</b><i/>
      <small>{{source.count}} 个文件</small></div>
    <p class="path">{{source.count>1?'首张 · ':''}}{{source.path||source.name}}</p>
    <p v-if="source.missing" class="warning">{{source.missing}} 个文件缺失或已变化 · {{source.firstMissing}}</p>
    <small>重新定位会改用外部原件，仅接受内容和顺序一致的文件。来源变更立即生效。</small>
    <div class="row">
      <button v-if="source.count===1" :disabled="!!busy" @click="change('file')">重新定位文件</button>
      <button v-if="book.kind==='images'" :disabled="!!busy" @click="change('folder')">重新定位图片目录</button>
      <button v-if="source.external" :disabled="!!busy||!!source.missing" @click="change('copy')">复制到项目</button>
    </div>
  </section>
  <div v-if="error" role="alert">{{error}}</div>
  <small role="status" v-if="busy||notice">{{busy||notice}}</small>
</dialog>
</template>
<style scoped>
dialog{width:min(550px,95vw)}
form{grid-template-columns:repeat(2,minmax(0,1fr));margin:16px 0;gap:12px}
label{gap:4px;font-size:13px}
.wide{grid-column:1/-1}
.detail{margin-bottom:0}
.detail .row:last-child{margin-top:10px;gap:6px}
.path{font-size:13px;color:#415953;margin-bottom:6px;max-height:5em;overflow:auto}
.warning{color:#9b441c}
[role]{display:block;margin-top:12px}
</style>
