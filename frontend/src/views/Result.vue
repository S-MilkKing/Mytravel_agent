<template>
  <div class="result-container">
    <!-- 页面头部 -->
    <div class="page-header">
      <a-button class="back-button" size="large" @click="goBack">
        ← 返回首页
      </a-button>
      <a-space size="middle">
        <a-button v-if="!editMode" @click="toggleEditMode" type="default">
          ✏️ 编辑行程
        </a-button>
        <a-button v-else @click="saveChanges" type="primary">
          💾 保存修改
        </a-button>
        <a-button v-if="editMode" @click="cancelEdit" type="default">
          ❌ 取消编辑
        </a-button>

        <!-- 导出按钮 -->
        <TripExport v-if="tripPlan && !editMode" :plan="tripPlan" :display-budget="displayBudget" />
      </a-space>
    </div>

    <div v-if="tripPlan" class="content-wrapper">
      <!-- 侧边导航 -->
      <div class="side-nav">
        <a-affix :offset-top="80">
          <a-menu mode="inline" :selected-keys="[activeSection]" @click="scrollToSection">
            <a-menu-item key="overview">
              <span>📋 行程概览</span>
            </a-menu-item>
            <a-menu-item key="budget">
              <span>💰 预算明细</span>
            </a-menu-item>
            <a-menu-item key="map">
              <span>📍 景点地图</span>
            </a-menu-item>
            <a-sub-menu key="days" title="📅 每日行程">
              <a-menu-item v-for="(day, index) in tripPlan.days" :key="`day-${index}`">
                第{{ day.day_index + 1 }}天
              </a-menu-item>
            </a-sub-menu>
            <a-menu-item key="weather" v-if="tripPlan.weather_info && tripPlan.weather_info.length > 0">
              <span>🌤️ 天气信息</span>
            </a-menu-item>
          </a-menu>
        </a-affix>
      </div>

      <!-- 主内容区 -->
      <div class="main-content">
        <!-- 顶部信息区:左侧概览+预算,右侧地图 -->
        <a-alert
      v-if="tripPlan.is_fallback"
      type="warning"
      show-icon
      message="当前展示的是备用行程"
      description="本次生成失败。下方的景点和坐标为占位数据，仅供预览。"
      />
        <a-alert v-if="tripPlan.replay" message="离线回放 · 已保存的行程样例" type="info" />
        <div class="top-info-section">
          <!-- 左侧:行程概览和预算明细 -->
          <div class="left-info">
            <!-- 行程概览 -->
            <a-card id="overview" :title="`${tripPlan.city}旅行计划`" :bordered="false" class="overview-card">
              <div class="overview-content">
                <div class="info-item">
                  <span class="info-label">📅 日期:</span>
                  <span class="info-value">{{ tripPlan.start_date }} 至 {{ tripPlan.end_date }}</span>
                </div>
                <div class="info-item">
                  <span class="info-label">💡 建议:</span>
                  <span class="info-value">{{ tripPlan.overall_suggestions }}</span>
                </div>
              </div>
            </a-card>

            <!-- 预算明细 -->
            <a-card id="budget" title="💰 预算明细" :bordered="false" class="budget-card">
              <p v-if="!tripPlan.budget && displayBudget">单人、一间房的粗估 · 未知门票按 ¥50/站，住宿按所选档位上沿及实际旅程晚数，餐饮至少 ¥80/天，非纯步行交通按 ¥30/天。请以实际报价为准。</p>
              <p v-else-if="!displayBudget">备用行程暂无预算。</p>
              <template v-if="displayBudget">
              <p v-if="displayBudget.ceiling">
                全程上限 ¥{{ displayBudget.ceiling }} · 未分配 ¥{{ displayBudget.ceiling - displayBudget.total }}。
                以下金额为你填写的预留费用，实际费用请核对票价、房价及交通报价。
              </p>
              <div class="budget-grid">
                <div class="budget-item">
                  <div class="budget-label">景点门票</div>
                  <div class="budget-value">¥{{ displayBudget.total_attractions }}</div>
                </div>
                <div class="budget-item">
                  <div class="budget-label">酒店住宿</div>
                  <div class="budget-value">¥{{ displayBudget.total_hotels }}</div>
                </div>
                <div class="budget-item">
                  <div class="budget-label">餐饮费用</div>
                  <div class="budget-value">¥{{ displayBudget.total_meals }}</div>
                </div>
                <div class="budget-item">
                  <div class="budget-label">交通费用</div>
                  <div class="budget-value">¥{{ displayBudget.total_transportation }}</div>
                </div>
              </div>
              <div class="budget-total">
                <span class="total-label">{{ displayBudget.ceiling ? "预留合计" : "预估总费用" }}</span>
                <span class="total-value">¥{{ displayBudget.total }}</span>
              </div>
              </template>
            </a-card>
          </div>

          <!-- 右侧:地图 -->
          <div class="right-map">
            <a-card id="map" title="📍 第一天景点地图" :bordered="false" class="map-card">
              <div v-if="firstDayStops.length" class="day-map">
                <div class="map-viewport">
                  <div v-if="!tripPlan.replay && !mapUnavailable" id="amap-container"></div>
                  <div v-else class="map-preview">
                    <p>{{ tripPlan.replay ? '离线路线示意' : mapHint }}</p>
                    <svg viewBox="0 0 320 200" role="img" aria-label="第一天景点连线">
                      <polyline :points="schematic.map(p => p.join(',')).join(' ')" fill="none" stroke="#256a61" stroke-width="3"/>
                      <g v-for="([x, y], index) in schematic" :key="index">
                        <circle :cx="x" :cy="y" r="11" fill="#185b55" stroke="white"/>
                        <text :x="x" :y="y" dy=".35em" text-anchor="middle" fill="white" font-size="11">{{ index + 1 }}</text>
                      </g>
                    </svg>
                  </div>
                </div>
                <section class="map-itinerary" aria-labelledby="map-itinerary-title">
                  <h3 id="map-itinerary-title">游览顺序</h3>
                  <ol class="map-stops" role="list">
                    <li v-for="(stop, index) in firstDayStops" :key="index">
                      <span class="map-stop-number" :aria-label="`第 ${index + 1} 站`">{{ index + 1 }}</span>
                      <div class="map-stop-copy">
                        <strong>{{ stop.name }}</strong>
                        <span v-if="stop.address">{{ stop.address }}</span>
                      </div>
                    </li>
                  </ol>
                </section>
              </div>
              <a-empty v-else description="第一天暂无可标注景点" />
            </a-card>
          </div>
        </div>

        <!-- 每日行程:可折叠 -->
        <a-card title="📅 每日行程" :bordered="false" class="days-card">
          <a-collapse v-model:activeKey="activeDays" accordion>
            <a-collapse-panel
              v-for="(day, index) in tripPlan.days"
              :key="index"
              :id="`day-${index}`"
            >
              <template #header>
                <div class="day-header">
                  <span class="day-title">第{{ day.day_index + 1 }}天</span>
                  <span class="day-date">{{ day.date }}</span>
                </div>
              </template>

              <!-- 行程基本信息 -->
              <DayAdjust :day="day" :city="tripPlan.city" :exclude="tripPlan.days.flatMap(d => d.attractions.map(a => a.poi_id || ''))" :enabled="!tripPlan.replay && !tripPlan.is_fallback && !editMode" @save="replaceDay(index,$event)" />
              <div class="day-info">
                <div class="info-row">
                  <span class="label">📝 行程描述:</span>
                  <span class="value">{{ day.description }}</span>
                </div>
                <div class="info-row">
                  <span class="label">🚗 交通方式:</span>
                  <span class="value">{{ day.transportation }}</span>
                </div>
                <div class="info-row">
                  <span class="label">🏨 住宿:</span>
                  <span class="value">{{ day.accommodation }}</span>
                  <a-button v-if="hotelChoices(day).length < 4 && !tripPlan.replay && !tripPlan.is_fallback" size="small" :loading="retryingHotel" @click="retryHotel(day)">搜索首站附近住宿</a-button>
                </div>
              </div>

              <!-- 景点安排 -->
              <a-divider class="itinerary-divider"><span class="section-glyph" aria-hidden="true">🎯</span> 景点安排</a-divider>
              <a-list
                :data-source="day.attractions"
                :grid="{ gutter: 16, column: 2 }"
              >
                <template #renderItem="{ item, index }">
                  <a-list-item>
                    <a-card :title="item.name" size="small" class="attraction-card">
                      <!-- 编辑模式下的操作按钮 -->
                      <template #extra v-if="editMode">
                        <a-space>
                          <a-button
                            size="small"
                            @click="moveAttraction(day.day_index, index, 'up')"
                            :disabled="index === 0"
                          >
                            ↑
                          </a-button>
                          <a-button
                            size="small"
                            @click="moveAttraction(day.day_index, index, 'down')"
                            :disabled="index === day.attractions.length - 1"
                          >
                            ↓
                          </a-button>
                          <a-button
                            size="small"
                            danger
                            @click="deleteAttraction(day.day_index, index)"
                          >
                            🗑️
                          </a-button>
                        </a-space>
                      </template>

                      <!-- 景点图片 -->
                      <div class="attraction-image-wrapper">
                        <img
                          :src="item.photos?.[0] && !failedPhotos.has(item.name) ? item.photos[0] : getAttractionImage(item.name, index)"
                          :alt="item.name"
                          :title="item.photos?.[0] && !failedPhotos.has(item.name) ? '高德地点照片' : attractionPhotos[item.name] && !failedPhotos.has(item.name) ? 'Unsplash 搜索参考图' : '暂无地点照片'"
                          loading="lazy"
                          class="attraction-image"
                          @error="failedPhotos.add(item.name)"
                        />
                        <div class="attraction-badge">
                          <span class="badge-number">{{ index + 1 }}</span>
                        </div>
                        <div v-if="item.ticket_price" class="price-tag">
                          ¥{{ item.ticket_price }}
                        </div>
                      </div>

                      <!-- 编辑模式下可编辑的字段 -->
                      <div v-if="editMode">
                        <p><strong>地址:</strong></p>
                        <a-input v-model:value="item.address" size="small" style="margin-bottom: 8px" />

                        <p><strong>游览时长(分钟):</strong></p>
                        <a-input-number v-model:value="item.visit_duration" :min="10" :max="480" size="small" style="width: 100%; margin-bottom: 8px" />

                        <p><strong>描述:</strong></p>
                        <a-textarea v-model:value="item.description" :rows="2" size="small" style="margin-bottom: 8px" />
                      </div>

                      <!-- 查看模式 -->
                      <div v-else>
                        <p><strong>地址:</strong> {{ item.address }}</p>
                        <p><strong>游览时长:</strong> {{ item.visit_duration }}分钟</p>
                        <p><strong>描述:</strong> {{ item.description }}</p>
                        <p v-if="item.rating"><strong>评分:</strong> {{ item.rating }}⭐</p>
                      </div>
                    </a-card>
                  </a-list-item>
                </template>
              </a-list>

              <!-- 酒店推荐 -->
              <a-divider v-if="hotelChoices(day).length" class="itinerary-divider"><span class="section-glyph" aria-hidden="true">🏨</span> 住宿推荐</a-divider>
              <a-card v-for="hotel in hotelChoices(day)" :key="hotel.poi_id || hotel.name" size="small" class="hotel-card">
                <template #title>
                  <span class="hotel-title">{{ hotel.name }} <small>{{ hotel === hotelChoices(day)[0] ? "首选" : "备选" }}</small></span>
                </template>
                <a-descriptions :column="2" size="small">
                  <a-descriptions-item label="地址">{{ hotel.address || "暂无地址" }}</a-descriptions-item>
                  <a-descriptions-item label="类型">{{ hotel.type }}</a-descriptions-item>
                  <a-descriptions-item label="每晚预算参考">{{ hotel.price_range && hotel.price_range !== "价格待核实" ? hotel.price_range : hotelBand(day.accommodation) + " · 按偏好估算" }}</a-descriptions-item>
                  <a-descriptions-item label="评分">{{ hotel.rating ? hotel.rating + " / 5" : "暂无评分" }}</a-descriptions-item>
                  <a-descriptions-item label="距当天首站（直线）">{{ hotelDistance(hotel, day) }}</a-descriptions-item>
                  <a-descriptions-item v-if="hotel.reference_cost != null" label="高德参考人均">¥{{ hotel.reference_cost }}</a-descriptions-item>
                </a-descriptions>
              </a-card>

              <!-- 餐饮安排 -->
              <a-divider class="itinerary-divider"><span class="section-glyph" aria-hidden="true">🍽️</span> 餐饮安排</a-divider>
              <div class="meal-grid">
                <section v-for="slot in mealSlots" :key="slot.type" class="meal-group">
                  <h3><span class="meal-symbol" aria-hidden="true">{{ slot.icon }}</span>{{ slot.label }}</h3>
                  <p v-if="!mealChoices(day, slot.type).length" class="meal-muted">暂无合适候选</p>
                  <article v-for="(meal, index) in mealChoices(day, slot.type)" :key="meal.name + index" class="meal-row">
                    <header><strong>{{ meal.name }}</strong><span class="meal-badge">{{ index ? '备选' : '推荐' }}</span></header>
                    <div v-if="meal.address"><span aria-hidden="true">📍</span> {{ meal.address }}</div>
                    <div><span aria-hidden="true">¥</span> 参考人均 {{ meal.reference_cost ?? '暂无' }}</div>
                    <div><span aria-hidden="true">◷</span> {{ meal.opening_hours || '营业时间待核实' }}</div>
                  </article>
                </section>
              </div>
            </a-collapse-panel>
          </a-collapse>
        </a-card>

        <a-card id="weather" v-if="tripPlan.weather_info && tripPlan.weather_info.length > 0" title="天气信息" style="margin-top: 20px" :bordered="false">
        <a-list
          :data-source="tripPlan.weather_info"
          :grid="{ gutter: 16, column: 3 }"
        >
          <template #renderItem="{ item }">
            <a-list-item>
              <a-card size="small" class="weather-card">
                <div class="weather-date">{{ item.date }}</div>
                <div class="weather-info-row">
                  <span class="weather-icon" aria-hidden="true">{{ weatherIcon(item.day_weather) }}</span>
                  <div>
                    <div class="weather-label">白天</div>
                    <div class="weather-value">{{ item.day_weather }} {{ item.day_temp }}°C</div>
                  </div>
                </div>
                <div class="weather-info-row">
                  <span class="weather-icon" aria-hidden="true">{{ weatherIcon(item.night_weather, true) }}</span>
                  <div>
                    <div class="weather-label">夜间</div>
                    <div class="weather-value">{{ item.night_weather }} {{ item.night_temp }}°C</div>
                  </div>
                </div>
                <div class="weather-wind">
                  💨 {{ item.wind_direction }} {{ item.wind_power }}
                </div>
              </a-card>
            </a-list-item>
          </template>
        </a-list>
        </a-card>
      </div>
    </div>

    <a-empty v-else description="没有找到旅行计划数据">
      <template #image>
        <div style="font-size: 80px;">🗺️</div>
      </template>
      <template #description>
        <span style="color: #999;">暂无旅行计划数据,请先创建行程</span>
      </template>
      <a-button type="primary" @click="goBack">返回首页创建行程</a-button>
    </a-empty>

    <!-- 回到顶部按钮 -->
    <a-back-top :visibility-height="300">
      <div class="back-top-button">
        ↑
      </div>
    </a-back-top>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import api from '@/services/api'
