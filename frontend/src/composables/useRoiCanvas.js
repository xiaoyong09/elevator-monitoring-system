const ROI_COLORS = {
  door: '#22c55e',
  mask: '#f59e0b',
  detection: '#a855f7',
  doorway: '#06b6d4',
  floor_display: '#38bdf8',
  motion: '#10b981',
}

const HANDLE_CURSORS = {
  nw: 'nwse-resize',
  se: 'nwse-resize',
  ne: 'nesw-resize',
  sw: 'nesw-resize',
  n: 'ns-resize',
  s: 'ns-resize',
  e: 'ew-resize',
  w: 'ew-resize',
}

function getResizeHandles(rect) {
  const { x, y, width, height } = rect
  const mx = x + width / 2
  const my = y + height / 2
  return [
    { key: 'nw', x, y, cursor: HANDLE_CURSORS.nw },
    { key: 'n', x: mx, y, cursor: HANDLE_CURSORS.n },
    { key: 'ne', x: x + width, y, cursor: HANDLE_CURSORS.ne },
    { key: 'e', x: x + width, y: my, cursor: HANDLE_CURSORS.e },
    { key: 'se', x: x + width, y: y + height, cursor: HANDLE_CURSORS.se },
    { key: 's', x: mx, y: y + height, cursor: HANDLE_CURSORS.s },
    { key: 'sw', x, y: y + height, cursor: HANDLE_CURSORS.sw },
    { key: 'w', x, y: my, cursor: HANDLE_CURSORS.w },
  ]
}

