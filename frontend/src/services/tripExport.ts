import type { Budget, DayPlan, TripPlan } from '@/types'

interface ExportOptions {
  days: DayPlan[]
  singleDay: boolean
  includeLodging: boolean
  includeWalking: boolean
  budget?: Budget | null
  estimatedBudget: boolean
}

type ExportFormat = 'json' | 'txt' | 'md'

function selectTrip(plan: TripPlan, options: ExportOptions) {
  const dates = new Set(options.days.map(day => day.date))
  const days = options.days.map(day => {
    const { accommodation, hotel, hotel_options, walking_legs, saved_meters, ...itinerary } = day
    return {
      ...itinerary,
      ...(options.includeLodging ? { accommodation, hotel, hotel_options } : {}),
      ...(options.includeWalking ? { walking_legs, saved_meters } : {})
    }
  })

  return {
    schema_version: 1,
    scope: options.singleDay ? 'day' : 'trip',
    city: plan.city,
    start_date: options.singleDay ? days[0].date : plan.start_date,
    end_date: options.singleDay ? days[0].date : plan.end_date,
    source: plan.replay ? 'replay' : plan.is_fallback ? 'fallback' : 'planned',
    days,
    weather_info: plan.weather_info.filter(w => dates.has(w.date)),
    ...(options.singleDay ? {} : { overall_suggestions: plan.overall_suggestions }),
    ...(options.budget ? {
      budget: {
        ...options.budget,
        scope: 'trip',
        currency: 'CNY',
        kind: options.budget.ceiling != null ? 'allocation' : options.estimatedBudget ? 'estimate' : 'stored_estimate'
      }
    } : {})
  }
}

const mealLabels = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐', snack: '加餐' }

function readableDocument(trip: ReturnType<typeof selectTrip>, markdown: boolean) {
  const lines: string[] = []
  function clean(value: string) {
    const singleLine = value.replace(/\s+/g, ' ').trim()
    if (!markdown) return singleLine
    return singleLine.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/[\\\[\]_*`~|#]/g, '\\$&')
  }
  function heading(level: number, label: string) {
    if (lines.length) lines.push('')
    lines.push((markdown ? '#'.repeat(level) + ' ' : '') + clean(label))
  }
  function row(...values: (string | undefined | null)[]) {
    const content = values.filter(Boolean).map(value => clean(value!)).join(' · ')
    if (content) lines.push((markdown ? '- ' : '• ') + content)
  }

  heading(1, 'MyAgent · ' + trip.city + '旅行计划')
  lines.push(trip.start_date === trip.end_date ? trip.start_date : trip.start_date + ' 至 ' + trip.end_date)
  if (trip.source === 'replay') lines.push('来源：离线行程样例')
  if (trip.source === 'fallback') lines.push('来源：备用行程，含占位数据')
  if (trip.overall_suggestions?.trim()) {
    heading(2, '出行建议')
    for (const paragraph of trip.overall_suggestions.split(/\r?\n/)) row(paragraph)
  }

  for (const day of trip.days) {
    heading(2, '第 ' + (day.day_index + 1) + ' 天 · ' + day.date)
    row('交通：' + day.transportation, day.description)
    const weather = trip.weather_info.find(w => w.date === day.date)
    if (weather) row('天气：白天 ' + weather.day_weather + ' ' + weather.day_temp + '°C',
      '夜间 ' + weather.night_weather + ' ' + weather.night_temp + '°C',
      '风况 ' + [weather.wind_direction, weather.wind_power].filter(Boolean).join(' '))
    if (day.attractions.length) {
      heading(3, '景点顺序')
      for (const [index, stop] of day.attractions.entries()) {
        row((index + 1) + '. ' + stop.name, stop.address,
          stop.visit_duration ? '建议 ' + stop.visit_duration + ' 分钟' : '', stop.description)
      }
    }
    if (day.walking_legs?.length) {
      heading(3, '步行路段')
      for (const leg of day.walking_legs) {
        row(leg.origin + ' → ' + leg.destination, leg.meters == null ? '距离未知' : leg.meters + ' 米',
          leg.seconds == null ? '' : '约 ' + Math.ceil(leg.seconds / 60) + ' 分钟')
      }
    }
    if (day.hotel || day.hotel_options?.length) {
      heading(3, '住宿')
      const hotels = [...(day.hotel ? [day.hotel] : []), ...(day.hotel_options || [])]
      for (const [index, hotel] of hotels.entries()) {
        row((index === 0 && day.hotel ? '推荐 ' : '备选 ') + hotel.name, hotel.address, hotel.price_range,
          hotel.rating ? '评分 ' + hotel.rating : '', hotel.distance ? '距首站约 ' + hotel.distance : '')
      }
    }
    const meals = [
      ...day.meals.map(meal => ({ meal, label: '推荐' })),
      ...(day.meal_options || []).map(meal => ({ meal, label: '备选' }))
    ]
    if (meals.length) {
      heading(3, '餐饮')
      for (const { meal, label } of meals) {
        row((mealLabels[meal.type] || '餐饮') + label + '：' + meal.name, meal.address,
          meal.reference_cost == null ? '' : '参考人均 ¥' + meal.reference_cost,
          meal.opening_hours, meal.description)
      }
    }
  }

  if (trip.budget) {
    const b = trip.budget
    heading(2, b.kind === 'allocation' ? '全程预算预留' : '全程预算估算')
    row('门票 ¥' + b.total_attractions, '住宿 ¥' + b.total_hotels, '餐饮 ¥' + b.total_meals, '交通 ¥' + b.total_transportation)
    row('合计 ¥' + b.total, b.ceiling != null ? '上限 ¥' + b.ceiling : '',
      b.ceiling != null ? '未分配 ¥' + (b.ceiling - b.total) : '')
    row('金额为预留或估算，请以实际报价为准。')
  }

  return lines.join('\n') + '\n'
}

export function serializeTrip(plan: TripPlan, options: ExportOptions, format: ExportFormat) {
  const trip = selectTrip(plan, options)
  if (format === 'json') return JSON.stringify(trip, null, 2) + '\n'
  return readableDocument(trip, format === 'md')
}

export function downloadTripFile(content: string, filename: string, mime: string) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