import DayAdjust from '@/components/trip/DayAdjust.vue'
import TripExport from '@/components/trip/TripExport.vue'
import { loadPlan, savePlan } from '@/services/tripStorage'
import type {DayPlan, Hotel} from '@/types'
import AMapLoader from '@amap/amap-jsapi-loader'


import type { TripPlan } from '@/types'

const router = useRouter()
const tripPlan = ref<TripPlan | null>(null)
const retryingHotel = ref(false)
async function retryHotel(day:DayPlan) {
  if (!tripPlan.value || retryingHotel.value) return
  retryingHotel.value=true
  try {
    const {data}=await api.post('/api/trip/hotel-retry',{city:tripPlan.value.city,preference:day.accommodation,day})
    const { hotel_options, ...hotel } = data
    day.hotel = hotel
    day.hotel_options = hotel_options
    savePlan(tripPlan.value)
    message.success('已补充当天住宿')
  } catch(error:any) {message.warning(error.response?.data?.detail || '酒店查询失败')}
  finally {retryingHotel.value=false}
}
const editMode = ref(false)
const originalPlan = ref<TripPlan | null>(null)
const attractionPhotos = ref<Record<string, string>>({})
const failedPhotos = ref(new Set<string>())
function hotelChoices(day: DayPlan) {
  return [...(day.hotel ? [day.hotel] : []), ...(day.hotel_options || [])]
    .filter(hotel => (hotelMeters(hotel, day) ?? 0) <= 5000)
}
function hotelMeters(hotel: Hotel, day: DayPlan) {
  const start = hotel.location
  const end = day.attractions[0]?.location
  if (!start || !end) return null
  const rad = Math.PI / 180
  const a = Math.sin((end.latitude - start.latitude) * rad / 2) ** 2 +
    Math.cos(start.latitude * rad) * Math.cos(end.latitude * rad) *
    Math.sin((end.longitude - start.longitude) * rad / 2) ** 2
  return Math.round(12742000 * Math.asin(Math.sqrt(Math.min(1, a))))
}
function hotelDistance(hotel: Hotel, day: DayPlan) {
  const meters = hotelMeters(hotel, day)
  if (meters == null) return '暂无' 
  return meters < 1000 ? meters + ' 米' : (meters / 1000).toFixed(1) + ' 公里'
}
function hotelBandStart(preference: string) {
  if (preference.includes('豪华')) return 400
  if (preference.includes('舒适') || preference.includes('商务')) return 250
  if (preference.includes('民宿')) return 150
  return 100
}
function hotelBand(preference: string) {
  const min = hotelBandStart(preference)
  return `¥${min}–${min + 50}`
}

