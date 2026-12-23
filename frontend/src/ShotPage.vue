<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue'
import {request,number,type Card,type Shot} from './layout'
import {apiRoot} from './projects'
import type {Book} from './books'
import PageTurn from './PageTurn.vue'
import CompareReader from './CompareReader.vue'
import Still from './Still.vue'

const props=defineProps<{cards:Map<string,Card>,shots:Shot[],sid:string}>()
const emit=defineEmits<{go:[index:number],preview:[src:string]}>()
const card=computed(()=>props.cards.get(props.sid)!)
const page=ref(card.value.page),comparing=ref(false),warning=ref('')
const books=ref<Book[]>([]),sample=ref<number[]>([])
const book=computed(()=>books.value.find(b=>b.id===card.value.book))
const key=computed(()=>(card.value.book?card.value.book+'-':'p')+page.value)
const entries=computed(()=>props.shots.flatMap((s,i)=>{
  const c=props.cards.get(s.id)!
  return c.book===card.value.book&&c.page===page.value?[{id:s.id,i,box:c.panel}]:[]
}))
const sheet=ref<HTMLElement>()
watch(()=>props.sid,()=>{page.value=card.value.page;sheet.value?.scrollTo(0,0)})
onMounted(async()=>{
  try{
    const data=await request('library')
    books.value=data.books;sample.value=data.preview
  }catch{warning.value='书库暂不可用，仍可查看本镜。'}
})
</script>
<template>
<section class="sheet" ref="sheet">
  <div class="row">
    <h2>原作上下文</h2><i/>
    <PageTurn v-if="card.page" :page="page" :total="book?.pages??sample.at(-1)??page"
      :min="card.book?1:sample[0]" :rtl="book?.direction==='rtl'" side="原作" @go="page=$event">
      <b>P. {{page}}</b>
    </PageTurn>
  </div>
  <template v-if="card.page">
    <div class="row tools">
      <small class="book" :title="book?.title">{{book?.title||card.source}}</small>
      <button v-if="page!==card.page" @click="page=card.page">回本镜</button>
      <button @click="emit('preview',apiRoot+'media/'+key)">放大原页</button>
      <button @click="comparing=true">对照阅读</button>
    </div>
    <small v-if="warning">{{warning}}</small>
    <div class="page">
      <Still :key="key" :asset="key" alt="漫画原页"/>
      <template v-for="{id,box,i} in entries" :key="id">
        <button v-if="box" :class="{here:id===sid}" :aria-label="'原页区域 '+number(i)" @click="emit('go',i)"
          :style="{left:box.x*100+'%',top:box.y*100+'%',width:(box.r-box.x)*100+'%',height:(box.b-box.y)*100+'%'}">
          <span>{{number(i)}}</span>
        </button>
      </template>
    </div>
    <div class="row keys"><small>{{entries.length?'本页镜头':'本场无关联镜头'}}</small>
      <button v-for="e in entries" :key="e.id" :class="{solid:e.id===sid}" @click="emit('go',e.i)">{{number(e.i)}}</button>
    </div>
    <CompareReader v-if="comparing" :main-id="card.book||'sample'" :start-page="page" @close="comparing=false"/>
  </template>
  <p v-else>原创补镜没有漫画原页。可直接写稿，或回到编排补充关键帧。</p>
  <slot/>
</section>
</template>
<style scoped>
.sheet{min-width:0;overflow:auto;padding:14px;scrollbar-width:thin}
.tools{gap:5px;margin:6px 0 10px}
.book{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.page{position:relative;width:fit-content;max-width:100%;margin:auto}
.page :deep(img){width:auto;max-width:100%;max-height:max(380px,calc(100dvh - 332px))}
.page :deep(.missing){height:32vh;background:#f2f3ee}
.page:not(:has(img)) button{display:none}
.page button{position:absolute;padding:0;border:1px dashed #35646090;background:transparent;border-radius:0}
.page span{position:absolute;top:0;left:0;font-size:12px;background:#213f40aa;color:white;padding:1px 6px}
.page .here,.page button:hover{border:2px solid #ce821e;background:#f8b04322}
.page .here span,.page button:hover span{background:#ad6514}
.keys{gap:5px;margin:12px 0}
.row button{padding:4px 8px;font-size:13px}
p{margin:18px 0;color:#607570}
</style>
