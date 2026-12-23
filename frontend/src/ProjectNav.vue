<script setup lang="ts">
import {ref} from 'vue'
import AssetLibrary from './AssetLibrary.vue'
import DialogueDesk from './DialogueDesk.vue'
import PromptTemplates from './PromptTemplates.vue'
import type {PlannedPage} from './episodes'
import {goProject,session,projects,type Listing,type Project} from './projects'
const props=defineProps<{busy:boolean,dirty?:boolean,save?:()=>Promise<void>,shot?:string,here?:PlannedPage,original?:boolean}>()
const lines=ref(false)
const templates=ref(false)
const current=session.project!
const chooser=ref<HTMLDialogElement>(),warning=ref<HTMLDialogElement>()
const items=ref<Project[]>([]),next=ref<Project>(),saving=ref(false),error=ref('')
async function open(){
  error.value=''
  chooser.value?.showModal()
  try{items.value=(await projects<Listing>()).items.filter(p=>p.id!==current.id&&p.available)}
  catch(e){error.value=String(e)}
}
function choose(item?:Project){
  chooser.value?.close()
  next.value=item
  if(props.dirty)warning.value?.showModal()
  else goProject(item?.id)
}
async function saveAndGo(){
  saving.value=true
  try{
    await props.save!()
    goProject(next.value?.id)
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{saving.value=false}
}
</script>
<template>
<button class="project" :title="current.name" :disabled="busy" aria-label="切换项目" @click="open">{{current.name}}　⌄</button>
<button :disabled="busy" @click="choose()">项目中心</button>
<AssetLibrary :disabled="busy" :shot="original?undefined:shot"/>
<button :disabled="busy" @click="lines=true">台词管理</button>
<button :disabled="busy" @click="templates=true">模板管理</button>
<Teleport to="body">
  <PromptTemplates v-if="templates" @close="templates=false"/>
  <DialogueDesk v-if="lines" :here="here" :shot="shot" @close="lines=false"/>
</Teleport>
<dialog ref="chooser" aria-label="切换项目">
  <div class="row"><h2>切换项目</h2><i/><button @click="chooser?.close()">取消</button></div>
  <div v-if="error" role="alert">{{error}}</div>
  <button class="option" v-for="p in items" :key="p.id" @click="choose(p)"><b>{{p.name}}</b><br><small>{{p.path}}</small></button>
  <button class="option" @click="choose()">返回项目中心 · 新建或打开其他项目</button>
</dialog>
<dialog ref="warning" aria-label="保留当前修改" @cancel.prevent="!saving&&warning?.close()">
  <h2>保存当前页的修改？</h2>
  <p>即将离开「{{current.name}}」，前往{{next?'「'+next.name+'」':'项目中心'}}。</p>
  <div v-if="error" role="alert">{{error}}</div>
  <div class="row">
    <button :disabled="saving" @click="warning?.close()">取消</button>
    <button :disabled="saving" @click="goProject(next?.id)">放弃并切换</button>
    <button class="solid" :disabled="saving" @click="saveAndGo">保存并切换</button>
  </div>
</dialog>
</template>
<style scoped>
.project{max-width:min(240px,45vw);overflow:hidden;white-space:nowrap;text-overflow:ellipsis;color:#f5d6a7;font-weight:bold}
dialog{color:#25353b;overflow-wrap:anywhere}
dialog button:not(.solid){background:white;border-color:#cfd8d3}
dialog small{color:#607570}.option{width:100%;text-align:left;margin-top:10px;overflow-wrap:anywhere}
p{margin:14px 0}
</style>