const displayBudget = computed(() => {
  const plan = tripPlan.value
  if (!plan) return null
  if (plan.budget) return plan.budget
  if (plan.is_fallback) return null
  const total_attractions = plan.days.reduce((sum, day) =>
    sum + day.attractions.reduce((subtotal, attraction) => subtotal + (attraction.ticket_price || 50), 0), 0)
  const lodgingDays = plan.include_final_night ? plan.days : plan.days.slice(0, -1)
  const total_hotels = lodgingDays.reduce((sum, day) => sum + hotelBandStart(day.accommodation) + 50, 0)
  const total_meals = plan.days.reduce((sum, day) =>
    sum + Math.max(80, Math.ceil(day.meals.reduce((subtotal, meal) => subtotal + (meal.reference_cost || 0), 0))), 0)
  const total_transportation = plan.days.reduce((sum, day) => sum + (day.transportation === '步行' ? 0 : 30), 0)
  return { total_attractions, total_hotels, total_meals, total_transportation, ceiling: null,
    total: total_attractions + total_hotels + total_meals + total_transportation }
})

const mapUnavailable = ref(false)
const mapHint = ref('高德底图暂不可用，显示点位示意')
const firstDayStops = computed(() => (tripPlan.value?.days[0]?.attractions || []).filter(
  ({location}) => Number.isFinite(location?.longitude) && Number.isFinite(location?.latitude)
))
const schematic = computed(() => {
  if (!firstDayStops.value.length) return []
  const xs = firstDayStops.value.map(a => a.location.longitude)
  const ys = firstDayStops.value.map(a => a.location.latitude)
  const xmin = Math.min(...xs), xmax = Math.max(...xs), ymin = Math.min(...ys), ymax = Math.max(...ys)
  const scale = Math.min(260 / Math.max(xmax - xmin, .00001), 140 / Math.max(ymax - ymin, .00001))
  return xs.map((x, i) => [160 + (x - (xmin + xmax) / 2) * scale, 100 - (ys[i] - (ymin + ymax) / 2) * scale])
})
const activeSection = ref('overview')
const activeDays = ref<number[]>([0]) // 默认展开第一天
let map: any = null
let mapRun = 0
let mapTimer: number | undefined
function clearMap() {
  mapRun += 1
  window.clearTimeout(mapTimer)
  map?.destroy()
  map = null
}
onBeforeUnmount(clearMap)

