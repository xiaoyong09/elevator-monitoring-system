import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

describe('lifecycle navigation entry', () => {
  it('adds lifecycle management as an independent sidebar entry', () => {
    const source = readFileSync(resolve(__dirname, '../src/App.vue'), 'utf8')

    expect(source).toContain("path: '/lifecycle'")
    expect(source).toContain("label: '生命周期'")
    expect(source).toContain('icon: CalendarClock')
  })

  it('keeps related alarms and work orders scoped to the selected elevator', () => {
    const source = readFileSync(resolve(__dirname, '../src/views/LifecycleManagement.vue'), 'utf8')

    expect(source).toContain('@click="goRelatedAlarms"')
    expect(source).toContain('@click="goRelatedWorkOrders"')
    expect(source).toContain("path: '/alarms'")
    expect(source).toContain("path: '/work-orders'")
    expect(source).toContain('elevator_id: selectedElevatorId.value')
  })

  it('opens lifecycle detail from an elevator route query', () => {
    const source = readFileSync(resolve(__dirname, '../src/views/LifecycleManagement.vue'), 'utf8')

    expect(source).toContain('useRoute')
    expect(source).toContain('route.query.elevator_id')
    expect(source).toContain('syncRouteElevatorDetail')
    expect(source).toContain('openDetailByElevator(routeElevatorId)')
  })

  it('adds reverse lifecycle jumps from alarm and work-order details', () => {
    const alarmSource = readFileSync(resolve(__dirname, '../src/views/AlarmList.vue'), 'utf8')
    const workOrderSource = readFileSync(resolve(__dirname, '../src/views/WorkOrderList.vue'), 'utf8')

    expect(alarmSource).toContain('goLifecycleForAlarm')
    expect(alarmSource).toContain("path: '/lifecycle'")
    expect(workOrderSource).toContain('goLifecycleForWorkOrder')
    expect(workOrderSource).toContain("path: '/lifecycle'")
  })
})
