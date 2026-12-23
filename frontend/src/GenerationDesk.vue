<script setup lang="ts">
import {computed,ref,onBeforeUnmount,watch} from 'vue'
import {number,request,type Scene} from './layout'
import type {Track} from './PromptDesk.vue'
import {batchName,ruleName,versionName,reference,modelPick,suggested,heading as shotHeading,
  type Plans,type Plan,type Batch,type Names,type Profile} from './generation'
import GenerationRules from './GenerationRules.vue'
import ExportDesk from './ExportDesk.vue'
import Still from './Still.vue'

const props=defineProps<{scene:string,layout:Scene,index:number,busy:boolean}>()
const modal=ref<HTMLDialogElement>(),data=ref<Plans>(),tracks=ref<Record<string,Track>>({})
const exporting=ref<string>()
const rules=ref(false),pending=ref(false),error=ref(''),notice=ref(''),initial=ref('')
const id=ref(''),draft=ref<Plan>({name:'',shots:[],aliases:{},labels:{},profile:'updream',seconds:null,picks:{},media:{}})
const url=computed(()=>'scenes/'+props.scene+'/batches')
const shots=computed(()=>props.layout.shots)
const current=computed(()=>shots.value[props.index])
const cards=computed(()=>new Map(props.layout.cards.map(c=>[c.id,c])))
const saved=computed(()=>data.value?.batches.find(b=>b.id===id.value))
const profile=computed(()=>data.value!.profiles.find(p=>p.id===draft.value.profile)!)
const limits=computed(()=>profile.value.body)
const selected=computed(()=>draft.value.shots)
const dirty=computed(()=>!!initial.value&&initial.value!==JSON.stringify(draft.value))
watch(draft,()=>{notice.value=''}, {deep:true,flush:'sync'})
const group=computed(()=>shots.value.filter(s=>current.value.groupId?s.groupId===current.value.groupId:s.id===current.value.id))
const defaults=computed(()=>suggested(data.value!.people,shots.value.map(s=>s.id),data.value!.batches,data.value!.sceneRoles))
const stale=computed(()=>Object.keys(draft.value.media).filter(id=>!data.value!.sceneRoles[id]))
const cast=computed(()=>{
  const scene=data.value!.sceneRoles
  const keys=new Set([...Object.keys(scene),...selected.value.flatMap(s=>Object.keys(data.value!.people[s]??{}))])
  return Array.from(keys,key=>{
    const people=selected.value.map(s=>data.value!.people[s]?.[key]).filter(Boolean)
    const visible=people.some(p=>p.visible),speaks=people.some(p=>p.speaks)
    const media=draft.value.media[key]
    const look=media?.look??visible,voice=media?.voice??speaks
    const tags=[visible&&'入画',speaks&&'发声',
      people.some(p=>p.off)&&'画外',key.startsWith('speaker:')&&'手填']
    return {key,name:scene[key]||people[0].name,tags:tags.filter(Boolean).join(' · ')||'场景参考',
      scene:!!scene[key],look,voice,used:!!people.length||look||voice}
  })
})
function setMedia(id:string,field:'look'|'voice',enabled:boolean){
  const choice=draft.value.media[id]??={}
  choice[field]=enabled
}
const alias=(key:string)=>draft.value.aliases[key]??defaults.value[key]
const aliases=computed(()=>Object.fromEntries(cast.value.filter(p=>p.used).map(p=>[p.key,alias(p.key).trim()])))
const rows=computed(()=>{
  const images=new Map<string,number>()
  return selected.value.map(sid=>{
    const i=shots.value.findIndex(s=>s.id===sid)
    const card=cards.value.get(sid)
    const frame=card?.page?card.crop||card.source:''
    if(frame&&!images.has(frame))images.set(frame,images.size+1)
    const n=images.get(frame)??0
    const filename=card?.crop?card.crop+'.png':card?.source||''
    const label=draft.value.labels[frame]?.trim()||filename
    const heading=shotHeading(frame?reference(limits.value.pattern,label,n):'',card?.region||'')
    const t=tracks.value[sid]
    const versions=t?.versions.filter(v=>!v.archived)??[]
    const follow=t&&versions.find(v=>v.id===modelPick(t,limits.value.model))
    const pin=draft.value.picks[profile.value.id]?.[sid]
    const chosen=pin?versions.find(v=>v.id===pin):follow
    return {sid,i,frame,n,filename,heading,pin,versions,follow,chosen,label}
  })
})
const text=computed(()=>rows.value.map(r=>r.heading+'\n'+(r.chosen?.text??'')).join('\n\n'))
const chars=computed(()=>Array.from(text.value).length)
const images=computed(()=>new Set(rows.value.map(r=>r.frame).filter(Boolean)).size)
const missing=computed(()=>rows.value.filter(r=>!r.chosen).length)
const duplicate=computed(()=>{
  const names=new Map<string,string>()
  for(const r of rows.value){
    if(!r.frame)continue
    const key=reference(limits.value.pattern,r.label,r.n)
    if(names.has(key)&&names.get(key)!==r.frame)return key
    names.set(key,r.frame)
  }
  return ''
})
const problem=computed(()=>{
  if(stale.value.length)return '有角色已移出场景，请清除失效选择'
  if(!selected.value.length)return '请先选择镜头'
  if(draft.value.seconds===0||Number(draft.value.seconds)<0)return '计划秒数请留空或填正数'
  if(rows.value.some(r=>r.i<0))return '有镜头已回收，请恢复或移出本批'
  const a=Object.values(aliases.value)
  if(a.some(v=>!v)||new Set(a).size!==a.length)return '请为本批每位人物填写不同的代称'
  for(const p of data.value!.profiles){
    for(const r of rows.value){
      const uid=draft.value.picks[p.id]?.[r.sid]
      if(uid&&!r.versions.some(v=>v.id===uid))return ruleName(p)+' · 镜头 '+number(r.i)+' 指定稿不可用，请切换规则后重选'
    }
  }
  return ''
})
const over=(n:number,limit:number|null)=>limit!==null&&n>limit
function guard(){return !dirty.value||confirm('放弃尚未保存的批次修改？')}
function prevent(e:BeforeUnloadEvent){if(dirty.value||pending.value)e.preventDefault()}
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
function close(){
  if(pending.value||!guard())return
  modal.value?.close()
  data.value=undefined;initial.value=''
  window.removeEventListener('beforeunload',prevent)
}
async function run(work:()=>Promise<void>){
  if(pending.value)return
  pending.value=true;error.value=notice.value=''
  try{await work()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{pending.value=false}
}
function read(b?:Batch){
  id.value=b?.id??''
  draft.value=b?JSON.parse(JSON.stringify(b.body)):{
    name:'',profile:data.value!.profiles[0].id,seconds:null,shots:group.value.map(s=>s.id),aliases:{},labels:{},picks:{},media:{}
  }
  draft.value.media??={}
  initial.value=JSON.stringify(draft.value)
  error.value=notice.value=''
}
defineExpose({open})
function open(fromGroup=false){
  modal.value?.showModal()
  window.addEventListener('beforeunload',prevent)
  run(async()=>{
    const [plans,prompts]=await Promise.all([request(url.value),request('scenes/'+props.scene+'/prompts')])
    if([plans,prompts].some(d=>d.layout!==props.layout.layoutRevision))throw new Error('编排已变化，请关闭并刷新工作台')
    tracks.value=prompts.tracks
    data.value=plans
    read(fromGroup?undefined:plans.batches[0])
  })
}
function fork(){
  id.value=''
  initial.value='new'
  draft.value.name=''
  notice.value='已复制到新草稿，保存后建立另一批'
  error.value=''
}
function toggle(sid:string){
  if(selected.value.includes(sid))draft.value.shots=selected.value.filter(s=>s!==sid)
  else{
    const order=shots.value.map(s=>s.id)
    const next=selected.value.findIndex(s=>order.indexOf(s)>order.indexOf(sid))
    selected.value.splice(next<0?selected.value.length:next,0,sid)
  }
}
function move(i:number,step:number){
  selected.value.splice(i+step,0,...selected.value.splice(i,1))
}
function setPick(sid:string,uid:string){
  const map=draft.value.picks[profile.value.id]??={}
  if(uid)map[sid]=uid
  else delete map[sid]
}
function fillMissing(){
  for(const r of rows.value){
    if(!r.chosen&&!r.pin&&r.versions.length)setPick(r.sid,r.versions[0].id)
  }
}
function save(assemble=false){
  if(problem.value)return
  if(assemble&&id.value&&!dirty.value){exporting.value=id.value;return}
  run(async()=>{
    const filter=(map:Names)=>Object.fromEntries(Object.entries(map).filter(([k,v])=>selected.value.includes(k)&&v.trim()))
    const picks:Record<string,Names>={}
    for(const p of data.value!.profiles){
      const values=filter(draft.value.picks[p.id]??{})
      if(Object.keys(values).length)picks[p.id]=values
    }
    const labels=Object.fromEntries(rows.value.filter(r=>r.frame&&draft.value.labels[r.frame]?.trim()).map(r=>[r.frame,r.label]))
    const body={...draft.value,seconds:draft.value.seconds||null,aliases:aliases.value,picks,labels}
    const b:Batch=await request(url.value,'POST',{id:id.value,revision:saved.value?.revision??0,layout:props.layout.layoutRevision,body})
    data.value!.batches=[b,...data.value!.batches.filter(t=>t.id!==b.id)]
    read(b)
    notice.value='已保存 '+batchName(b)
    if(assemble)exporting.value=b.id
  })
}
function remove(){
  if(!saved.value||!confirm('删除这个批次和它的选稿设置？镜头、动作组和稿件都保留。'))return
  run(async()=>{
    await request(url.value+'/'+id.value+'?revision='+saved.value!.revision,'DELETE')
    const plans=data.value!
    plans.batches=plans.batches.filter(b=>b.id!==id.value)
    read(plans.batches[0])
  })
}
function updateRule(rule?:Profile){
  const list=data.value!.profiles
  if(rule){
    const i=list.findIndex(p=>p.id===rule.id)
    if(i<0)list.push(rule)
    else list.splice(i,1,rule)
    draft.value.profile=rule.id
  }else{
    delete draft.value.picks[draft.value.profile]
    data.value!.profiles=list.filter(p=>p.id!==draft.value.profile)
    draft.value.profile=list[0].id
  }
  notice.value='项目平台规则已更新'
  rules.value=false
}
async function copy(){
  try{await navigator.clipboard.writeText(text.value);notice.value='已复制主图标题与正文'}
  catch{error.value='复制失败，请检查剪贴板权限'}
}
</script>
<template>
<button class="solid" :disabled="busy||index<0" @click="open()">生成批次</button>
<Teleport to="body">
<dialog ref="modal" aria-label="生成批次" class="generation" @keydown.stop @cancel.prevent="close">
  <div class="row bar">
    <h2>生成批次</h2>
    <template v-if="data">
      <select aria-label="切换批次" :disabled="pending" :value="id"
        @change="e=>{const el=e.target as HTMLSelectElement;const key=el.value;el.value=id;if(guard())read(data!.batches.find(b=>b.id===key))}">
        <option v-if="!id" value="">未保存的新批次</option>
        <option v-for="b in data.batches" :key="b.id" :value="b.id">{{batchName(b)}} · {{b.body.shots.length}} 镜 · {{data.profiles.find(p=>p.id===b.body.profile)?.body.model}}</option>
      </select>
      <button :disabled="pending" @click="guard()&&read()">＋ 新建批次</button>
      <button v-if="id" :disabled="pending" @click="fork">复制为新批次</button>
      <button :disabled="pending" @click="exporting=''">导出历史</button>
    </template>
    <i/><button :disabled="pending" @click="close">关闭批次</button>
  </div>
  <div v-if="error" role="alert">{{error}}</div>
  <fieldset v-if="data" :disabled="pending">
    <section class="choose">
      <div class="row"><h2>本场镜头</h2><i/><b>{{selected.length}} / {{shots.length}}</b></div>
      <div class="row scopes">
        <button @click="draft.shots=[current.id]">本镜</button>
        <button v-if="current.groupId" @click="draft.shots=group.map(s=>s.id)">本组</button>
        <button @click="draft.shots=shots.map(s=>s.id)">全场</button>
        <button @click="draft.shots=[]">清空</button>
      </div>
      <label v-for="(s,i) in shots" :key="s.id" class="option" :class="{current:selected.includes(s.id)}">
        <input type="checkbox" :aria-label="'选择镜头 '+number(i)" :checked="selected.includes(s.id)" @change="toggle(s.id)">
        <Still v-if="cards.get(s.id)?.page" :asset="s.id" alt="分镜" loading="lazy"/>
        <span v-else>原创补镜</span>
        <div><b>镜头 {{number(i)}}</b><small>{{tracks[s.id].versions.length}} 版{{current.id===s.id?' · 当前':''}}</small></div>
      </label>
    </section>
    <section class="order">
      <div class="row"><h2>本批顺序与选稿</h2><i/>
        <input v-model="draft.name" aria-label="批次名称" maxlength="100" placeholder="批次名称（自动编号）">
      </div>
      <small>仅调整本批。未指定时沿用模型采用稿，其次为默认稿。</small>
      <div v-if="!rows.length" class="empty">在左侧选择要一起生成的镜头</div>
      <div v-for="(r,i) in rows" :key="r.sid" class="entry">
        <div class="row">
          <b>{{r.i<0?'已回收':'镜头 '+number(r.i)}}</b>
          <select v-if="r.i>=0" :value="r.pin||''" :aria-label="'镜头 '+number(r.i)+' 批次选稿'"
            @change="setPick(r.sid,($event.target as HTMLSelectElement).value)">
            <option value="">跟随 · {{r.follow?versionName(r.follow):'尚未选稿'}}</option>
            <option v-if="r.pin&&!r.chosen" :value="r.pin" disabled>指定稿不可用</option>
            <option v-for="v in r.versions" :key="v.id" :value="v.id">指定 {{versionName(v)}}</option>
          </select>
          <i/>
          <button :disabled="!i" :aria-label="'上移第 '+(i+1)+' 项'" @click="move(i,-1)">↑</button>
          <button :disabled="i===rows.length-1" :aria-label="'下移第 '+(i+1)+' 项'" @click="move(i,1)">↓</button>
          <button @click="toggle(r.sid)">移出</button>
        </div>
        <template v-if="r.i>=0">
          <label v-if="r.frame" class="row label">主图 {{r.n}}
            <input :aria-label="'镜头 '+number(r.i)+' 网站标签'" v-model="draft.labels[r.frame]" :placeholder="r.filename" maxlength="500">
          </label>
          <small v-else>原创补镜 · 无主图</small>
          <p class="heading">{{r.heading}}</p>
          <p v-if="r.chosen">{{r.chosen.text}}</p>
          <p v-else class="warn">{{r.versions.length?'请选择本批使用的稿件':'暂无可用版本，可先保存批次，稍后到 Prompt 管理补稿。'}}</p>
        </template>
      </div>
    </section>
    <section class="settings">
      <div class="row"><h2>平台与模型</h2><i/><button @click="rules=true">平台规则</button></div>
      <select v-model="draft.profile" aria-label="选择平台规则">
        <option v-for="p in data.profiles" :key="p.id" :value="p.id">{{ruleName(p)}}</option>
      </select>
      <div class="summary">
        <small>引用方式　{{limits.pattern}}</small>
        <label class="row">计划秒数<input type="number" min="0.01" step="any" v-model="draft.seconds" placeholder="未知"></label>
        <div class="counts">
          <span :class="{warn:over(images,limits.images)}">主图 {{images}} / {{limits.images??'不限'}}</span>
          <span>音频上限 {{limits.audio??'不限'}}</span>
          <span :class="{warn:over(draft.seconds||0,limits.seconds)}">时长 {{draft.seconds||'未知'}} / {{limits.seconds??'不限'}}</span>
          <span :class="{warn:over(chars,limits.chars)}">字数 {{chars}} / {{limits.chars??'不限'}}</span>
        </div>
        <p v-if="over(images,limits.images)||over(chars,limits.chars)||over(draft.seconds||0,limits.seconds)" class="warn">已超出规则上限，请调整本批。</p>
        <p v-if="duplicate" class="warn">不同主图使用相同引用 {{duplicate}}</p>
        <small>只统计主图、镜头标题与正文，暂未加入其他附件和通用段。</small>
      </div>
      <div class="row"><h2>本批角色与素材</h2><i/>
        <button v-if="Object.keys(draft.media).length" @click="draft.media={}">恢复推荐</button>
      </div>
      <small>按入画和发声预选。可直接勾选场景参考，代称只用于本批引用。</small>
      <button v-if="stale.length" @click="stale.forEach(k=>delete draft.media[k])">清除失效选择</button>
      <div v-for="p in cast" :key="p.key" class="person">
        <div><b>{{p.name}}</b><small>{{p.tags}}</small></div>
        <input v-if="p.used" :value="alias(p.key)" :aria-label="p.name+' 代称'" maxlength="100" @input="draft.aliases[p.key]=($event.target as HTMLInputElement).value">
        <div v-if="p.scene" class="row media">
          <label class="row"><input type="checkbox" :aria-label="p.name+' 人设图'" :checked="p.look" @change="setMedia(p.key,'look',!p.look)">人设图</label>
          <label class="row"><input type="checkbox" :aria-label="p.name+' 音色'" :checked="p.voice" @change="setMedia(p.key,'voice',!p.voice)">音色</label>
        </div>
      </div>
      <div v-if="!cast.length" class="empty">还没有角色。可先在「场景素材」里设置本场人设和音色。</div>
    </section>
  </fieldset>
  <div v-if="data" class="row bar bottom">
    <button v-if="id" class="danger" :disabled="pending" @click="remove">删除批次</button>
    <small role="status" :class="{warn:problem}">{{problem|| (pending?'正在保存…':notice)}}{{dirty?'　批次未保存':''}}</small>
    <i/><small v-if="missing" class="warn">{{missing}} 镜缺稿</small>
    <button v-if="rows.some(r=>!r.chosen&&!r.pin&&r.versions.length)" :disabled="pending" @click="fillMissing">缺稿用最新版</button>
    <button :disabled="pending||!!problem||!!missing" @click="copy">复制镜头试排</button>
    <button :disabled="pending||!!problem" @click="save()">保存批次</button>
    <button class="solid" :disabled="pending||!!problem||!!missing" @click="save(true)">{{id&&!dirty?'组装与导出':'保存并组装'}}</button>
  </div>
  <GenerationRules v-if="rules&&data" :profile="profile" @close="rules=false" @removed="updateRule()" @saved="updateRule"/>
  <ExportDesk v-if="exporting!==undefined" :scene="scene" :batch="exporting" @close="exporting=undefined"/>
</dialog>
</Teleport>
</template>
<style scoped>
.generation{width:min(1420px,97vw);padding:0}
.bar{padding:13px 18px;border-bottom:1px solid var(--line)}
.bar select{max-width:35%}
.bottom{border-top:1px solid var(--line);border-bottom:none}
fieldset{border:0;margin:0;padding:0;min-width:0;height:min(76vh,900px);display:grid;grid-template-columns:22% minmax(0,1fr) 27%}
section{padding:16px;min-width:0;background:#f3f6f3;overflow:auto;scrollbar-width:thin}
section button{padding:5px 9px;font-size:13px}
.scopes{gap:5px;margin:12px 0}
.option{grid-template-columns:auto 38% minmax(0,1fr);align-items:center;padding:7px;border:1px solid var(--line);background:white;border-radius:7px;margin:7px 0;cursor:pointer}
.option.current{background:#e5f3ed;border-color:#67a398}
.option input{accent-color:var(--teal)}
.option :deep(img),.option :deep(.missing),.option span{height:62px;background:#eff1ed;overflow:hidden}
.option span{display:grid;place-items:center;color:#647975;font-size:12px}
small{display:block}
.order{background:white;padding:20px;border-inline:1px solid var(--line)}
.order>small{margin:6px 0 18px}
.entry,.summary{padding:14px;border:1px solid var(--line);border-radius:9px;margin:12px 0}
.entry .row{gap:6px}
.entry select{max-width:49%;padding:5px}
.entry p{white-space:pre-wrap;line-height:1.85;font-size:15px}
.heading{color:var(--teal);margin:9px 0 3px;font-weight:bold}
.label{font-size:13px;color:#587069;margin-top:10px}
.label input{flex:1;padding:5px 8px}
.settings>select{width:100%;margin-top:12px}
.summary{background:white;display:grid;gap:12px;margin-bottom:20px}
.summary input{width:100px}
.counts{display:grid;grid-template-columns:1fr 1fr;gap:9px;font-size:13px}
.settings>small{margin:8px 0}
.person{display:grid;gap:6px;grid-template-columns:1fr 1fr;align-items:center;padding:10px 0;border-top:1px solid var(--line)}
.media{grid-column:1/-1;color:var(--teal)}
.media label{cursor:pointer;gap:3px}
.empty{padding:20px 8px;color:#617572}
.warn{color:#a44019}
@media(max-width:1050px){
  fieldset{grid-template-columns:27% minmax(0,1fr);grid-template-rows:46% 54%}
  .order{grid-area:1/2/3/3}
  section{padding:10px}
  .counts{grid-template-columns:1fr}
}
@media(max-width:720px){
  fieldset{display:block;overflow:auto}
  .choose{max-height:35vh}
  .bar{padding:8px}
  .bar select{max-width:70%}
}
</style>
