import type { TripPlan } from '@/types'

const sessionKey = 'tripPlan'
const recentKey = 'myagent.lastPlan'

export function loadRecentPlan() {
  return localStorage.getItem(recentKey)
}

export function loadPlan() {
  return sessionStorage.getItem(sessionKey) || loadRecentPlan()
}

export function restoreRecentPlan(data: string) {
  sessionStorage.setItem(sessionKey, data)
}

export function savePlan(plan: TripPlan) {
  const data = JSON.stringify(plan)
  sessionStorage.setItem(sessionKey, data)
  if (!plan.replay) localStorage.setItem(recentKey, data)
}
