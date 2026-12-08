import { API_BASE_URL } from './api'
import type { TripFormData, TripPlan } from '@/types'

export async function streamPlan(request: TripFormData, progress: (stage: string) => void): Promise<TripPlan> {
  const response = await fetch(API_BASE_URL + '/api/trip/verified', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request)
  })
  if (!response.ok || !response.body) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '无法启动规划，请检查表单和后端连接')
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const {done, value} = await reader.read()
      if (done) break
      buffer += value
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        const event = JSON.parse(line)
        if (event.error) throw new Error(event.error)
        if (event.stage) progress(event.stage)
        if (event.plan) return event.plan
      }
    }
    throw new Error('连接提前结束，请重试')
  } finally {
    await reader.cancel()
  }
}
