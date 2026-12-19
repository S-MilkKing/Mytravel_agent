<template>
  <div class="home-container">
    <LandscapeHero />
    <nav class="recent"><a-button v-if="recent" @click="restore">打开上次行程</a-button><a-button @click="replay">离线示例</a-button></nav>

    <a-card class="form-card" :bordered="false">
      <a-form
        :model="formData"
        layout="vertical"
        @finish="handleSubmit"
      >
        <!-- 第一步:目的地和日期 -->
        <div class="form-section">
          <div class="section-header">
            <h2>目的地与日期</h2>
          </div>

          <a-row :gutter="24">
            <a-col :xs="24" :sm="12" :lg="8">
              <a-form-item name="city" :rules="[{ required: true, message: '请输入目的地城市' }]">
                <template #label>
                  <span class="form-label">目的地城市</span>
                </template>
                <a-input
                  v-model:value="formData.city"
                  placeholder="例如: 北京"
                  size="large"
                  class="custom-input"
                >
                </a-input>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12" :lg="6">
              <a-form-item name="start_date" :rules="[{ required: true, message: '请选择开始日期' }]">
                <template #label>
                  <span class="form-label">开始日期</span>
                </template>
                <a-date-picker
                  v-model:value="formData.start_date"
                  style="width: 100%"
                  size="large"
                  class="custom-input"
                  placeholder="选择日期"
                />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12" :lg="6">
              <a-form-item name="end_date" :rules="[{ required: true, message: '请选择结束日期' }]">
                <template #label>
                  <span class="form-label">结束日期</span>
                </template>
                <a-date-picker
                  v-model:value="formData.end_date"
                  style="width: 100%"
                  size="large"
                  class="custom-input"
                  placeholder="选择日期"
                />
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12" :lg="4">
              <a-form-item>
                <template #label>
                  <span class="form-label">旅行天数</span>
                </template>
                <div class="days-display-compact">
                  <span class="days-value">{{ formData.travel_days }}</span>
                  <span class="days-unit">天</span>
                </div>
              </a-form-item>
            </a-col>
          </a-row>
        </div>

        <!-- 第二步:偏好设置 -->
        <div class="form-section">
          <div class="section-header">
            <h2>偏好设置</h2>
          </div>

          <a-row :gutter="24">
            <a-col :xs="24" :sm="12" :lg="8">
              <a-form-item name="transportation">
                <template #label>
                  <span class="form-label">交通方式</span>
                </template>
                <a-select v-model:value="formData.transportation" size="large" class="custom-select">
                  <a-select-option value="公共交通">公共交通</a-select-option>
                  <a-select-option value="自驾">自驾</a-select-option>
                  <a-select-option value="步行">步行</a-select-option>
                  <a-select-option value="混合">混合</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12" :lg="8">
              <a-form-item name="accommodation">
                <template #label>
                  <span class="form-label">住宿偏好</span>
                </template>
                <a-select v-model:value="formData.accommodation" size="large" class="custom-select">
                  <a-select-option value="经济型酒店">经济型酒店</a-select-option>
                  <a-select-option value="舒适型酒店">舒适型酒店</a-select-option>
                  <a-select-option value="豪华酒店">豪华酒店</a-select-option>
                  <a-select-option value="民宿">民宿</a-select-option>
                </a-select>
                <a-checkbox v-model:checked="formData.include_final_night" style="display:block; margin-top:8px">
                  {{ formData.travel_days === 1 ? '当天需要住宿' : '行程最后一晚也需要住宿' }}
                </a-checkbox>
              </a-form-item>
            </a-col>
            <a-col :xs="24" :sm="12" :lg="8">
              <a-form-item name="preferences">
                <template #label>
                  <span class="form-label">旅行偏好</span>
                </template>
                <div class="preference-tags">
                  <a-checkbox-group v-model:value="formData.preferences" class="custom-checkbox-group">
                    <a-checkbox value="历史文化" class="preference-tag">历史文化</a-checkbox>
                    <a-checkbox value="自然风光" class="preference-tag">自然风光</a-checkbox>
                    <a-checkbox value="美食" class="preference-tag">美食</a-checkbox>
                    <a-checkbox value="购物" class="preference-tag">购物</a-checkbox>
                    <a-checkbox value="艺术" class="preference-tag">艺术</a-checkbox>
                    <a-checkbox value="休闲" class="preference-tag">休闲</a-checkbox>
                  </a-checkbox-group>
                </div>
              </a-form-item>
            </a-col>
          </a-row>
        </div>

        <div class="form-section">
          <div class="section-header"><h2>全程预算</h2></div>
          <a-checkbox v-model:checked="budgetEnabled">限制预算</a-checkbox>
          <div v-if="budgetEnabled" class="budget-inputs">
            <p>填写全体旅客的全程金额。各项按自行核对的费用填写，单位为元。</p>
            <label v-for="field in budgetFields" :key="field.key">
              {{ field.label }}
              <a-input-number v-model:value="limits[field.key]" :min="field.key === 'ceiling' ? 1 : 0"
                :max="1000000" :precision="0" :aria-label="field.label" placeholder="元" />
            </label>
          </div>
        </div>
        <!-- 第三步:额外要求 -->
        <div class="form-section">
          <div class="section-header">
            <h2>额外要求</h2>
          </div>

          <a-form-item name="free_text_input">
            <a-textarea
              v-model:value="formData.free_text_input"
              placeholder="请输入您的额外要求,例如:想去看升旗、需要无障碍设施、对海鲜过敏等..."
              :rows="3"
              size="large"
              class="custom-textarea"
            />
          </a-form-item>
        </div>

        <!-- 提交按钮 -->
        <a-form-item>
          <a-button
            type="primary"
            html-type="submit"
            :loading="loading"
            size="large"
            block
            class="submit-button"
          >
            <template v-if="!loading">
              
              <span>开始规划我的旅行</span>
            </template>
            <template v-else>
              <span>正在生成中...</span>
            </template>
          </a-button>
        </a-form-item>

        <!-- 加载进度条 -->
        <a-form-item v-if="loading">
          <div class="loading-container">
            <p class="loading-status">
              {{ loadingStatus }}
            </p>
          </div>
        </a-form-item>
      </a-form>
    </a-card>
  </div>
