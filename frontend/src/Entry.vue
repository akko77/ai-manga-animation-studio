<script setup lang="ts">
import {ref,onMounted} from 'vue'
import App from './App.vue'
import ProjectCenter from './ProjectCenter.vue'
import {projects,projectId,session,type Project} from './projects'
const ready=ref(false),error=ref('')
onMounted(async()=>{
  if(!projectId)return
  try{
    session.project=await projects<Project>('/'+encodeURIComponent(projectId)+'/enter','POST')
    document.title=session.project.name+' · Manga Animation Studio'
    ready.value=true
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
})
</script>
<template>
<ProjectCenter v-if="!projectId"/>
<App v-else-if="ready"/>
<main v-else-if="error"><div role="alert">{{error}}</div><a href="/">返回项目中心</a></main>
<main v-else>正在打开项目…</main>
</template>
