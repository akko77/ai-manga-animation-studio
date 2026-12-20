<script setup lang="ts">
import {computed,ref,nextTick} from 'vue'
import {request} from './layout'

type Source={label:string,title:string,pages:number[]}
export type SceneInfo={id:string,title:string,name:string,defaultName:string,prefix:string,sources:Source[]}
const props=defineProps<{scenes:SceneInfo[],active:string,busy:boolean}>()
const emit=defineEmits<{choose:[id:string],renamed:[info:SceneInfo],remove:[],trash:[]}>()
const menu=ref<HTMLDetailsElement>()
function closeMenu(){if(menu.value)menu.value.open=false}
function blurMenu(e:FocusEvent){
  if(!menu.value?.contains(e.relatedTarget as Node|null))closeMenu()
}
const current=computed(()=>props.scenes.find(s=>s.id===props.active))
const edit=ref<HTMLDialogElement>(),search=ref<HTMLDialogElement>()
const query=ref(''),name=ref(''),error=ref(''),saving=ref(false)
const searchBox=ref<HTMLInputElement>(),nameBox=ref<HTMLInputElement>()
const normalize=(s:string)=>s.normalize('NFKC').toLowerCase()
const compact=(s:string)=>normalize(s).replace(/[\s_·-]/g,'')
const matches=computed(()=>{
  const tokens=normalize(query.value.trim()).split(/\s+/)
  return props.scenes.filter(s=>{
    const text=compact([s.title,s.defaultName,...s.sources.map(r=>r.title)].join(' '))
    const refs=s.sources.filter(r=>tokens.every(t=>{
      const volume=t.match(/^(?:第)?(\d+(?:\.\d+)?)卷$/)||t.match(/^(?:vol\.?|卷)(\d+(?:\.\d+)?)$/)
      if(volume)return Number(r.label.match(/^第([\d.]+)卷(?:_|$)/)?.[1])===Number(volume[1])
      const page=t.match(/^(?:p\.?|第)?(\d+)页?$/)
      if(page)return r.pages.includes(Number(page[1]))||(/^\d+$/.test(t)&&compact(s.name).includes(t))
      return text.includes(compact(t))
    }))
    return refs.length>0||(!s.sources.length&&tokens.every(t=>text.includes(compact(t))))
  })
})
function openSearch(){
  query.value=''
  search.value?.showModal()
  nextTick(()=>searchBox.value?.focus())
}
function choose(id:string){search.value?.close();emit('choose',id)}
function openRename(){
  name.value=current.value?.name||''
  error.value=''
  edit.value?.showModal()
  nextTick(()=>nameBox.value?.select())
}
async function submit(){
  if(!current.value||saving.value)return
  saving.value=true
  try{
    const info=await request('scenes/'+props.active+'/name','PATCH',{
      name:name.value.trim(),expectedName:current.value.name
    })
    emit('renamed',info)
    edit.value?.close()
  }catch(e){error.value=e instanceof Error?e.message:'保存失败'}
  finally{saving.value=false}
}
</script>

<template>
  <button :disabled="busy||!current" @click="openSearch">搜索场景</button>
  <details ref="menu" @focusout="blurMenu" @keydown.esc="closeMenu">
    <summary role="button" aria-label="场景操作">场景操作 ⋯</summary>
    <div class="menu" @click="closeMenu">
      <button :disabled="busy||!current" @click="openRename">重命名</button>
      <button :disabled="busy" @click="emit('trash')">回收站</button>
      <button class="danger" :disabled="busy||!current" @click="emit('remove')">删除场景</button>
    </div>
  </details>
  <dialog ref="search" aria-label="搜索场景">
    <div class="row"><h2>搜索场景</h2><i/><button @click="search?.close()">关闭</button></div>
    <input ref="searchBox" type="search" v-model="query" aria-label="搜索关键词"
      placeholder="页码、卷号、书名或名称" @keydown.enter.prevent="matches.length===1&&choose(matches[0].id)">
    <small>例如 52、P052、第9卷 或「09卷 52」。找到 {{matches.length}} 个场景</small>
    <div class="results">
      <button v-for="s in matches" :key="s.id" :class="{current:s.id===active}" @click="choose(s.id)">
        <strong>{{s.title}}</strong>
        <small>{{s.defaultName}} · {{s.sources.map(r=>r.title).join(' / ')}}{{s.id===active?' · 当前':''}}</small>
      </button>
      <p v-if="!matches.length">没有匹配项，请换个页码或关键词。</p>
    </div>
  </dialog>
  <dialog ref="edit" aria-label="重命名场景">
    <form v-if="current" @submit.prevent="submit">
      <h2>重命名场景</h2>
      <label>自定义名称（选填）
        <input ref="nameBox" v-model="name" maxlength="80" :placeholder="current.defaultName">
      </label>
      <div class="detail"><small>显示预览</small><p>{{[current.prefix,name.trim()||current.defaultName].filter(Boolean).join('_')}}</p></div>
      <small>卷号和页码随镜头来源更新。清空名称并保存可恢复自动命名。</small>
      <div role="alert" v-if="error">{{error}}</div>
      <div class="row"><button type="button" @click="name=''">清空名称</button><i/>
        <button type="button" :disabled="saving" @click="edit?.close()">取消</button>
        <button class="solid" :disabled="saving">保存</button>
      </div>
    </form>
  </dialog>
</template>
<style scoped>
details{position:relative}
summary{cursor:pointer;list-style:none;background:white;border:1px solid var(--line);border-radius:6px;padding:7px 12px}
.menu{position:absolute;top:calc(100% + 5px);z-index:5;display:grid;width:132px;padding:5px;background:white;border:1px solid var(--line);border-radius:8px;box-shadow:0 6px 18px #203b3524}
.menu button{border:none;text-align:left}
.menu button:hover{background:#f2f6f3}
dialog{width:min(560px,94vw)}
input{width:100%;margin-top:10px}
.results{display:grid;gap:7px;margin-top:14px;max-height:50vh;overflow:auto}
.results button{text-align:left;overflow-wrap:anywhere}
.results small{display:block;margin-top:4px}
</style>
