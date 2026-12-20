<script setup lang="ts">
import {description,type Book} from './books'
const props=defineProps<{books:Book[],catalog:string[],value:string}>()
const emit=defineEmits<{choose:[id:string]}>()
function select(el:HTMLSelectElement){
  const id=el.value
  el.value=props.value
  emit('choose',id)
}
</script>
<template>
<select :value="value" @change="select($event.target as HTMLSelectElement)">
  <option value="" disabled>从书库选择</option>
  <option v-if="value==='sample'" value="sample">示例原页</option>
  <optgroup v-if="books.length" label="已导入">
    <option v-for="b in books" :key="b.id" :value="b.id">{{[b.title,description(b)].filter(Boolean).join(' · ')}} · {{b.kind==='images'?'图片':b.kind.toUpperCase()}} · {{b.pages}} 页</option>
  </optgroup>
  <optgroup v-if="catalog.length" label="本机书库">
    <option v-for="f in catalog" :key="f" :value="'local:'+f" :title="f">{{f.split('/').pop()}}</option>
  </optgroup>
  <optgroup label="只读引用">
    <option value="pick:file">引用文件…</option>
    <option value="pick:folder">引用图片目录…</option>
  </optgroup>
</select>
</template>
<style scoped>
select{flex:1;padding:5px 8px;text-overflow:ellipsis}
</style>
