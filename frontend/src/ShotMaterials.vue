<script setup lang="ts">
import {computed,onBeforeUnmount,ref} from 'vue'
import {apiRoot} from './projects'
import {number,request,type Scene} from './layout'
import AssetLibrary,{type Item} from './AssetLibrary.vue'
import DialogueDesk,{type Line} from './DialogueDesk.vue'
import Still from './Still.vue'

const props=defineProps<{scene:string,layout:Scene,index:number,busy:boolean,fixed?:boolean}>()
const emit=defineEmits<{select:[id:string],reader:[],closed:[]}>()
type Person={role:string,visible:boolean,look:string,voice:string,voiceFile:string}
type Usage={use:string,note:string}
type Reference=Usage & {asset:string,file:string}
type Panel=Usage & {crop:string,source:string}
type Settings={people:Person[],refs:Reference[],hidden:string[],panels:Panel[],note:string}
export type MaterialState={layout:number,scopes:Record<string,{revision:number,settings:Settings}>,lines:Record<string,Line[]>}
const blank=():Settings=>({people:[],refs:[],hidden:[],panels:[],note:''})
const dialog=ref<HTMLDialogElement>(),zoom=ref<HTMLDialogElement>(),editor=ref<HTMLElement>()
const opened=ref(false),shared=ref(false),pending=ref(false),dialogue=ref(false)
const state=ref<MaterialState>({layout:0,scopes:{},lines:{}}),catalog=ref<Item[]>([])
const draft=ref(blank()),saved=ref(''),error=ref(''),notice=ref(''),large=ref('')
const role=ref(''),asset=ref(''),file=ref(''),filter=ref('')
const kinds=['关键帧','背景','画风','道具','动作参考','其他']
const specialties=['look','voice'] as const
const labels={look:'造型',voice:'音色'}
const base=computed(()=>'scenes/'+props.scene+'/materials')
const sid=computed(()=>props.layout.shots[props.index].id)
const active=computed(()=>props.layout.cards.find(c=>c.id===sid.value)!)
const scope=computed(()=>shared.value?'':sid.value)
const defaults=computed(()=>state.value.scopes['']?.settings??blank())
const lines=computed(()=>state.value.lines[sid.value]??[])
const items=computed(()=>new Map(catalog.value.map(i=>[i.id,i])))
const roles=computed(()=>catalog.value.filter(i=>i.kind==='角色'))
const available=computed(()=>roles.value.filter(r=>!draft.value.people.some(p=>p.role===r.id)))
const chosen=computed(()=>items.value.get(asset.value))
const candidates=computed(()=>catalog.value.filter(i=>i.kind!=='音色'&&
  [i.kind,i.name,i.note,...i.files.map(f=>f.name)].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase())))
