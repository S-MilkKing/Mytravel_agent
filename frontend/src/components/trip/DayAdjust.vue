<template>
  <div v-for="leg in day.walking_legs" :key="leg.origin + leg.destination">
    {{ leg.origin }} → {{ leg.destination }} · {{ leg.meters == null ? '步行距离未知' : leg.meters + ' 米，约 ' + Math.ceil((leg.seconds || 0) / 60) + ' 分钟' }}
  </div>
  <p v-if="day.walking_legs?.length && day.walking_legs.every(l=>l.meters != null)">当天景点间步行共 {{day.walking_legs.reduce((sum,l)=>sum+(l.meters || 0),0)}} 米</p>
  <p v-if="day.saved_meters">相较调整前少走 {{ day.saved_meters }} 米</p>
  <a-button v-if="enabled && day.attractions.length" @click="openDialog">调整这一天</a-button>
  <a-modal v-model:open="open" title="调整这一天" :footer="null" :mask-closable="!busy" :closable="!busy" :keyboard="!busy">
    <p>勾选要保留原位置的景点</p>
    <a-checkbox-group v-model:value="locked" :disabled="busy" @change="draft = null">
      <a-checkbox v-for="(stop,i) in day.attractions" :key="i" :value="i">{{stop.name}}</a-checkbox>
    </a-checkbox-group>
    <p>希望替换为哪类地点？</p>
    <a-input v-model:value="keywords" placeholder="例如：博物馆、美术馆" :maxlength="120" :disabled="busy" @change="draft = null"/>
    <p><a-checkbox v-model:checked="optimize" :disabled="busy" @change="draft = null">比较步行距离，保留更短顺序</a-checkbox></p>
    <a-button :loading="busy" :disabled="!keywords.trim() && !optimize" @click="preview">预览调整</a-button>
    <div v-if="draft">
      <p>原安排　{{day.attractions.map(a=>a.name).join(' → ')}}</p>
      <p>新安排　{{draft.attractions.map(a=>a.name).join(' → ')}}</p>
      <p v-if="draft.saved_meters">同组景点调序节省 {{draft.saved_meters}} 米</p>
      <a-button type="primary" @click="confirm">保存这一天</a-button>
    </div>
  </a-modal>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {message} from 'ant-design-vue'
import api from '@/services/api'
import type {DayPlan} from '@/types'
const props = defineProps<{day:DayPlan, city:string, exclude:string[], enabled:boolean}>()
const emit = defineEmits<{save:[day:DayPlan]}>()
const open=ref(false), busy=ref(false), optimize=ref(false), keywords=ref('')
const locked=ref<number[]>([]), draft=ref<DayPlan|null>(null)
function openDialog() {
  draft.value=null
  locked.value=[]
  keywords.value=''
  optimize.value=false
  open.value=true
}
async function preview() {
  busy.value=true
  draft.value=null
  try {
    const {data}=await api.post<DayPlan>('/api/trip/day-preview',{city:props.city,day:props.day,
      locked:locked.value,keywords:keywords.value,exclude_ids:props.exclude,optimize:optimize.value})
    draft.value=data
  } catch(error:any) {message.error(error.response?.data?.detail || '调整失败，请重试')}
  finally {busy.value=false}
}
function confirm() {
  if(draft.value) emit('save',draft.value)
  open.value=false
}
</script>