</template>

<script setup lang="ts">
import LandscapeHero from '@/components/trip/LandscapeHero.vue'
import { ref, reactive, watch } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import { streamPlan } from '@/services/verified'
import { loadRecentPlan, restoreRecentPlan, savePlan } from '@/services/tripStorage'
import type { TripFormData } from '@/types'
import type { Dayjs } from 'dayjs'

const router = useRouter()
const loading = ref(false)
const recent = loadRecentPlan()
function restore() {
  if (recent) restoreRecentPlan(recent)
  router.push('/result')
}
async function replay() {
  try {
    const response = await fetch(import.meta.env.BASE_URL + 'demo-trip.json')
    const plan = await response.json()
    savePlan({ ...plan, replay: true })
    router.push('/result')
  } catch { message.error('离线示例加载失败') }
}
const loadingStatus = ref('')

type TripFormState = Omit<TripFormData, 'start_date' | 'end_date'> & {
  start_date: Dayjs | null
  end_date: Dayjs | null
}

const budgetEnabled = ref(false)
const budgetFields = [
  { key: 'ceiling', label: '总额上限' }, { key: 'attractions', label: '门票预留' },
  { key: 'hotels', label: '住宿预留' }, { key: 'meals', label: '餐饮预留' },
  { key: 'transportation', label: '交通预留' }
] as const
type BudgetKey = (typeof budgetFields)[number]['key']
const limits = reactive<Record<BudgetKey, number | null>>({
  ceiling: null, attractions: null, hotels: null, meals: null, transportation: null
})
const formData = reactive<TripFormState>({
  city: '',
  start_date: null,
  end_date: null,
  travel_days: 1,
  transportation: '公共交通',
  accommodation: '经济型酒店',
  include_final_night: false,
  preferences: [],
  free_text_input: ''
})