const dirty=computed(()=>opened.value&&saved.value!==JSON.stringify(draft.value))
const name=(id:string)=>items.value.get(id)?.name||'未指定'
const who=(l:Line)=>l.role?name(l.role):l.speaker||l.kind
const key=(r:Reference)=>r.asset+'/'+r.file
const media=(id:string,file:string)=>apiRoot+'assets/'+id+'/'+file
const panelSrc=(p:Panel)=>apiRoot+base.value+'/'+sid.value+'/'+p.crop
const inherited=(p:Person,k:'look'|'voice')=>shared.value?'':defaults.value.people.find(x=>x.role===p.role)?.[k]||''
const setting=(p:Person,k:'look'|'voice')=>items.value.get(p[k]||inherited(p,k))
function audioKey(p:Person){
  return p.voice||shared.value?p.voiceFile:defaults.value.people.find(x=>x.role===p.role)?.voiceFile
}
function pickAudio(p:Person,id:string,key:string){
  p.voice=id;p.voiceFile=key
}
const allPeople=computed(()=>{
  const people=new Set<string>()
  for(const s of props.layout.shots){
    const details=s.id===sid.value&&!shared.value?draft.value:state.value.scopes[s.id]?.settings
    for(const p of details?.people??[])people.add(name(p.role))
    for(const l of state.value.lines[s.id]??[])if(l.role||l.speaker)people.add(who(l))
  }
  return [...people]
})
function addPerson(id:string,visible:boolean){
  if(!id)return
  draft.value.people.push({role:id,visible:!shared.value&&visible,look:'',voice:'',voiceFile:''})
  role.value=''
}
function addRef(){
  const item=chosen.value
  if(!item)return
  draft.value.refs.push({asset:item.id,file:file.value,use:kinds.includes(item.kind)?item.kind:'其他',note:''})
  asset.value=file.value=filter.value=''
}
function preview(src:string){large.value=src;zoom.value?.showModal()}
function safe(){return !dirty.value||confirm('放弃未保存的素材修改？')}
function prevent(e:BeforeUnloadEvent){if(dirty.value||pending.value)e.preventDefault()}
function reset(id:string){
  const original=state.value.scopes[id]?.settings??blank()
  saved.value=JSON.stringify(original)
  draft.value=JSON.parse(saved.value)
  if(id){
    const valid=new Set(defaults.value.refs.map(key))
    draft.value.hidden=draft.value.hidden.filter(k=>valid.has(k))
    saved.value=JSON.stringify(draft.value)
  }
  role.value=asset.value=file.value=filter.value=notice.value=error.value=''
  editor.value?.scrollTo(0,0)
}
function change(id:string){
  if(!safe())return
  shared.value=!id
  if(id)emit('select',id)
  reset(id)
}
function close(read=false){
  if(pending.value||!safe())return
  dialog.value?.close()
  opened.value=false
  window.removeEventListener('beforeunload',prevent)
  if(read)emit('reader')
  emit('closed')
}
onBeforeUnmount(()=>window.removeEventListener('beforeunload',prevent))
async function work(fn:()=>Promise<void>){
  if(pending.value)return
  pending.value=true;error.value=notice.value=''
  try{await fn()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{pending.value=false}
}
async function load(){
  const [data,assets]=await Promise.all([request(base.value),request('assets')])
  if(data.layout!==props.layout.layoutRevision)throw new Error('编排已更新，请关闭并刷新工作台')
  state.value=data;catalog.value=assets
}
defineExpose({open})
function open(sceneMode=false){
  shared.value=sceneMode;opened.value=false
  dialog.value?.showModal()
  window.addEventListener('beforeunload',prevent)
  work(async()=>{await load();reset(scope.value);opened.value=true})
}
function save(){
  work(async()=>{
    const id=scope.value
    const result=await request(base.value+'/'+(id||'default'),'PUT',{
      layout:state.value.layout,expected:state.value.scopes[id]?.revision??0,
      defaults:state.value.scopes['']?.revision??0,settings:draft.value
    })
    state.value.scopes[id]={revision:result.revision,settings:draft.value}
    reset(id)
    notice.value=id?'本镜素材已保存':'场景默认已保存'
  })
}
function refresh(){
  dialogue.value=false
  work(async()=>{
    const version=state.value.scopes[scope.value]?.revision
    const previous=state.value
    await load()
    if(dirty.value){
      if(version!==state.value.scopes[scope.value]?.revision||previous.scopes['']?.revision!==state.value.scopes['']?.revision){
        state.value=previous
        throw new Error('素材设置已在其他窗口修改，请保留草稿并重新打开')
      }
    }else reset(scope.value)
  })
}
</script>
<template>
<button v-if="fixed" class="solid" :disabled="busy" @click="open(true)">场景素材</button>
<button :disabled="busy" @click="open()">{{fixed?'编辑素材与台词':'本镜素材'}}</button>
<dialog ref="dialog" class="materials" aria-label="镜头与素材" @cancel.prevent="close()" @keydown.stop>
  <div class="row head">
    <h2>{{shared?'场景素材':'镜头与素材'}}</h2><small>{{shared?'全场 · '+layout.shots.length+' 镜':'第 '+number(index)+' 镜 / '+layout.shots.length}}</small>
    <template v-if="!fixed&&!shared">
      <button :disabled="pending||!opened||index===0" @click="change(layout.shots[index-1].id)">上一镜</button>
      <button :disabled="pending||!opened||index===layout.shots.length-1" @click="change(layout.shots[index+1].id)">下一镜</button>
    </template>
    <i/>
    <AssetLibrary :disabled="pending||!opened" :shot="active.page?sid:undefined" @closed="refresh"/>
    <button :disabled="pending||!opened" @click="dialogue=true">编辑本镜台词</button>
    <button :disabled="pending" @click="close()">关闭素材</button>
  </div>
  <p v-if="!opened&&error" role="alert">{{error}}</p>
  <fieldset v-if="opened" class="columns" :disabled="pending">
    <div class="overview">
      <button class="main-frame" v-if="active.page" @click="preview(apiRoot+'media/'+sid)">
        <Still :asset="sid" alt="主关键帧"/>
      </button>
      <div v-else class="missing"><h2>原创补镜</h2>尚无主关键帧</div>
      <small>{{active.source}}</small>
      <button v-if="!fixed&&!shared" @click="close(true)">去漫画分格补充来源</button>
      <h2>本镜台词 · {{lines.length}}</h2>
      <small v-if="!lines.length">从「编辑本镜台词」录入或关联。</small>
      <div class="speech" v-for="(l,i) in lines" :key="i">
        <b>{{who(l)}}{{l.offscreen?' · 画外':''}}</b> <small>{{l.emotion}}</small>
        <p>{{l.text}}</p>
        <button v-if="!shared&&l.role&&available.some(r=>r.id===l.role)" @click="addPerson(l.role,false)">为发声者设置音色</button>
      </div>
      <h2>本场涉及人物</h2>
      <p>{{allPeople.join('、')||'暂无'}}</p>
    </div>
    <div class="edit">
      <div class="row switch">
        <button :class="{solid:shared}" @click="!shared&&change('')">场景默认</button>
        <button :class="{solid:!shared}" @click="shared&&change(sid)">本镜设置</button>
        <i/><small v-if="dirty">未保存</small>
      </div>
      <section ref="editor">
        <div class="row">
          <h2>{{shared?'角色默认设置':'本镜人物'}}</h2><i/>
          <select v-model="role" aria-label="选择角色">
            <option value="">{{roles.length?'选择角色':'请先在角色与素材中建角色'}}</option>
            <option v-for="r in available" :key="r.id" :value="r.id">{{r.name}}</option>
          </select>
          <button :disabled="!role" @click="addPerson(role,true)">＋ 添加角色</button>
        </div>
        <small>{{shared?'一次设置全场人设、造型和音色。生成批次时勾选需要的参考，无需逐镜指定出场。':'画外发声者可以不勾选「出现在画面」。发声者以台词为准。'}}</small>
        <div class="person" v-for="(p,i) in draft.people" :key="p.role">
          <div class="row">
            <b>{{name(p.role)}}</b>
            <label v-if="!shared" class="row"><input type="checkbox" v-model="p.visible">出现在画面</label>
            <i/><button class="danger" @click="draft.people.splice(i,1)">移除角色</button>
          </div>
          <div class="row">
            <label class="grow" v-for="k in specialties" :key="k">{{labels[k]}}
              <select v-model="p[k]" @change="k==='voice'&&(p.voiceFile='')">
                <option value="">{{shared?'未指定':inherited(p,k)?'沿用 · '+name(inherited(p,k)):'沿用场景默认'}}</option>
                <option v-if="!shared" value="-">本镜不用</option>
                <option v-for="a in catalog.filter(x=>x.kind===labels[k])" :key="a.id" :value="a.id">
                  {{a.name}}{{a.owner?' · '+name(a.owner):''}}
                </option>
              </select>
            </label>
          </div>
          <div class="row" v-for="item in [items.get(p.role),setting(p,'look'),setting(p,'voice')]" :key="item?.id">
            <template v-if="item">
              <small v-if="item.note">{{item.note}}</small>
              <template v-for="f in item.files" :key="f.key">
                <div v-if="item.kind==='音色'" class="voice">
                  <label class="row"><input type="checkbox" :checked="audioKey(p)===f.key"
                    @change="pickAudio(p,item.id,audioKey(p)===f.key?'':f.key)">指定音色参考 · {{f.name}}</label>
                  <audio controls preload="none" :src="media(item.id,f.key)"></audio>
                </div>
                <button v-else class="thumbpic" :title="f.name" @click="preview(media(item.id,f.key))">
                  <img :src="media(item.id,f.key)" :alt="f.name" loading="lazy">
                </button>
              </template>
            </template>
          </div>
        </div>
        <div class="row subhead"><h2>{{shared?'全场参考':'参考素材'}}</h2></div>
        <div v-if="!shared" v-for="r in defaults.refs" :key="key(r)" class="inherited row">
          <button v-if="r.file" class="thumbpic" @click="preview(media(r.asset,r.file))"><img :src="media(r.asset,r.file)" :alt="name(r.asset)"></button>
          <span class="grow"><small>场景默认 · {{r.use}}</small><br>{{name(r.asset)}}　{{r.note}}</span>
          <label class="row"><input type="checkbox" :value="key(r)" v-model="draft.hidden">本镜停用</label>
        </div>
        <div class="row pick">
          <input v-model="filter" class="grow" placeholder="搜索素材、文件名" aria-label="搜索参考" @input="asset=file=''">
          <select v-model="asset" class="grow" aria-label="选择参考资料" @change="file=chosen?.files.length===1?chosen.files[0].key:''">
            <option value="">选择参考资料</option>
            <option v-for="a in candidates" :key="a.id" :value="a.id">{{a.kind}} · {{a.name}}</option>
          </select>
          <select v-if="chosen?.files.length" class="grow" aria-label="指定附件" v-model="file">
            <option value="">选择附件</option>
            <option v-for="(f,i) in chosen.files" :key="f.key" :value="f.key">{{i+1}} · {{f.name}}</option>
          </select>
          <button :disabled="!asset||!!chosen?.files.length&&!file||draft.refs.some(r=>key(r)===asset+'/'+file)" @click="addRef">＋ 添加参考</button>
        </div>
        <div class="ref row" v-for="(r,i) in draft.refs" :key="key(r)">
          <button v-if="r.file" class="thumbpic" @click="preview(media(r.asset,r.file))"><img :src="media(r.asset,r.file)" :alt="name(r.asset)"></button>
          <div class="grow">
            <b>{{name(r.asset)}}</b> <small>{{items.get(r.asset)?.files.find(f=>f.key===r.file)?.name}}</small>
            <div class="row">
              <select aria-label="参考用途" v-model="r.use"><option v-for="k in kinds" :key="k">{{k}}</option></select>
              <input class="grow" v-model="r.note" maxlength="500" aria-label="参考说明" placeholder="例如仅参考光线">
            </div>
          </div>
          <button class="danger" @click="draft.refs.splice(i,1)">解除参考</button>
        </div>
        <template v-if="!shared&&draft.panels.length">
          <h2 class="subhead">补充来源 · {{draft.panels.length}}</h2>
          <div class="row ref" v-for="(p,i) in draft.panels" :key="p.crop">
            <button class="thumbpic" @click="preview(panelSrc(p))"><img :src="panelSrc(p)" :alt="p.source"></button>
            <div class="grow">
              <small>{{p.source}}</small>
              <div class="row">
                <select aria-label="来源用途" v-model="p.use"><option v-for="k in kinds" :key="k">{{k}}</option></select>
                <input class="grow" aria-label="来源说明" v-model="p.note" maxlength="500" placeholder="例如上方分格">
              </div>
            </div>
            <button class="danger" @click="draft.panels.splice(i,1)">解除来源</button>
          </div>
        </template>
        <label class="subhead">{{shared?'场景备注':'本镜演出备注'}}
          <textarea rows="3" v-model="draft.note" maxlength="3000" placeholder="可记录动作衔接、构图或参考限制"></textarea>
        </label>
        <small v-if="!shared&&defaults.note">场景备注　{{defaults.note}}</small>
      </section>
      <footer>
        <div role="alert" v-if="error">{{error}}</div>
        <div class="row"><small role="status">{{pending?'处理中…':dirty?'':notice}}</small><i/>
          <button v-if="dirty" @click="safe()&&reset(scope)">放弃修改</button>
          <button class="solid" :disabled="!dirty" @click="save">{{shared?'保存场景默认':'保存本镜素材'}}</button>
        </div>
      </footer>
    </div>
  </fieldset>
  <DialogueDesk v-if="dialogue" :shot="sid" @close="refresh"/>
  <dialog class="zoom" ref="zoom" @cancel.stop @click="zoom?.close()"><img :src="large||undefined" alt="查看素材"><button>关闭大图</button></dialog>
</dialog>
</template>
<style scoped>
.materials{width:min(1160px,96vw);padding:0}
.head,footer,.switch{padding:14px 20px}
.head,.switch{border-bottom:1px solid var(--line)}
.columns{display:grid;grid-template-columns:33% 1fr;height:76vh;padding:0;margin:0;border:0}
.columns,.overview,.edit,section{min-height:0;min-width:0}
.overview,section{padding:18px;overflow:auto;scrollbar-width:thin}
.overview{background:#f1f4f1;display:flex;flex-direction:column;gap:10px;border-right:1px solid var(--line)}
.main-frame{padding:0;overflow:hidden;flex:none}
.main-frame :deep(img),.overview .missing{height:24vh;object-fit:contain;background:#e0e6e1}
.overview h2{margin-top:10px}
.speech{background:white;border-radius:8px;padding:10px;white-space:pre-wrap}
.speech button{margin-top:6px}
.edit{display:grid;grid-template-rows:auto 1fr auto}
section button,.speech button{font-size:13px;padding:5px 10px}
section select{max-width:100%;text-overflow:ellipsis}
section>div:first-child select{max-width:48%}
.person,.ref,.inherited{padding:12px;margin-top:9px;background:#f4f7f5;border-radius:8px}
.person>div+div:not(:empty),.ref .grow>.row,.pick{margin-top:8px}
.grow{flex:1;min-width:0}
.voice{width:100%}
audio{display:block;width:100%;height:38px}
button.thumbpic{padding:2px}
.thumbpic img{width:74px;height:74px;object-fit:contain}
.subhead{margin-top:18px;border-top:1px solid var(--line);padding-top:16px}
footer{border-top:1px solid var(--line)}
.zoom{width:fit-content;background:#172e2d;padding:8px}
.zoom img{max-height:80vh;max-width:88vw;object-fit:contain;width:auto}
.zoom button{position:absolute;top:15px;right:15px}
@media(max-width:800px){
  .columns{grid-template-columns:1fr;grid-template-rows:30% 1fr}
  .overview,section,.head,footer,.switch{padding:10px}
  .main-frame :deep(img){height:14vh}
  .pick .grow{flex-basis:40%}
}
</style>
