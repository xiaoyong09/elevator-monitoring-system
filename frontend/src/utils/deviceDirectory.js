const STATUS_LABELS = {
  alarm: '告警',
  online: '在线',
  offline: '离线',
  missing: '待接入',
}

export const DEVICE_DIRECTORY_FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'alarm', label: STATUS_LABELS.alarm },
  { key: 'online', label: STATUS_LABELS.online },
  { key: 'offline', label: STATUS_LABELS.offline },
  { key: 'missing', label: STATUS_LABELS.missing },
]

function normalizeText(value = '') {
  return String(value ?? '').trim()
}

function normalizeSearchText(value = '') {
  return normalizeText(value).toLowerCase()
}

function firstPresent(values = []) {
  return values.map(normalizeText).find(Boolean) || ''
}

function parseDirectoryPart(text = '', pattern) {
  const match = normalizeText(text).match(pattern)
  return match ? `${match[1]}${match[2] || ''}`.replace(/\s+/g, '') : ''
}

export function inferDeviceBuilding(elevator = {}) {
  const direct = firstPresent([
    elevator.building,
    elevator.building_name,
    elevator.buildingName,
  ])
  if (direct) {
    return direct
  }

  const source = [
    elevator.name,
    elevator.location,
    elevator.floor,
  ].filter(Boolean).join(' ')
  return parseDirectoryPart(source, /([A-Za-z0-9一二三四五六七八九十百]+)\s*(栋|幢|楼|座)/i) || '未分楼栋'
}

export function inferDeviceUnit(elevator = {}) {
  const direct = firstPresent([
    elevator.unit,
    elevator.unit_name,
    elevator.unitName,
    elevator.entrance,
  ])
  if (direct) {
    return direct
  }

  const source = [
    elevator.name,
    elevator.location,
    elevator.building,
  ].filter(Boolean).join(' ')
  return parseDirectoryPart(source, /([A-Za-z0-9一二三四五六七八九十百]+)\s*(单元)/i) || '未分单元'
}

export function buildOpenAlarmIdSet(alarms = []) {
  return new Set(
    alarms
      .filter((alarm) => ['pending', 'handling'].includes(alarm?.status))
      .map((alarm) => normalizeText(alarm?.elevator_id))
      .filter(Boolean),
  )
}

export function getDeviceDirectoryStatus(elevator = {}, openAlarmIds = new Set()) {
  const id = normalizeText(elevator.id)
  if (id && openAlarmIds.has(id)) {
    return 'alarm'
  }
  if (elevator.is_online || elevator.isOnline) {
    return 'online'
  }
  if (!(elevator.rtsp_url || elevator.rtspUrl)) {
    return 'missing'
  }
  return 'offline'
}

function compareDirectoryLabel(left, right) {
  return normalizeText(left).localeCompare(normalizeText(right), 'zh-CN', {
    numeric: true,
    sensitivity: 'base',
  })
}

function buildSearchText(elevator, buildingLabel, unitLabel, statusLabel) {
  return [
    elevator.id,
    elevator.name,
    elevator.location,
    elevator.building,
    elevator.floor,
    elevator.camera_ip,
    elevator.camera_vendor,
    elevator.camera_model,
    buildingLabel,
    unitLabel,
    statusLabel,
  ].map(normalizeSearchText).join(' ')
}

function createStats() {
  return {
    all: 0,
    alarm: 0,
    online: 0,
    offline: 0,
    missing: 0,
  }
}

function summarizeDevices(devices = []) {
  const stats = createStats()
  let onlineCount = 0
  devices.forEach((item) => {
    stats.all += 1
    if (item.is_online || item.isOnline) {
      onlineCount += 1
    }
    stats[item.directoryStatus] += 1
  })
  return {
    total: stats.all,
    onlineCount,
    alarmCount: stats.alarm,
    offlineCount: stats.offline,
    missingCount: stats.missing,
  }
}

export function buildDeviceDirectory({
  elevators = [],
  alarms = [],
  keyword = '',
  statusFilter = 'all',
} = {}) {
  const openAlarmIds = buildOpenAlarmIdSet(alarms)
  const counts = createStats()
  const normalizedKeyword = normalizeSearchText(keyword)
  const normalizedFilter = normalizeText(statusFilter) || 'all'
  const buildingMap = new Map()
  let matched = 0

  elevators.forEach((elevator) => {
    const directoryStatus = getDeviceDirectoryStatus(elevator, openAlarmIds)
    const statusLabel = STATUS_LABELS[directoryStatus]
    const buildingLabel = inferDeviceBuilding(elevator)
    const unitLabel = inferDeviceUnit(elevator)

    counts.all += 1
    counts[directoryStatus] += 1

    if (normalizedFilter !== 'all' && directoryStatus !== normalizedFilter) {
      return
    }

    const searchText = buildSearchText(elevator, buildingLabel, unitLabel, statusLabel)
    if (normalizedKeyword && !searchText.includes(normalizedKeyword)) {
      return
    }

    matched += 1

    const buildingKey = `building:${buildingLabel}`
    const unitKey = `${buildingKey}:unit:${unitLabel}`

    if (!buildingMap.has(buildingKey)) {
      buildingMap.set(buildingKey, {
        key: buildingKey,
        label: buildingLabel,
        units: new Map(),
      })
    }

    const building = buildingMap.get(buildingKey)
    if (!building.units.has(unitKey)) {
      building.units.set(unitKey, {
        key: unitKey,
        label: unitLabel,
        devices: [],
      })
    }

    building.units.get(unitKey).devices.push({
      ...elevator,
      directoryStatus,
      directoryStatusLabel: statusLabel,
      directoryBuildingLabel: buildingLabel,
      directoryUnitLabel: unitLabel,
    })
  })

  const groups = Array.from(buildingMap.values())
    .map((building) => {
      const units = Array.from(building.units.values())
        .map((unit) => ({
          ...unit,
          devices: unit.devices.sort((left, right) => (
            compareDirectoryLabel(left.name || left.id, right.name || right.id)
          )),
          ...summarizeDevices(unit.devices),
        }))
        .sort((left, right) => compareDirectoryLabel(left.label, right.label))

      const allDevices = units.flatMap((unit) => unit.devices)
      return {
        key: building.key,
        label: building.label,
        units,
        ...summarizeDevices(allDevices),
      }
    })
    .sort((left, right) => compareDirectoryLabel(left.label, right.label))

  return {
    groups,
    counts,
    matched,
    total: counts.all,
  }
}
