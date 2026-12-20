<script setup lang="ts">
import type {Book} from './books'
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
    <option v-for="b in books" :key="b.id" :value="b.id">{{b.title}} · {{b.kind==='images'?'图片':b.kind.toUpperCase()}} · {{b.pages}} 页</option>
  </optgroup>
  <optgroup v-if="catalog.length" label="本机书库">
    <option v-for="f in catalog" :key="f" :value="'local:'+f" :title="f">{{f.split('/').pop()}}</option>
  </optgroup>
</select>
</template>
<style scoped>
select{flex:1;padding:5px 8px;text-overflow:ellipsis}
</style>