export function createRoiCanvasController({
  canvasRef,
  imageRef,
  roisRef,
  drawingTypeRef,
  getTypeName,
  selectedIdRef = { value: null },
  hoveredIdRef = { value: null },
  hiddenTypesRef = { value: [] },
  onFrameSize = null,
  idFactory = () => `roi_${Date.now()}`,
}) {
  let ctx = null
  let isDrawing = false
  let startX = 0
  let startY = 0
  let interaction = null
  let nativeFrame = { width: 0, height: 0 }

  const getCanvasFrameSize = () => {
    if (nativeFrame.width > 0 && nativeFrame.height > 0) {
      return { width: nativeFrame.width, height: nativeFrame.height }
    }
    const canvas = canvasRef.value
    if (!canvas) {
      return { width: 0, height: 0 }
    }

    return {
      width: Math.round(Number(canvas.width) || 0),
      height: Math.round(Number(canvas.height) || 0),
    }
  }

  const getUiScale = () => {
    const canvas = canvasRef.value
    if (!canvas) {
      return 1
    }
    const rect = typeof canvas.getBoundingClientRect === 'function'
      ? canvas.getBoundingClientRect()
      : null
    if (rect?.width > 0 && canvas.width > 0) {
      return canvas.width / rect.width
    }
    return 1
  }

  const getVisibleRois = () => {
    const hidden = new Set(Array.isArray(hiddenTypesRef?.value) ? hiddenTypesRef.value : [])
    return (roisRef.value || [])
      .map((roi, index) => ({ roi, index }))
      .filter(({ roi }) => !hidden.has(roi.type))
  }

  const scaleRoiToCanvas = (roi) => {
    const canvas = canvasRef.value
    const frame = getCanvasFrameSize()
    const canvasW = Math.round(Number(canvas?.width) || frame.width)
    const canvasH = Math.round(Number(canvas?.height) || frame.height)
    const sourceWidth = Number(roi.frame_width || roi.frameWidth || frame.width || canvasW)
    const sourceHeight = Number(roi.frame_height || roi.frameHeight || frame.height || canvasH)
    const scaleX = sourceWidth > 0 && canvasW > 0 ? canvasW / sourceWidth : 1
    const scaleY = sourceHeight > 0 && canvasH > 0 ? canvasH / sourceHeight : 1

    return {
      x: Number(roi.x || 0) * scaleX,
      y: Number(roi.y || 0) * scaleY,
      width: Number(roi.width || 0) * scaleX,
      height: Number(roi.height || 0) * scaleY,
    }
  }

  const canvasPointToRoiSpace = (point, roi = null) => {
    const canvas = canvasRef.value
    const frame = getCanvasFrameSize()
    const targetW = Number(roi?.frame_width || roi?.frameWidth || frame.width || canvas?.width || 0)
    const targetH = Number(roi?.frame_height || roi?.frameHeight || frame.height || canvas?.height || 0)
    const canvasW = Number(canvas?.width || targetW || 1)
    const canvasH = Number(canvas?.height || targetH || 1)
    const scaleX = targetW > 0 && canvasW > 0 ? targetW / canvasW : 1
    const scaleY = targetH > 0 && canvasH > 0 ? targetH / canvasH : 1
    return {
      x: point.x * scaleX,
      y: point.y * scaleY,
      boundW: targetW,
      boundH: targetH,
    }
  }

  const drawLabelPill = (context, text, rect, color, uiScale, canvasW, canvasH) => {
    const fontSize = Math.max(11, Math.round(12 * uiScale))
    const padX = Math.round(6 * uiScale)
    const padY = Math.round(3 * uiScale)
    context.font = `600 ${fontSize}px "Microsoft YaHei", "Segoe UI", sans-serif`
    const textWidth = typeof context.measureText === 'function'
      ? context.measureText(text).width
      : text.length * fontSize * 0.72
    const pillW = Math.round(textWidth + padX * 2)
    const pillH = Math.round(fontSize + padY * 2)
    const labelX = Math.max(2, Math.min(rect.x, Math.max(2, canvasW - pillW - 2)))
    const preferAbove = rect.y - pillH - 3 >= 2
    const labelY = preferAbove
      ? rect.y - pillH - 3
      : Math.max(2, Math.min(rect.y + 3, Math.max(2, canvasH - pillH - 2)))

    context.fillStyle = 'rgba(15, 23, 42, 0.84)'
    context.fillRect(labelX, labelY, pillW, pillH)
    context.fillStyle = color
    context.fillRect(labelX, labelY, Math.max(3, Math.round(3 * uiScale)), pillH)
    context.fillStyle = '#f8fafc'
    context.fillText(text, labelX + padX + Math.round(2 * uiScale), labelY + fontSize + Math.round(1 * uiScale))
  }

  const drawRois = () => {
    const canvas = canvasRef.value
    if (!canvas) {
      return
    }

    ctx = canvas.getContext('2d')
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    const uiScale = getUiScale()
    const selectedId = selectedIdRef?.value ?? null
    const hoveredId = hoveredIdRef?.value ?? null

    getVisibleRois().forEach(({ roi, index }) => {
      const color = ROI_COLORS[roi.type] || '#22c55e'
      const rect = scaleRoiToCanvas(roi)
      const isSelected = selectedId != null && roi.id === selectedId
      const isHovered = hoveredId != null && roi.id === hoveredId

      ctx.fillStyle = color
      ctx.globalAlpha = isSelected ? 0.18 : isHovered ? 0.14 : roi.type === 'mask' ? 0.09 : 0.07
      ctx.fillRect(rect.x, rect.y, rect.width, rect.height)
      ctx.globalAlpha = 1

      if (typeof ctx.setLineDash === 'function') {
        ctx.setLineDash(roi.type === 'mask' ? [Math.round(6 * uiScale), Math.round(4 * uiScale)] : [])
      }
      ctx.strokeStyle = isSelected ? '#ffffff' : color
      ctx.lineWidth = (isSelected ? 2.5 : isHovered ? 2.2 : 1.75) * uiScale
      ctx.strokeRect(rect.x, rect.y, rect.width, rect.height)
      if (isSelected) {
        ctx.strokeStyle = color
        ctx.lineWidth = 1.5 * uiScale
        ctx.strokeRect(rect.x, rect.y, rect.width, rect.height)
      }
      if (typeof ctx.setLineDash === 'function') {
        ctx.setLineDash([])
      }

      const label = `#${index + 1} ${roi.name || getTypeName(roi.type)}`
      drawLabelPill(ctx, label, rect, color, uiScale, canvas.width, canvas.height)

      if (isSelected) {
        const handleSize = Math.max(6, Math.round(7 * uiScale))
        const half = handleSize / 2
        getResizeHandles(rect).forEach((handle) => {
          ctx.fillStyle = '#ffffff'
          ctx.fillRect(handle.x - half, handle.y - half, handleSize, handleSize)
          ctx.strokeStyle = color
          ctx.lineWidth = 1.5 * uiScale
          ctx.strokeRect(handle.x - half, handle.y - half, handleSize, handleSize)
        })
      }
    })
  }

  const onImageLoad = () => {
    const canvas = canvasRef.value
    const img = imageRef.value
    if (!canvas || !img) {
      return
    }

    const imageRect = typeof img.getBoundingClientRect === 'function'
      ? img.getBoundingClientRect()
      : { left: 0, top: 0, width: img.width, height: img.height }
    const parent = canvas.offsetParent || canvas.parentElement
    const parentRect = parent && typeof parent.getBoundingClientRect === 'function'
      ? parent.getBoundingClientRect()
      : { left: 0, top: 0 }
    const displayWidth = imageRect.width || img.width || img.naturalWidth || 0
    const displayHeight = imageRect.height || img.height || img.naturalHeight || 0
    const offsetLeft = imageRect.left - parentRect.left + (parent?.scrollLeft || 0)
    const offsetTop = imageRect.top - parentRect.top + (parent?.scrollTop || 0)

    const natW = Math.round(Number(img.naturalWidth || img.width || displayWidth || 0))
    const natH = Math.round(Number(img.naturalHeight || img.height || displayHeight || 0))
    nativeFrame = { width: natW, height: natH }
    if (typeof onFrameSize === 'function') {
      onFrameSize({ ...nativeFrame })
    }

    const rawDpr = typeof window !== 'undefined' ? Number(window.devicePixelRatio) : 1
    const dpr = Number.isFinite(rawDpr) && rawDpr > 0 ? Math.min(rawDpr, 2) : 1
    canvas.width = Math.max(natW, Math.round(displayWidth * dpr)) || Math.round(displayWidth)
    canvas.height = Math.max(natH, Math.round(displayHeight * dpr)) || Math.round(displayHeight)
    canvas.style.width = `${displayWidth}px`
    canvas.style.height = `${displayHeight}px`
    canvas.style.left = `${offsetLeft}px`
    canvas.style.top = `${offsetTop}px`
    drawRois()
  }

  const getCanvasPoint = (event) => {
    const canvas = canvasRef.value
    if (!canvas) {
      return { x: 0, y: 0 }
    }

    const rect = canvas.getBoundingClientRect()
    const scaleX = rect.width ? canvas.width / rect.width : 1
    const scaleY = rect.height ? canvas.height / rect.height : 1

    return {
      x: (event.clientX - rect.left) * scaleX,
      y: (event.clientY - rect.top) * scaleY,
    }
  }

  const findHandleHit = (point, uiScale) => {
    const selectedId = selectedIdRef?.value ?? null
    if (selectedId == null) {
      return null
    }
    const found = getVisibleRois().find(({ roi }) => roi.id === selectedId)
    if (!found) {
      return null
    }
    const rect = scaleRoiToCanvas(found.roi)
    const radius = Math.max(7, 8 * uiScale)
    return getResizeHandles(rect).find(
      (handle) => Math.abs(point.x - handle.x) <= radius && Math.abs(point.y - handle.y) <= radius,
    ) || null
  }

  const findRoiHit = (point) => {
    const candidates = getVisibleRois()
      .map(({ roi }) => ({ roi, rect: scaleRoiToCanvas(roi) }))
      .filter(({ rect }) => (
        point.x >= rect.x
        && point.x <= rect.x + rect.width
        && point.y >= rect.y
        && point.y <= rect.y + rect.height
      ))
      .sort((a, b) => (a.rect.width * a.rect.height) - (b.rect.width * b.rect.height))
    return candidates[0]?.roi || null
  }

  const removeRoi = (id) => {
    if (selectedIdRef?.value === id) {
      selectedIdRef.value = null
    }
    if (hoveredIdRef?.value === id) {
      hoveredIdRef.value = null
    }
    roisRef.value = roisRef.value.filter((roi) => roi.id !== id)
    drawRois()
  }

  const handleMouseDown = (event) => {
    const point = getCanvasPoint(event)

    if (!drawingTypeRef.value) {
      const uiScale = getUiScale()
      const handle = findHandleHit(point, uiScale)
      if (handle) {
        const targetRoi = (roisRef.value || []).find((roi) => roi.id === selectedIdRef.value)
        if (targetRoi) {
          interaction = {
            mode: 'resize',
            handle: handle.key,
            roiId: targetRoi.id,
            startPt: canvasPointToRoiSpace(point, targetRoi),
            orig: {
              x: Number(targetRoi.x || 0),
              y: Number(targetRoi.y || 0),
              width: Number(targetRoi.width || 0),
              height: Number(targetRoi.height || 0),
            },
          }
          return
        }
      }

      const hit = findRoiHit(point)
      if (hit) {
        if (selectedIdRef) {
          selectedIdRef.value = hit.id
        }
        interaction = {
          mode: 'move',
          roiId: hit.id,
          startPt: canvasPointToRoiSpace(point, hit),
          orig: {
            x: Number(hit.x || 0),
            y: Number(hit.y || 0),
            width: Number(hit.width || 0),
            height: Number(hit.height || 0),
          },
        }
        drawRois()
        return
      }

      if (selectedIdRef) {
        selectedIdRef.value = null
      }
      interaction = null
      drawRois()
      return
    }

    startX = point.x
    startY = point.y
    isDrawing = true
  }

  const handleMouseMove = (event) => {
    const point = getCanvasPoint(event)
    const canvas = canvasRef.value

    if (interaction) {
      const targetRoi = (roisRef.value || []).find((roi) => roi.id === interaction.roiId)
      if (!targetRoi) {
        interaction = null
        return
      }
      const curPt = canvasPointToRoiSpace(point, targetRoi)
      const dx = curPt.x - interaction.startPt.x
      const dy = curPt.y - interaction.startPt.y
      const maxW = curPt.boundW > 0 ? curPt.boundW : 10000
      const maxH = curPt.boundH > 0 ? curPt.boundH : 10000
      const { orig } = interaction
      const minSize = 10

      if (interaction.mode === 'move') {
        const nextX = Math.max(0, Math.min(maxW - orig.width, orig.x + dx))
        const nextY = Math.max(0, Math.min(maxH - orig.height, orig.y + dy))
        targetRoi.x = Math.round(nextX)
        targetRoi.y = Math.round(nextY)
      } else if (interaction.mode === 'resize') {
        let left = orig.x
        let top = orig.y
        let right = orig.x + orig.width
        let bottom = orig.y + orig.height
        const key = interaction.handle

        if (key.includes('w')) {
          left = Math.max(0, Math.min(right - minSize, orig.x + dx))
        }
        if (key.includes('e')) {
          right = Math.min(maxW, Math.max(left + minSize, orig.x + orig.width + dx))
        }
        if (key.includes('n')) {
          top = Math.max(0, Math.min(bottom - minSize, orig.y + dy))
        }
        if (key.includes('s')) {
          bottom = Math.min(maxH, Math.max(top + minSize, orig.y + orig.height + dy))
        }

        targetRoi.x = Math.round(left)
        targetRoi.y = Math.round(top)
        targetRoi.width = Math.round(right - left)
        targetRoi.height = Math.round(bottom - top)
      }

      drawRois()
      return
    }

    if (!isDrawing) {
      if (canvas?.style && !drawingTypeRef.value) {
        const uiScale = getUiScale()
        const handle = findHandleHit(point, uiScale)
        if (handle) {
          canvas.style.cursor = handle.cursor
          return
        }
        const hit = findRoiHit(point)
        if (hoveredIdRef && hoveredIdRef.value !== (hit?.id ?? null)) {
          hoveredIdRef.value = hit?.id ?? null
          drawRois()
        }
        canvas.style.cursor = hit ? 'move' : 'default'
      } else if (canvas?.style && drawingTypeRef.value) {
        canvas.style.cursor = 'crosshair'
      }
      return
    }

    if (!ctx) {
      return
    }

    drawRois()
    const uiScale = getUiScale()
    ctx.strokeStyle = '#facc15'
    ctx.lineWidth = 2 * uiScale
    ctx.strokeRect(startX, startY, point.x - startX, point.y - startY)
  }

  const handleMouseUp = (event) => {
    if (interaction) {
      interaction = null
      drawRois()
      return
    }

    if (!isDrawing) {
      return
    }

    isDrawing = false
    const point = getCanvasPoint(event)
    const startFrame = canvasPointToRoiSpace({ x: startX, y: startY })
    const endFrame = canvasPointToRoiSpace(point)
    const x = Math.min(startFrame.x, endFrame.x)
    const y = Math.min(startFrame.y, endFrame.y)
    const width = Math.abs(endFrame.x - startFrame.x)
    const height = Math.abs(endFrame.y - startFrame.y)

    if (width > 10 && height > 10) {
      const frame = getCanvasFrameSize()
      const created = {
        id: idFactory(),
        name: getTypeName(drawingTypeRef.value),
        type: drawingTypeRef.value,
        x: Math.round(x),
        y: Math.round(y),
        width: Math.round(width),
        height: Math.round(height),
        frame_width: frame.width || undefined,
        frame_height: frame.height || undefined,
      }
      roisRef.value.push(created)
      if (selectedIdRef) {
        selectedIdRef.value = created.id
      }
    }

    drawingTypeRef.value = null
    drawRois()
  }

  const cancelDrawing = () => {
    drawingTypeRef.value = null
    isDrawing = false
    interaction = null
    drawRois()
  }

  return {
    onImageLoad,
    drawRois,
    removeRoi,
    scaleRoiToCanvas,
    getCanvasPoint,
    handleMouseDown,
    handleMouseMove,
    handleMouseUp,
    cancelDrawing,
  }
}

export function useRoiCanvas(options) {
  return createRoiCanvasController(options)
}
