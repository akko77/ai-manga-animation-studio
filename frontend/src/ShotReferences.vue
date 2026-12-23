<script setup lang="ts">
import {computed,ref} from 'vue'
import type {Item} from './AssetLibrary.vue'
import type {MaterialState} from './ShotMaterials.vue'
import {apiRoot} from './projects'

const props=defineProps<{scene:string,sid:string,materials:MaterialState,assets:Map<string,Item>,readonly:boolean,dialogue:string}>()
const emit=defineEmits<{preview:[url:string],insert:[text:string]}>()
const local=computed(()=>props.materials.scopes[props.sid]?.settings)
const defaults=computed(()=>props.materials.scopes['']?.settings)
const lines=computed(()=>props.materials.lines[props.sid]??[])
const file=(id:string,key:string)=>apiRoot+'assets/'+id+'/'+key
const panel=(crop:string)=>apiRoot+'scenes/'+props.scene+'/materials/'+props.sid+'/'+crop
const onlyShot=ref(false)
const people=computed(()=>{
  const roles=new Set([...(local.value?.people.map(p=>p.role)??[]),...lines.value.map(l=>l.role).filter(Boolean)])
  if(!onlyShot.value)for(const p of defaults.value?.people??[])roles.add(p.role)
  return [...roles].map(role=>{
    const p=local.value?.people.find(p=>p.role===role)
    const base=defaults.value?.people.find(p=>p.role===role)
    const who=props.assets.get(role)
    const look=props.assets.get(p?.look||base?.look||role)
    const source=p?.voice?p:base
    const voice=props.assets.get(source?.voice||'')
    const speaking=lines.value.filter(l=>l.role===role)
    return {role,who,look,voice,visible:p?.visible,
      speech:speaking.length?speaking.every(l=>l.offscreen)?'画外':'发声':'',
      clips:voice?.files.filter(f=>!source?.voiceFile||source.voiceFile===f.key)}
  })
})
const refs=computed(()=>[
  ...(defaults.value?.refs??[]).filter(r=>!local.value?.hidden.includes(r.asset+'/'+r.file)),
  ...local.value?.refs??[]
])
</script>
<template>
<div class="references" :key="sid">
  <div class="row"><h2>参考素材</h2><i/><slot/></div>
  <div class="row filter">
    <b>{{onlyShot?'本镜角色':'全场角色'}} · {{people.length}}</b><i/>
    <label class="row"><input type="checkbox" v-model="onlyShot">仅本镜角色</label>
  </div>
  <div v-if="!people.length" class="empty">暂无关联角色</div>
  <div class="person" v-for="p in people" :key="p.role">
    <div v-if="p.look?.files.length" class="pictures">
      <button v-for="f in p.look.files" :key="f.key" @click="emit('preview',file(p.look.id,f.key))">
        <img :src="file(p.look.id,f.key)" :alt="p.look.name+' · '+f.name" loading="lazy">
      </button>
    </div>
    <div class="info">
      <b>{{p.who?.name}}</b>　<small>{{[p.visible?'入画':'',p.speech].filter(Boolean).join(' · ')||'场景参考'}}</small>
      <small v-if="p.look&&p.look!==p.who"> · {{p.look.name}}</small>
      <p v-if="p.look?.note">{{p.look.note}}</p>
      <template v-for="f in p.clips" :key="f.key">
        <small class="clip" :title="f.name">音色参考 · {{p.voice?.name}} · {{f.name}}</small>
        <audio controls preload="metadata" :aria-label="p.who?.name+' 音色参考'" :src="file(p.voice!.id,f.key)"/>
      </template>
    </div>
  </div>
  <div class="row title"><h2>本镜台词 · {{lines.length}}</h2><i/>
    <button v-if="lines.length&&!readonly" @click="emit('insert',dialogue)">插入台词</button>
  </div>
  <small v-if="!lines.length">暂无直接关联的台词</small>
  <div class="speech" v-for="(l,i) in lines" :key="i">
    <div class="row"><b>{{assets.get(l.role)?.name||l.speaker||l.kind}}</b>
      <small>{{[l.offscreen?'画外':'',l.emotion,l.language].filter(Boolean).join(' · ')}}</small><i/>
      <button :disabled="readonly" @click="emit('insert',l.text)">插入原句</button>
    </div>
    <p>{{l.text}}</p>
    <p class="translation" v-for="(t,j) in l.translations" :key="j">{{t.language||'译文'}}　{{t.text}}</p>
  </div>
  <h2 class="title">画风与场景参考</h2>
  <small v-if="!refs.length&&!local?.panels.length">暂无其他参考</small>
  <div v-for="p in local?.panels" :key="p.crop" class="row related">
    <button @click="emit('preview',panel(p.crop))"><img :src="panel(p.crop)" :alt="p.source" loading="lazy"></button>
    <div class="info"><b>{{p.use}}</b> · {{p.source}}<p>{{p.note}}</p></div>
  </div>
  <div class="row related" v-for="r in refs" :key="r.asset+'/'+r.file">
    <button v-if="r.file" @click="emit('preview',file(r.asset,r.file))">
      <img :src="file(r.asset,r.file)" :alt="assets.get(r.asset)?.name" loading="lazy">
    </button>
    <div class="info"><b>{{r.use}}</b> · {{assets.get(r.asset)?.name}}<p>{{r.note}}</p></div>
  </div>
</div>
</template>
<style scoped>
.references{font-size:13px}
.row button,.row :deep(button){font-size:12px;padding:4px 8px}
.filter{margin-top:12px;color:var(--teal)}
.filter label{gap:3px;cursor:pointer}
.empty{color:#647671;margin-top:10px}
.title{margin:16px 0 9px;padding-top:13px;border-top:1px solid var(--line)}
.person{display:flex;gap:12px;margin-top:12px}
.pictures{width:29%;max-height:144px;overflow:auto;scrollbar-width:thin}
.pictures button,.related button{width:100%;padding:0;overflow:hidden}
img{height:88px;object-fit:contain;background:#fafbf8}
.info{flex:1;min-width:0}
.clip{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.info p,.translation{color:#607570;font-size:13px}
audio{display:block;width:100%;height:32px;margin:5px 0}
.speech{padding:10px 12px;border-radius:7px;background:#f2f6f3;margin-top:9px;font-size:14px}
p{white-space:pre-wrap;overflow-wrap:anywhere;margin:4px 0}
.related{margin:8px 0}
.related button{width:27%}
.related img{height:65px}
</style>
