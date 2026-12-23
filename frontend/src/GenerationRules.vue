<script setup lang="ts">
import {ref,onMounted,onBeforeUnmount,computed} from 'vue'
import {request} from './layout'
import {reference,type Profile} from './generation'

const props=defineProps<{profile:Profile}>()
const emit=defineEmits<{close:[],saved:[p:Profile],removed:[]}>()
const modal=ref<HTMLDialogElement>(),busy=ref(false),error=ref('')
const form=ref({...props.profile.body})
const limits={images:'图片数',audio:'音频数',seconds:'时长（秒）',chars:'字数'}
const formats={'方括号':'[{文件名}]','裸名':'{文件名}','@ 文件名':'@{文件名}','按序号':'图{序号}'}
const sample=ref('[音色样本...]')
const dirty=computed(()=>JSON.stringify(form.value)!==JSON.stringify(props.profile.body))
function close(){
  if(!busy.value&&(!dirty.value||confirm('放弃未保存的平台规则？')))emit('close')
}
function prevent(e:BeforeUnloadEvent){if(dirty.value||busy.value)e.preventDefault()}
onMounted(()=>{modal.value?.showModal();window.addEventListener('beforeunload',prevent)})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
async function submit(action:'update'|'new'|'remove'){
  if(busy.value)return
  const {id,revision}=props.profile
  if(action==='remove'&&!confirm('删除当前项目中的这套平台规则？'))return
  if(action==='update'&&!confirm('使用这套规则的批次会同步更新，继续吗？'))return
  busy.value=true;error.value=''
  try{
    const path='generation-profiles'
    if(action==='remove'){
      await request(path+'/'+id+'?revision='+revision,'DELETE')
      emit('removed')
    }else{
      const body={...form.value}
      for(const key of Object.keys(limits) as (keyof typeof limits)[]){
        if(String(body[key])==='')body[key]=null
      }
      emit('saved',await request(path,'POST',{body,...action==='new'?{revision:0}:{id,revision}}))
    }
  }catch(e){error.value=String(e)}
  finally{busy.value=false}
}
</script>
<template>
<dialog ref="modal" aria-label="平台规则" @cancel.stop.prevent="close">
  <div class="row"><h2>平台规则</h2><i/><button :disabled="busy" @click="close">关闭规则</button></div>
  <form @submit.prevent="submit('update')">
    <div class="pair">
      <label>平台<input v-model="form.platform" required maxlength="100"></label>
      <label>模型<input v-model="form.model" required maxlength="100"></label>
    </div>
    <div class="row">
      <button type="button" v-for="(v,k) in formats" :key="k" :class="{current:v===form.pattern}" @click="form.pattern=v">{{k}}</button>
    </div>
    <label>引用方式<input v-model="form.pattern" required maxlength="100"></label>
    <small>可用 {文件名} 和 {序号} 自由组合，序号从 1 开始。</small>
    <div class="sample"><label>网站标签试填<input v-model="sample"></label>
      <b>{{reference(form.pattern,sample,1)}}</b></div>
    <b>上限　<small>留空不限制，0 表示不允许</small></b>
    <div class="limits">
      <label v-for="(name,k) in limits" :key="k">{{name}}<input type="number" v-model="form[k]" min="0" max="100000000"></label>
    </div>
    <small>规则由当前项目共享。要使用另一套规则，请修改平台或模型名后另存。</small>
    <div v-if="error" role="alert">{{error}}</div>
    <div class="row">
      <button type="button" v-if="profile.id!=='updream'" class="danger" :disabled="busy" @click="submit('remove')">删除规则</button>
      <i/><button type="button" :disabled="busy" @click="submit('new')">另存为新规则</button>
      <button class="solid" :disabled="busy||!dirty">更新规则</button>
    </div>
  </form>
</dialog>
</template>
<style scoped>
dialog{width:min(560px,94vw)}
form{margin-top:18px;gap:12px}
.pair,.limits,.sample{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:end;gap:10px}
.limits{grid-template-columns:repeat(auto-fit,minmax(95px,1fr))}
.sample{padding:12px;background:#eaf3ee;border-radius:8px;align-items:center;color:var(--teal)}
label{min-width:0}
</style>
