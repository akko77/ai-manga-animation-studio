<script setup lang="ts">
import {computed, onMounted, ref} from 'vue'
import {projects,goProject,type Listing,type Project,type Report} from './projects'

const list=ref<Listing>({items:[],legacy:false,parent:''})
const filter=ref(''),busy=ref(false),error=ref(''),progress=ref('')
const matches=computed(()=>list.value.items.filter(p=>(p.name+' '+(p.description||'')).toLowerCase().includes(filter.value.trim().toLowerCase())))
const headings={create:'新建项目',open:'打开项目',locate:'重新定位',edit:'项目设置',legacy:'从旧工作库创建项目',review:'核对项目副本',forget:'移出最近列表'}
type Mode=keyof typeof headings
const mode=ref<Mode>('create'),selected=ref<Project>(),dialog=ref<HTMLDialogElement>()
const name=ref(''),description=ref(''),parent=ref(''),library=ref(''),path=ref('')
const cover=ref<string|null>(null),report=ref<Report>(),pending=ref('')
const coverUrl=(p:Project)=>'/api/projects/'+p.id+'/cover?v='+p.opened
const preview=computed(()=>cover.value??(selected.value?.cover?coverUrl(selected.value):''))
const counts=computed(()=>{
  const c=report.value?.counts
  return c?[['漫画',c.book],['场景',c.scene],['镜头',c.shot],['分格版本',c.page_edit],['顺序快照',c.snapshot],['页面关联',c.reading_pair],['书签',c.reading_bookmark]]:[]
})
const dates=new Intl.DateTimeFormat('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
const settings=computed(()=>mode.value==='create'||mode.value==='edit')
const actions={create:'创建并打开',open:'打开项目',locate:'重新连接',edit:'保存设置',legacy:'创建副本并检查',review:'确认并打开副本',forget:'确认移出'}
async function work(task:()=>Promise<void>,message='正在读取…'){
  if(busy.value)return
  busy.value=true;error.value='';progress.value=message
  try{await task()}catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{busy.value=false;progress.value=''}
}
async function refresh(){list.value=await projects<Listing>()}
onMounted(()=>work(refresh))
function open(m:Mode,p?:Project){
  if(busy.value)return
  mode.value=m;selected.value=p;error.value='';report.value=undefined;pending.value=''
  name.value=p?.name||(m==='legacy'?'旧工作库':'')
  description.value=p?.description||'';parent.value=list.value.parent;library.value=p?.library||''
  cover.value=null;path.value=p?.path||''
  dialog.value?.showModal()
  if(m==='legacy')work(async()=>{report.value=await projects<Report>('/legacy')})
}
function demo(){work(async()=>goProject((await projects('/demo','POST')).id))}
function browse(field:'parent'|'library'|'path'){
  work(async()=>{
    const answer=await projects<{path:string}>('/browse','POST')
    if(!answer.path)return
    if(field==='parent')parent.value=answer.path
    if(field==='library')library.value=answer.path
    if(field==='path')path.value=answer.path
  },'请在系统窗口中选择文件夹…')
}
function loadCover(input:HTMLInputElement){
  const file=input.files?.[0]
  input.value=''
  if(!file)return
  if(file.size>8*1024*1024){error.value='请选择不超过 8 MB 的封面';return}
  work(()=>new Promise<void>((resolve,reject)=>{
    const reader=new FileReader()
    reader.onload=()=>{cover.value=String(reader.result);resolve()}
    reader.onerror=()=>reject(new Error('封面读取失败'))
    reader.readAsDataURL(file)
  }))
}
function submit(){
  work(async()=>{
    const p=selected.value
    const data={name:name.value.trim(),description:description.value,cover:cover.value,library:library.value}
    if(mode.value==='edit'||mode.value==='forget'){
      if(mode.value==='edit')await projects('/'+p!.id,'PATCH',data)
      else await projects('/'+p!.id,'DELETE')
      await refresh()
      dialog.value?.close()
      return
    }
    let result:Project & {review?:Report}
    if(mode.value==='create'||mode.value==='legacy'){
      result=await projects(mode.value==='legacy'?'/legacy':'','POST',{...data,parent:parent.value})
    }else{
      result=await projects('/open','POST',{path:path.value,expected:pending.value||p?.id||'',confirm:mode.value==='review'})
    }
    if(result.review){
      mode.value='review';report.value=result.review;path.value=result.path;pending.value=result.id
    }else goProject(result.id)
  },mode.value==='legacy'?'正在复制并校验旧库，请保持窗口打开…':'正在处理…')
}
</script>
<template>
<div class="home">
<header>
  <div class="logo" aria-hidden="true"><b></b><b></b><b></b></div>
  <strong>MANGA <em>STUDIO</em></strong><span>项目中心</span><i/>
  <button :disabled="busy" @click="demo">体验示例</button>
  <button :disabled="busy" @click="open('open')">打开项目</button>
  <button class="accent" :disabled="busy" @click="open('create')">＋ 新建项目</button>
</header>
<main>
  <div v-if="error&&!dialog?.open" role="alert">{{error}} <button @click="work(refresh)">重新加载</button></div>
  <section class="intro" v-if="!list.items.length">
    <div>
      <small>AI MANGA ANIMATION STUDIO</small>
      <h1>从一页漫画开始</h1>
      <p>导入漫画，校对分格，编排镜头。<br>每个项目独立保存书库、场景和制作记录。</p>
      <div class="row"><button class="solid" @click="open('create')">新建第一个项目</button>
        <button @click="open('open')">打开已有项目</button></div>
    </div>
    <svg viewBox="0 0 440 264" fill="none" aria-hidden="true">
      <defs><pattern id="dots" width="5" height="5" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.2" fill="#215b56"/></pattern></defs>
      <g transform="rotate(-5 216 131)" stroke="#203f40" stroke-width="3">
        <path fill="#a9c9bc" d="M50 38H384V244H50Z"/>
        <path fill="#fffdf7" d="M40 27H374V233H40Z"/>
        <path fill="#e1efe9" d="M53 40H232L176 220H53Z"/>
        <path fill="url(#dots)" stroke="none" d="M54 98L130 152L187 127L171 215H54Z"/>
        <circle cx="150" cy="98" r="32" fill="#edbe81" stroke="none"/>
        <path fill="#235553" d="M54 192L114 132L133 151L165 113L197 149L175 219H54Z"/>
        <path fill="#fffdf7" stroke="none" d="M165 116L191 145L170 136L164 141L159 132L145 140Z"/>
        <path fill="#255653" d="M245 40H360V118H221Z"/>
        <path fill="url(#dots)" d="M217 130H360V220H189Z"/>
        <path stroke="#feefd9" d="M253 59L323 75M241 78L300 81M245 102L349 84"/>
        <path fill="#fffdf7" d="M295 144L302 173L333 181L302 188L295 215L288 188L257 181L288 173Z"/>
      </g>
    </svg>
  </section>
  <section v-if="list.legacy" class="legacy row">
    <div><b>旧工作库仍在原处</b>
      <p>{{list.items.some(p=>p.kind==='legacy')?'已有迁移副本。再次创建会生成独立项目。':'可将原有场景、分格和关联复制到独立项目，核对后再打开。'}}</p>
    </div><i/><button @click="open('legacy')">从旧工作库创建项目</button>
  </section>
  <div class="row search">
    <h2>最近项目 <small>{{list.items.length}}</small></h2><i/>
    <input type="search" aria-label="搜索项目" placeholder="搜索名称或简介" v-model="filter">
  </div>
  <p v-if="!matches.length" class="empty">{{busy?'读取中…':filter?'没有找到匹配的项目':'创建或打开后，项目会出现在这里。'}}</p>
  <div class="cards">
    <section v-for="p in matches" :key="p.id" class="card">
      <button class="tile" :title="p.path" @click="p.available?goProject(p.id):open('locate',p)">
        <div class="cover" :class="{lost:!p.available}">
          <img v-if="p.cover" :src="coverUrl(p)" alt="">
          <span v-else>{{p.available?Array.from(p.name).slice(0,2).join(''):'待定位'}}</span>
          <small v-if="p.kind==='demo'">示例</small><small v-else-if="p.kind==='legacy'">旧库副本</small>
        </div>
        <div class="body">
          <h2>{{p.name}}</h2>
          <p v-if="p.available">{{p.book}} 本漫画 · {{p.scene}} 个场景 · {{p.shot}} 个镜头</p>
          <p v-else>目录已移动或项目异常，点此重新定位</p>
          <small :title="p.path">{{p.path}}</small>
        </div>
      </button>
      <div class="row tools">
        <small>{{dates.format(p.opened)}}</small><i/>
        <button v-if="p.available" @click="open('edit',p)">设置</button>
        <button v-else @click="open('locate',p)">重新定位</button>
        <button @click="open('forget',p)">移出</button>
      </div>
    </section>
  </div>
</main>
<dialog ref="dialog" :aria-label="headings[mode]" @cancel="busy&&$event.preventDefault()">
  <form @submit.prevent="submit">
    <h1>{{headings[mode]}}</h1>
    <template v-if="settings||mode==='legacy'">
      <label>项目名称<input v-model.trim="name" required maxlength="80" placeholder="给这部作品起个名字" autofocus></label>
      <div v-if="mode!=='edit'">
        <label for="parent">保存位置 · 将新建独立子目录</label>
        <div class="row"><input id="parent" v-model="parent" placeholder="默认项目目录">
          <button type="button" :disabled="busy" @click="browse('parent')">浏览</button></div>
      </div>
      <small v-else>{{path}}</small>
      <details v-if="settings" :open="mode==='edit'">
        <summary>封面、简介和本机书库（可选）</summary>
        <div class="options">
          <img v-if="preview" :src="preview" alt="项目封面">
          <div class="row"><input type="file" accept=".png,.jpg,.jpeg,.webp" aria-label="项目封面" @change="loadCover($event.target as HTMLInputElement)">
            <button v-if="preview" type="button" @click="cover=''">清除封面</button></div>
          <label>项目简介<textarea maxlength="500" rows="2" v-model="description"></textarea></label>
          <label for="library">外部漫画目录 · 只读引用</label>
          <div class="row"><input id="library" placeholder="可留空，之后也可手动导入" v-model="library">
            <button type="button" :disabled="busy" @click="browse('library')">浏览</button></div>
          <small>更换目录会影响外部原件的定位，已导入的本机副本不受影响。</small>
        </div>
      </details>
    </template>
    <template v-if="mode==='open'||mode==='locate'">
      <label for="path">包含 project.json 的项目文件夹</label>
      <div class="row"><input id="path" required v-model="path" placeholder="输入完整路径或浏览文件夹">
        <button type="button" :disabled="busy" @click="browse('path')">浏览</button></div>
    </template>
    <p v-if="mode==='forget'">将「{{selected?.name}}」从最近列表移出，保留磁盘上的全部文件。以后可用「打开项目」重新加入。</p>
    <p v-if="mode==='review'">已生成副本，原库保持不变。请核对数量和缺失项。稍后也可以通过「打开项目」选择此目录。<br><b>{{path}}</b></p>
    <section class="report" v-if="report">
      <div class="row"><span v-for="[label,total] in counts" :key="label">{{label}} {{total||0}}</span></div>
      <p v-if="mode==='legacy'">原库及文件约 {{(report.size/1048576).toFixed(1)}} MB，外部漫画只保留引用。复制前请关闭旧版服务。</p>
      <p v-else>完整性与记录校验通过 · 保留 {{report.cached}} 张缓存页</p>
      <details v-if="report.missing.length"><summary>待重新连接 {{report.missing.length}} 项</summary>
        <p>可在项目设置中重新指定外部漫画目录，或在漫画分格中重新导入相同内容。</p>
        <p v-for="item in report.missing" :key="item">{{item}}</p></details>
    </section>
    <p v-if="busy" role="status">{{progress}}</p>
    <div v-if="error" role="alert">{{error}}</div>
    <div class="row"><i/><button type="button" :disabled="busy" @click="dialog?.close();error=''">{{mode==='review'?'稍后打开':'取消'}}</button>
      <button type="submit" class="solid" :disabled="busy||(mode==='legacy'&&!report)">{{actions[mode]}}</button></div>
  </form>
</dialog>
</div>
</template>
<style scoped>
.home{min-height:100vh;background:#f4f5f0}
header{padding:18px max(4vw,calc((100vw - 1180px)/2));gap:12px}
.logo{display:flex;gap:3px;transform:skewX(-17deg);height:25px;margin:0 5px}
.logo b{width:6px;background:#eac28d}.logo b:last-child{background:#82b6ad}
main{max-width:1180px;width:92%;padding:34px 0 70px}
.intro{display:flex;justify-content:space-between;align-items:center;background:#e6ede6;padding:26px 6%;border:1px solid #d4e1d9;border-radius:16px}
.intro svg{width:44%;max-height:285px}
.intro small{font:bold 12px Georgia;letter-spacing:2px;color:var(--teal)}
.intro h1{font-size:clamp(25px,3vw,40px);margin:8px 0}
.intro p{line-height:1.85;color:#586e68;margin-bottom:20px}
.legacy{background:#fff5e2;border:1px solid #ecd7af;border-radius:12px;padding:18px 24px;margin:18px 0}
.legacy p{color:#725a39;font-size:13px;margin-top:3px}
.search{margin:30px 0 16px}.search h2{font-size:20px}.search input{width:min(250px,52%)}
.empty{color:#728680;text-align:center;padding:36px;border:1px dashed #bccbc2;border-radius:12px}
.cards{display:grid;gap:20px;grid-template-columns:repeat(auto-fill,minmax(min(310px,100%),1fr))}
.card{background:white;border-radius:13px;overflow:hidden;border:1px solid #d4ddd6;min-width:0}
.tile{width:100%;text-align:left;border:0;padding:0;display:block}
.cover{height:144px;background:repeating-linear-gradient(120deg,#0000 0 14px,#ffffff08 14px 15px),linear-gradient(130deg,#164d4b,#619c87);display:grid;place-items:center;color:white;position:relative}
.cover.lost{background:#788483}.cover img{width:100%;height:144px;object-fit:cover}
.cover span{font-size:38px;font-weight:bold;letter-spacing:4px}
.cover small{background:#192e32d9;padding:3px 10px;border-radius:6px;color:white;position:absolute;top:10px;left:10px}
.body{padding:16px}.body h2,.body small{display:block;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.body p{margin:5px 0}
.tools{padding:10px 16px;border-top:1px solid var(--line)}
.tools button{font-size:13px;padding:4px 10px}
dialog{width:min(520px,95vw);overflow-wrap:anywhere}
form .row input{flex:1}
summary{cursor:pointer;color:var(--teal)}
.options,.report{display:grid;gap:9px;margin-top:10px}
.options img{height:100px;object-fit:contain}
.report{background:#eff4ef;border-radius:8px;padding:15px}
@media(max-width:700px){.intro svg,header span{display:none}.intro{padding:26px}header{gap:7px}.logo{display:none}header strong{width:100%}main{padding-top:18px}}
</style>