onMounted(async () => {
  const data = loadPlan()
  if (data) {
    try { tripPlan.value = JSON.parse(data) }
    catch { message.warning('行程读取失败，请重新规划'); router.replace('/'); return }
    // 加载景点图片
    if (tripPlan.value?.replay) return
    void loadAttractionPhotos()
    // 等待DOM渲染完成后初始化地图
    await nextTick()
    initMap()
  }
})

const goBack = () => {
  router.push('/')
}

// 滚动到指定区域
const scrollToSection = ({ key }: { key: string }) => {
  activeSection.value = key
  const element = document.getElementById(key)
  if (element) {
    element.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

// 切换编辑模式
const toggleEditMode = () => {
  editMode.value = true
  // 保存原始数据用于取消编辑
  originalPlan.value = JSON.parse(JSON.stringify(tripPlan.value))
  message.info('进入编辑模式')
}

// 保存修改
const saveChanges = () => {
  editMode.value = false
  if (tripPlan.value) savePlan(tripPlan.value)
  message.success('修改已保存')

  // 重新初始化地图以反映更改
  clearMap()
  nextTick(() => {
    if (!tripPlan.value?.replay) initMap()
  })
}

// 取消编辑
const cancelEdit = () => {
  if (originalPlan.value) {
    tripPlan.value = JSON.parse(JSON.stringify(originalPlan.value))
  }
  editMode.value = false
  message.info('已取消编辑')
}

// 删除景点
const deleteAttraction = (dayIndex: number, attrIndex: number) => {
  if (!tripPlan.value) return

  const day = tripPlan.value.days[dayIndex]
  if (day.attractions.length <= 1) {
    message.warning('每天至少需要保留一个景点')
    return
  }

  day.walking_legs = []
  day.saved_meters = 0
  day.attractions.splice(attrIndex, 1)
  message.success('景点已删除')
}

// 移动景点顺序
const moveAttraction = (dayIndex: number, attrIndex: number, direction: 'up' | 'down') => {
  if (!tripPlan.value) return

  const day = tripPlan.value.days[dayIndex]
  day.walking_legs = []
  day.saved_meters = 0
  const attractions = day.attractions

  if (direction === 'up' && attrIndex > 0) {
    [attractions[attrIndex], attractions[attrIndex - 1]] = [attractions[attrIndex - 1], attractions[attrIndex]]
  } else if (direction === 'down' && attrIndex < attractions.length - 1) {
    [attractions[attrIndex], attractions[attrIndex + 1]] = [attractions[attrIndex + 1], attractions[attrIndex]]
  }
}

const mealSlots = [
  { type: 'breakfast', label: '早餐', icon: '🥐' },
  { type: 'lunch', label: '午餐', icon: '🍜' },
  { type: 'dinner', label: '晚餐', icon: '🍲' }
]
function mealChoices(day: DayPlan, type: string) {
  return [...day.meals, ...(day.meal_options || [])].filter(meal => meal.type === type)
}

function weatherIcon(description: string, night = false) {
  if (/雷/.test(description)) return '⛈️'
  if (/冰雹|雨夹雪/.test(description)) return '🌨️'
  if (/雪|冻雨/.test(description)) return '❄️'
  if (/雨/.test(description)) return '🌧️'
  if (/雾|霾|沙|尘/.test(description)) return '🌫️'
  if (/风/.test(description)) return '🌬️'
  if (/多云|少云/.test(description)) return night ? '☁️' : '⛅'
  if (/阴|云/.test(description)) return '☁️'
  if (/晴/.test(description)) return night ? '🌙' : '☀️'
  return '—'
}

// 加载所有景点图片
const loadAttractionPhotos = async () => {
  if (!tripPlan.value) return

  const promises: Promise<void>[] = []

  tripPlan.value.days.forEach(day => {
    day.attractions.forEach(attraction => {
      if (attraction.photos?.length || !attraction.poi_id) return
      const promise = api.get('/api/poi/photo', { params: { name: attraction.name, city: tripPlan.value?.city } })
        .then(({data}) => {
          if (data.success && data.data.photo_url) {
            attractionPhotos.value[attraction.name] = data.data.photo_url
          }
        })
        .catch(err => {
          console.error(`获取${attraction.name}图片失败:`, err)
        })

      promises.push(promise)
    })
  })

  await Promise.all(promises)
}

// 获取景点图片
const getAttractionImage = (name: string, index: number): string => {
  // 如果已加载真实图片,返回真实图片
  if (attractionPhotos.value[name] && !failedPhotos.value.has(name)) {
    return attractionPhotos.value[name]
  }

  // 返回一个纯色占位图(避免跨域问题)
  const colors = [
    { start: '#667eea', end: '#764ba2' },
    { start: '#f093fb', end: '#f5576c' },
    { start: '#4facfe', end: '#00f2fe' },
    { start: '#43e97b', end: '#38f9d7' },
    { start: '#fa709a', end: '#fee140' }
  ]
  const colorIndex = index % colors.length
  const { start, end } = colors[colorIndex]

  // 使用base64编码避免中文问题
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">
    <defs>
      <linearGradient id="grad${index}" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" style="stop-color:${start};stop-opacity:1" />
        <stop offset="100%" style="stop-color:${end};stop-opacity:1" />
      </linearGradient>
    </defs>
    <rect width="400" height="300" fill="url(#grad${index})"/>
    <text x="50%" y="50%" dominant-baseline="middle" text-anchor="middle" font-family="sans-serif" font-size="24" font-weight="bold" fill="white">景点图片暂缺</text>
  </svg>`

  return `data:image/svg+xml;base64,${btoa(unescape(encodeURIComponent(svg)))}`
}

function replaceDay(index:number, day:DayPlan) {
  if (!tripPlan.value) return
  tripPlan.value.days[index] = day
  saveChanges()
}

const initMap = async () => {
  if (!firstDayStops.value.length) return
  const key = import.meta.env.VITE_AMAP_WEB_JS_KEY
  if (!key) {
    mapHint.value = "缺少高德 Web 端 JS API Key，显示点位示意"
    mapUnavailable.value = true
    return
  }
  const run = ++mapRun
  mapUnavailable.value = false
  await nextTick()
  const fallback = (hint = "高德底图加载超时，显示点位示意") => {
    if (run !== mapRun) return
    clearMap()
    mapHint.value = hint
    mapUnavailable.value = true
  }
  mapTimer = window.setTimeout(() => fallback(), 12000)
  const serviceHost = import.meta.env.VITE_AMAP_SERVICE_HOST
  const securityJsCode = import.meta.env.VITE_AMAP_SECURITY_JS_CODE
  const mapWindow = window as Window & { _AMapSecurityConfig?: { serviceHost?: string; securityJsCode?: string } }
  if (serviceHost || securityJsCode) {
    mapWindow._AMapSecurityConfig = serviceHost ? { serviceHost } : { securityJsCode }
  }
  try {
    const AMap = await AMapLoader.load({ key, version: '2.0' })
    if (run !== mapRun) return
    const path = firstDayStops.value.map(({location}) => [location.longitude, location.latitude])
    map = new AMap.Map('amap-container', { zoom: 14, center: path[0], viewMode: '2D' })
    map.on('complete', () => window.clearTimeout(mapTimer))
    const markers = firstDayStops.value.map((stop, i) => new AMap.Marker({
      position: path[i], title: stop.name,
      label: {content: String(i + 1), direction: 'top'}
    }))
    map.add(markers)
    if (path.length > 1) {
      map.add(new AMap.Polyline({ path, strokeColor:'#185b55', strokeWeight:4, strokeStyle:'dashed' }))
      map.setFitView(markers, false, [42, 42, 42, 42], 16)
    }
  } catch {
    fallback("高德底图加载失败，请核对 JS API Key、安全配置和域名白名单")
  }
}
</script>

<style scoped>
.itinerary-divider :deep(.ant-divider-inner-text) { color:#234741; font-size:20px; font-weight:700; }
.section-glyph { display:inline-block; font-size:23px; margin-right:5px; vertical-align:middle; }
.meal-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr)); gap:16px; }
.meal-group { border:1px solid #dae7df; border-radius:12px; padding:14px; background:#f5f9f6; min-width:0; }
.meal-group h3 { display:flex; gap:8px; align-items:center; color:#24584f; margin:0 0 10px; font-size:17px; }
.meal-symbol { display:grid; place-items:center; width:32px; height:32px; border-radius:9px; background:#e4f0e9; }
.meal-row { padding:10px; border-radius:8px; background:white; margin-top:8px; line-height:1.6; overflow-wrap:anywhere; }
.meal-row header { display:flex; align-items:baseline; gap:8px; justify-content:space-between; }
.meal-row div,.meal-muted { font-size:13px; color:#506960; }
.meal-badge { flex-shrink:0; font-size:11px; color:#235850; background:#e3f2e9; border-radius:4px; padding:1px 5px; }

.result-container {
  min-height: 100vh;
  background: #f3f6f4;
  padding: 40px 20px;
}

.page-header {
  max-width: 1200px;
  margin: 0 auto 30px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  animation: fadeInDown 0.6s ease-out;
}

.back-button {
  border-radius: 8px;
  font-weight: 500;
}

/* 内容布局 */
.content-wrapper {
  max-width: 1400px;
  margin: 0 auto;
  display: flex;
  gap: 24px;
}

.side-nav {
  width: 240px;
  flex-shrink: 0;
}

.side-nav :deep(.ant-menu) {
  border-radius: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
  background: white;
}

.side-nav :deep(.ant-menu-item) {
  margin: 4px 8px;
  border-radius: 8px;
  transition: all 0.3s ease;
}

.side-nav :deep(.ant-menu-item-selected) {
  background: linear-gradient(135deg, #286a62 0%, #18544e 100%);
  color: white;
}

.side-nav :deep(.ant-menu-item:hover) {
  background: #e8f2ed;
}

.main-content {
  flex: 1;
  min-width: 0;
}

/* 景点图片样式 */
.attraction-image-wrapper {
  position: relative;
  margin-bottom: 12px;
  border-radius: 8px;
  overflow: hidden;
}

.attraction-image {
  width: 100%;
  height: 200px;
  object-fit: cover;
  transition: transform 0.3s ease;
}

.attraction-image-wrapper:hover .attraction-image {
  transform: scale(1.05);
}

.attraction-badge {
  position: absolute;
  top: 12px;
  left: 12px;
  background: linear-gradient(135deg, #286a62 0%, #18544e 100%);
  color: white;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: bold;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

.badge-number {
  font-size: 18px;
}

.price-tag {
  position: absolute;
  top: 12px;
  right: 12px;
  background: rgba(255, 77, 79, 0.9);
  color: white;
  padding: 4px 12px;
  border-radius: 12px;
  font-weight: bold;
  font-size: 14px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

/* 天气卡片样式 */
.weather-card {
  background: linear-gradient(135deg, #e0f7fa 0%, #b2ebf2 100%);
  border: none !important;
  transition: all 0.3s ease;
}

.weather-card:hover {
  transform: translateY(-4px);
  box-shadow: 0 8px 16px rgba(0, 0, 0, 0.15);
}

.weather-date {
  font-size: 16px;
  font-weight: bold;
  color: #00796b;
  margin-bottom: 12px;
  text-align: center;
}

.weather-info-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}

.weather-icon {
  font-size: 24px;
}

.weather-label {
  font-size: 12px;
  color: #666;
}

.weather-value {
  font-size: 16px;
  font-weight: 600;
  color: #00796b;
}

.weather-wind {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(0, 121, 107, 0.2);
  text-align: center;
  color: #00796b;
  font-size: 14px;
}

/* 回到顶部按钮 */
.back-top-button {
  width: 50px;
  height: 50px;
  background: linear-gradient(135deg, #286a62 0%, #18544e 100%);
  color: white;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24px;
  font-weight: bold;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
  cursor: pointer;
  transition: all 0.3s ease;
}

.back-top-button:hover {
  transform: scale(1.1);
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.4);
}

/* 酒店卡片样式 */
.hotel-card {
  background: linear-gradient(135deg, #eef6f1 0%, #dbece2 100%);
  border: none !important;
}

.hotel-card :deep(.ant-card-head) {
  background: linear-gradient(135deg, #33776d 0%, #205e56 100%);
}

.hotel-title {
  color: white !important;
  font-weight: 600;
}

/* 顶部信息区布局 */
.top-info-section {
  display: flex;
  gap: 20px;
  margin-bottom: 20px;
}

.left-info {
  flex: 0 0 400px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.right-map {
  display: flex;
  min-width: 0;
  flex: 1;
}

.top-info-section :deep(.ant-card) { margin-bottom: 0; }

/* 行程概览卡片 */
.overview-card {
  height: fit-content;
}

.overview-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.info-label {
  font-size: 14px;
  font-weight: 600;
  color: #666;
}

.info-value {
  font-size: 15px;
  color: #333;
  line-height: 1.6;
}

/* 预算卡片 */
.budget-card {
  height: fit-content;
}

.budget-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}

.budget-item {
  text-align: center;
  padding: 12px;
  background: linear-gradient(135deg, #f5f7fa 0%, #ffffff 100%);
  border-radius: 8px;
  border: 1px solid #e8e8e8;
}

.budget-label {
  font-size: 13px;
  color: #666;
  margin-bottom: 8px;
}

.budget-value {
  font-size: 20px;
  font-weight: 700;
  color: #185b55;
}

.budget-total {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
  background: linear-gradient(135deg, #286a62 0%, #18544e 100%);
  border-radius: 8px;
  color: white;
}

.total-label {
  font-size: 16px;
  font-weight: 600;
}

.total-value {
  font-size: 28px;
  font-weight: 700;
}

/* 地图卡片 */
.map-card,
.map-card :deep(.ant-card-body),
.day-map {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}
.map-card :deep(.ant-card-body) { padding: 0; }
.map-card { overflow: hidden; }
.map-viewport {
  position: relative;
  flex: 1 0 clamp(340px, 39vw, 460px);
}
#amap-container,
.map-preview {
  position: absolute;
  inset: 0;
}
.map-preview {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  padding: 16px;
  background: #eaf3ed;
  color: #244a41;
  text-align: center;
}
.map-preview p { margin: 0; }
.map-preview svg { display: block; width: 100%; height: 100%; }
.map-itinerary {
  padding: 18px 20px 20px;
  border-top: 1px solid #dce9e2;
  background: #f7faf8;
}
.map-itinerary h3 { margin: 0 0 12px; color: #214e47; font-size: 16px; }
.map-stops {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr));
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.map-stops li {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 10px;
  border: 1px solid #dce9e2;
  border-radius: 9px;
  background: white;
}
.map-stop-number {
  display: grid;
  flex: 0 0 25px;
  height: 25px;
  place-items: center;
  border-radius: 50%;
  background: #185b55;
  color: white;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.map-stop-copy { min-width: 0; overflow-wrap: anywhere; }
.map-stop-copy strong,
.map-stop-copy span { display: block; }
.map-stop-copy strong { color: #173e37; line-height: 1.65; }
.map-stop-copy span { color: #51665e; font-size: 12px; line-height: 1.5; }
@media (max-width: 820px) {
  .map-viewport { flex-basis: auto; min-height: 280px; aspect-ratio: 16 / 10; }
}
@media (max-width: 480px) {
  .map-itinerary { padding: 14px; }
  .map-stops { grid-template-columns: 1fr; }
}

/* 每日行程卡片 */
.days-card {
  margin-top: 20px;
}

.day-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
}

.day-title {
  font-size: 18px;
  font-weight: 600;
  color: #333;
}

.day-date {
  font-size: 14px;
  color: #999;
}

.day-info {
  margin-bottom: 20px;
  padding: 16px;
  background: linear-gradient(135deg, #f5f7fa 0%, #ffffff 100%);
  border-radius: 8px;
  border: 1px solid #e8e8e8;
}

.info-row {
  display: flex;
  gap: 12px;
  margin-bottom: 8px;
}

.info-row:last-child {
  margin-bottom: 0;
}

.info-row .label {
  font-weight: 600;
  color: #666;
  min-width: 100px;
}

.info-row .value {
  color: #333;
  flex: 1;
}

/* 卡片样式优化 */
:deep(.ant-card) {
  border-radius: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
  margin-bottom: 20px;
  transition: all 0.3s ease;
  animation: fadeInUp 0.6s ease-out;
}

:deep(.ant-card:hover) {
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

:deep(.ant-card-head) {
  background: linear-gradient(135deg, #286a62 0%, #18544e 100%);
  color: white !important;
  border-radius: 12px 12px 0 0;
  font-weight: 600;
}

:deep(.ant-card-head-title) {
  color: white !important;
  font-size: 18px;
}

:deep(.ant-card-head-title span) {
  color: white !important;
}

/* Collapse样式 */
:deep(.ant-collapse) {
  border: none;
  background: transparent;
}

:deep(.ant-collapse-item) {
  margin-bottom: 16px;
  border: 1px solid #e8e8e8;
  border-radius: 12px;
  overflow: hidden;
}

:deep(.ant-collapse-header) {
  background: linear-gradient(135deg, #f5f7fa 0%, #ffffff 100%);
  padding: 16px 20px !important;
  font-weight: 600;
}

:deep(.ant-collapse-content) {
  border-top: 1px solid #e8e8e8;
}

:deep(.ant-collapse-content-box) {
  padding: 20px;
}

/* 统计卡片样式 */
:deep(.ant-statistic-title) {
  font-size: 14px;
  color: #666;
  margin-bottom: 8px;
}

:deep(.ant-statistic-content) {
  font-size: 24px;
  font-weight: 600;
  color: #185b55;
}

/* 景点卡片样式 */
:deep(.ant-list-item) {
  transition: all 0.3s ease;
}

:deep(.ant-list-item:hover) {
  transform: scale(1.02);
}

/* 动画 */
@keyframes fadeInDown {
  from {
    opacity: 0;
    transform: translateY(-20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

/* 响应式设计 */
@media (max-width: 768px) {
  .result-container {
    padding: 20px 10px;
  }

  .page-header {
    flex-direction: column;
    gap: 16px;
  }
}
@media (max-width: 820px) {
  .content-wrapper, .top-info-section { flex-direction: column; }
  .side-nav, .left-info, .right-map { width: 100%; min-width: 0; }
  .side-nav :deep(.ant-affix) { position: static !important; width: auto !important; }
}
@media (prefers-reduced-motion: reduce) {
  .page-header, .main-content :deep(*) { animation-duration: 0s !important; transition-duration: 0s !important; }
}
</style>

