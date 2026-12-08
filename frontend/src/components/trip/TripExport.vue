<template>
  <a-button @click="open=true">导出行程</a-button>
  <a-modal v-model:open="open" title="导出行程" :footer="null">
    <label>导出范围 <select v-model="selected"><option :value="-1">完整行程</option><option v-for="(day,i) in plan.days" :key="day.date" :value="i">{{day.date}}</option></select></label>
    <p><a-checkbox v-model:checked="includeMap">步行路线</a-checkbox><a-checkbox v-model:checked="hotel">住宿</a-checkbox><a-checkbox v-if="availableBudget" v-model:checked="budget">全程预算</a-checkbox></p>
    <div ref="sheet" class="sheet">
      <section v-for="day in days" :key="day.date">
        <header><small>MyAgent · {{plan.city}}</small><h3>{{day.date}} · 第 {{day.day_index+1}} 天</h3><p>{{day.transportation}} · {{day.description}}</p></header>
        <article v-if="plan.is_fallback || plan.replay">{{plan.replay ? '离线示例' : '备用预览，含占位数据'}}</article>
        <article v-for="(a,i) in day.attractions" :key="i"><strong>{{i+1}}. {{a.name}}</strong><div>{{a.address}} · 预计 {{a.visit_duration}} 分钟</div>{{a.description}}</article>
        <article v-if="includeMap"><canvas v-if="day.walking_legs?.some(l=>l.path.length)" :ref="el => draw(el,day)" width="600" height="240"></canvas><small>{{day.walking_legs?.some(l=>l.path.length) ? '步行路线示意 · 按路段绘制' : '暂无可导出的步行路线，保留文字行程'}}</small></article>
        <article v-if="hotel && day.hotel">住宿 · {{day.hotel.name}}　{{day.hotel.address}}</article>
        <article v-for="meal in day.meals" :key="meal.type">{{meal.name}}　{{meal.description}}</article>
        <article v-for="w in plan.weather_info.filter(w=>w.date===day.date)" :key="w.date">天气 · {{w.day_weather}} {{w.day_temp}}°C</article>
      </section>
      <section v-if="budget && availableBudget"><article>{{availableBudget.ceiling ? "全程预算预留合计" : "全程预估预算"}} · ¥{{availableBudget.total}}<span v-if="availableBudget.ceiling"> / 上限 ¥{{availableBudget.ceiling}}</span></article></section>
    </div>
    <div class="export-formats" aria-label="下载格式">
      <a-button :disabled="busy" @click="downloadDocument('json')">下载 JSON</a-button>
      <a-button :disabled="busy" @click="downloadDocument('txt')">下载纯文本</a-button>
      <a-button :disabled="busy" @click="downloadDocument('md')">下载 Markdown</a-button>
      <a-button :disabled="busy" @click="download(false)">保存 PNG</a-button>
      <a-button :disabled="busy" @click="download(true)">保存 PDF</a-button>
    </div>
  </a-modal>
</template>
<script setup lang="ts">
import {ref,computed,nextTick} from 'vue'
import {message} from 'ant-design-vue'
import html2canvas from 'html2canvas'
import jsPDF from 'jspdf'
import type {Budget,DayPlan,TripPlan} from '@/types'
import {downloadTripFile, serializeTrip} from '@/services/tripExport'
const props=defineProps<{plan:TripPlan; displayBudget?: Budget | null}>()
const open=ref(false), selected=ref(-1), includeMap=ref(true), hotel=ref(true), budget=ref(true), busy=ref(false)
const sheet=ref<HTMLElement>()
const days=computed(()=>selected.value<0?props.plan.days:[props.plan.days[selected.value]])
const availableBudget = computed(() => props.displayBudget ?? props.plan.budget)
const filename = computed(() => {
  const city = props.plan.city.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
  return city + '旅行手册' + (selected.value >= 0 ? '_' + days.value[0]?.date : '')
})

const mimeTypes = {
  json: 'application/json;charset=utf-8',
  txt: 'text/plain;charset=utf-8',
  md: 'text/markdown;charset=utf-8'
}
function downloadDocument(format: keyof typeof mimeTypes) {
  if (!days.value.length) return
  const content = serializeTrip(props.plan, {
    days: days.value,
    singleDay: selected.value >= 0,
    includeLodging: hotel.value,
    includeWalking: includeMap.value,
    budget: budget.value ? availableBudget.value : undefined,
    estimatedBudget: !props.plan.budget
  }, format)
  downloadTripFile(content, filename.value + '.' + format, mimeTypes[format])
}

function draw(el:unknown, day:DayPlan) {
  if (!(el instanceof HTMLCanvasElement)) return
  const ctx=el.getContext('2d')
  const legs=day.walking_legs || []
  const points=legs.flatMap(l=>l.path)
  if (!ctx || !points.length) return
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity
  for(const [x,y] of points){xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y)}
  const scale=Math.min(550/Math.max(xmax-xmin,.00001),190/Math.max(ymax-ymin,.00001))
  ctx.fillStyle='#edf4ee';ctx.fillRect(0,0,600,240)
  ctx.strokeStyle='#185b55';ctx.lineWidth=3
  for(const leg of legs){
    ctx.beginPath()
    leg.path.forEach(([x,y],i)=>{const px=25+(x-xmin)*scale, py=215-(y-ymin)*scale
      if(i===0)ctx.moveTo(px,py);else ctx.lineTo(px,py)})
    ctx.stroke()
  }
  ctx.font='bold 14px sans-serif'
  ctx.textAlign='center'
  ctx.textBaseline='middle'
  for(const [index,stop] of day.attractions.entries()) {
    const x=25+(stop.location.longitude-xmin)*scale
    const y=215-(stop.location.latitude-ymin)*scale
    if(x<10 || x>590 || y<10 || y>230)continue
    ctx.fillStyle='#185b55'
    ctx.beginPath();ctx.arc(x,y,10,0,2*Math.PI);ctx.fill()
    ctx.fillStyle='white';ctx.fillText(String(index+1),x,y)
  }
}
async function download(pdf:boolean){
  if(!sheet.value || busy.value)return
  busy.value=true
  try{
    await nextTick()
    const capture=(el:HTMLElement)=>html2canvas(el,{backgroundColor:'#ffffff',scale:2,logging:false})
    const name=filename.value
    if(pdf){
      const doc=new jsPDF({compress:true})
      let first=true
      for(const section of Array.from(sheet.value.children)){
        if(!first)doc.addPage()
        first=false
        let y=12
        for(const block of Array.from(section.children)){
          const canvas=await capture(block as HTMLElement)
          const width=Math.min(186,270*canvas.width/canvas.height),height=canvas.height*width/canvas.width
          if(y+height>285){doc.addPage();y=12}
          doc.addImage(canvas,'PNG',12,y,width,height);y+=height+2
        }
      }
      doc.save(name+'.pdf')
    }else{
      const canvas=await capture(sheet.value)
      const link=document.createElement('a')
      link.download=name+'.png';link.href=canvas.toDataURL('image/png');link.click()
    }
  }catch{message.error('导出失败，请尝试按天导出')}
  finally{busy.value=false}
}
</script>
<style scoped>
.export-formats { display: flex; flex-wrap: wrap; gap: 8px; }
.sheet{background:white;color:#24413e;margin:16px 0}.sheet article,.sheet header{padding:12px 16px;border-bottom:1px solid #d6e2da;overflow-wrap:anywhere}.sheet header{background:#eaf3ec}.sheet h3{margin:4px 0}.sheet canvas{width:100%;display:block}
</style>