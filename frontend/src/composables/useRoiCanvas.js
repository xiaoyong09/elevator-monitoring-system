export function createRoiCanvasController({
  canvasRef,
  imageRef,
  roisRef,
  drawingTypeRef,
  getTypeName,
  idFactory = () => `roi_${Date.now()}`,
}) {
  let ctx = null
  let isDrawing = false
  let startX = 0
  let startY = 0

  const getCanvasFrameSize = () => {
    const canvas = canvasRef.value
    if (!canvas) {
      return { width: 0, height: 0 }
    }

    return {
      width: Math.round(Number(canvas.width) || 0),
      height: Math.round(Number(canvas.height) || 0),
    }
  }

  const scaleRoiToCanvas = (roi) => {
    const frame = getCanvasFrameSize()
    const sourceWidth = Number(roi.frame_width || roi.frameWidth || frame.width)
    const sourceHeight = Number(roi.frame_height || roi.frameHeight || frame.height)
    const scaleX = sourceWidth > 0 && frame.width > 0 ? frame.width / sourceWidth : 1
    const scaleY = sourceHeight > 0 && frame.height > 0 ? frame.height / sourceHeight : 1

    return {
      x: Number(roi.x || 0) * scaleX,
      y: Number(roi.y || 0) * scaleY,
      width: Number(roi.width || 0) * scaleX,
      height: Number(roi.height || 0) * scaleY,
    }
  }

  const drawRois = () => {
    const canvas = canvasRef.value
    if (!canvas) {
      return
    }

    ctx = canvas.getContext('2d')
    ctx.clearRect(0, 0, canvas.width, canvas.height)

    const colors = {
      door: '#00ff00',
      mask: '#808080',
      detection: '#ff00ff',
      doorway: '#ff7a00',
      floor_display: '#00d4ff',
      motion: '#00d799',
    }

    roisRef.value.forEach((roi) => {
      const color = colors[roi.type] || '#00ff00'
      const rect = scaleRoiToCanvas(roi)
      ctx.strokeStyle = color
      ctx.lineWidth = 2
      ctx.strokeRect(rect.x, rect.y, rect.width, rect.height)

      ctx.fillStyle = color
      ctx.globalAlpha = 0.25
      ctx.fillRect(rect.x, rect.y, rect.width, rect.height)
      ctx.globalAlpha = 1

      ctx.fillStyle = '#ffffff'
      ctx.font = '14px Arial'
      ctx.fillText(roi.name, rect.x, Math.max(rect.y - 6, 14))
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

    canvas.width = img.naturalWidth || img.width || Math.round(displayWidth)
    canvas.height = img.naturalHeight || img.height || Math.round(displayHeight)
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

  const removeRoi = (id) => {
    roisRef.value = roisRef.value.filter((roi) => roi.id !== id)
    drawRois()
  }

  const handleMouseDown = (event) => {
    if (!drawingTypeRef.value) {
      return
    }

    const point = getCanvasPoint(event)
    startX = point.x
    startY = point.y
    isDrawing = true
  }

  const handleMouseMove = (event) => {
    if (!isDrawing || !ctx) {
      return
    }

    const point = getCanvasPoint(event)
    drawRois()
    ctx.strokeStyle = '#ffff00'
    ctx.lineWidth = 2
    ctx.strokeRect(startX, startY, point.x - startX, point.y - startY)
  }

  const handleMouseUp = (event) => {
    if (!isDrawing) {
      return
    }

    isDrawing = false
    const point = getCanvasPoint(event)
    const x = Math.min(startX, point.x)
    const y = Math.min(startY, point.y)
    const width = Math.abs(point.x - startX)
    const height = Math.abs(point.y - startY)

    if (width > 10 && height > 10) {
      const frame = getCanvasFrameSize()
      roisRef.value.push({
        id: idFactory(),
        name: getTypeName(drawingTypeRef.value),
        type: drawingTypeRef.value,
        x: Math.round(x),
        y: Math.round(y),
        width: Math.round(width),
        height: Math.round(height),
        frame_width: frame.width || undefined,
        frame_height: frame.height || undefined,
      })
    }

    drawingTypeRef.value = null
    drawRois()
  }

  const cancelDrawing = () => {
    drawingTypeRef.value = null
    isDrawing = false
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
