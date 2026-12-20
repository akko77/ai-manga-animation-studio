<script setup lang="ts">
defineProps<{page:number,total:number,rtl?:boolean,side?:string,min?:number,locked?:boolean}>()
const emit=defineEmits<{go:[n:number]}>()
</script>
<template>
<div class="row turn" :class="{rtl}">
  <button :disabled="locked||page<=(min??1)" :aria-label="side?side+'上一页':undefined"
    title="上一页" @click="emit('go',page-1)">{{rtl?'›':'‹'}}</button>
  <slot/>
  <button :disabled="locked||!page||page>=total" :aria-label="side?side+'下一页':undefined"
    title="下一页" @click="emit('go',page+1)">{{rtl?'‹':'›'}}</button>
</div>
</template>
<style scoped>
.turn{gap:6px;padding:0;flex-wrap:nowrap}
.turn.rtl{flex-direction:row-reverse}
button{padding:5px 9px}
</style>