// 监听日期变化,自动计算旅行天数
watch([() => formData.start_date, () => formData.end_date], ([start, end]) => {
  if (start && end) {
    const days = end.diff(start, 'day') + 1
    if (days > 0 && days <= 30) {
      formData.travel_days = days
    } else if (days > 30) {
      message.warning('旅行天数不能超过30天')
      formData.end_date = null
    } else {
      message.warning('结束日期不能早于开始日期')
      formData.end_date = null
    }
  }
})

const handleSubmit = async () => {
  if (!formData.start_date || !formData.end_date) {
    message.error('请选择日期')
    return
  }

  loading.value = true
  loadingStatus.value = '正在查询景点、住宿、餐饮和天气…'
  try {
    const requestData: TripFormData = {
      city: formData.city,
      start_date: formData.start_date.format('YYYY-MM-DD'),
      end_date: formData.end_date.format('YYYY-MM-DD'),
      travel_days: formData.travel_days,
      transportation: formData.transportation,
      accommodation: formData.accommodation,
      include_final_night: formData.include_final_night,
      preferences: formData.preferences,
      free_text_input: formData.free_text_input
    }

    if (budgetEnabled.value) {
      const { ceiling, attractions, hotels, meals, transportation } = limits
      if (ceiling == null || attractions == null || hotels == null || meals == null || transportation == null) {
        message.error('请填写总额上限和四项预留金额')
        return
      }
      requestData.budget_limits = { ceiling, attractions, hotels, meals, transportation }
    }
    const completed = new Set<string>()
    const plan = await streamPlan(requestData, stage => {
      const match = /^(游览|住宿|餐饮|天气)子 Agent 已返回$/.exec(stage)
      if (match) completed.add(match[1])
      loadingStatus.value = match ? `已返回（${completed.size}/4） · ${[...completed].join('、')}` : stage
    })
    savePlan(plan)
    await router.push('/result')
  } catch (error: any) {
    message.error(error.message || '生成失败，请重试')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.budget-inputs { display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin:12px 0 20px; }
.budget-inputs p { flex-basis:100%; margin:0; }
.budget-inputs label { display:grid; gap:4px; }

.recent {display:flex;gap:10px;justify-content:flex-end;margin:12px 0 48px}
.home-container { max-width: 1192px; padding: 24px 24px 64px; margin: auto; }
.form-card { position: relative; margin: -32px clamp(12px,3vw,44px) 0; border: 1px solid #dae4df; border-radius: 16px; box-shadow: 0 15px 40px #1837370c; }
.form-card :deep(.ant-card-body) { padding: clamp(20px,4vw,48px); }
.form-section + .form-section { padding-top: 24px; border-top: 1px solid #e3ebe7; }
h2 { margin: 0 0 18px; color: #214641; font-size: 20px; letter-spacing: .03em; }
.form-label { color: #405852; font-weight: 500; }
.days-display-compact { display: flex; align-items: baseline; gap: 5px; padding: 4px 12px; background: #edf5f0; color: #245b50; border-radius: 8px; }
.days-value { font-size: 22px; font-weight: 650; }
.custom-checkbox-group { gap: 8px 12px; }
.preference-tag { margin-inline-start: 0; }
.submit-button { min-height: 46px; font-weight: 600; }
form > :last-child { margin-bottom: 0; }
.loading-status { text-align: center; color: #45615a; }
@media (max-width: 640px) {
  .home-container { padding: 12px 10px 32px; }
  .form-card { margin: -20px 5px 0; }
}
</style>
