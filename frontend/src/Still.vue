<script setup lang="ts">
import {apiRoot} from './projects'
import {ref,watch} from 'vue'
import type {Focus} from './layout'
const props=defineProps<{asset:string,alt:string,focus?:Focus}>()
const unavailable=ref(false)
watch(()=>props.asset,()=>unavailable.value=false)
</script>
<template>
  <img v-if="!unavailable" draggable="false" :src="apiRoot+'media/'+encodeURIComponent(asset)" :alt="alt"
    :style="{objectFit:focus?.mode??'contain',objectPosition:focus?focus.x+'% '+focus.y+'%':'center'}"
    @error="unavailable=true">
  <div v-else class="missing">{{asset}} · {{alt}}<br>未连接本地图片</div>
</template>
