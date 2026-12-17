import { describe, expect, it, vi } from 'vitest'
import { createRoiCanvasController } from './useRoiCanvas'

function makeCanvas() {
  return {
    width: 200,
    height: 100,
    style: {},
    getBoundingClientRect: () => ({ left: 10, top: 20, width: 100, height: 50 }),
    getContext: vi.fn(() => ({
      clearRect: vi.fn(),
      strokeRect: vi.fn(),
      fillRect: vi.fn(),
      fillText: vi.fn(),
    })),
  }
}

describe('createRoiCanvasController', () => {
  it('converts pointer coordinates into canvas coordinates', () => {
    const controller = createRoiCanvasController({
      canvasRef: { value: makeCanvas() },
      imageRef: { value: null },
      roisRef: { value: [] },
      drawingTypeRef: { value: null },
      getTypeName: (type) => type,
    })

    expect(controller.getCanvasPoint({ clientX: 60, clientY: 45 })).toEqual({ x: 100, y: 50 })
  })

  it('adds a roi after a valid drag', () => {
    const roisRef = { value: [] }
    const drawingTypeRef = { value: 'door' }
    const controller = createRoiCanvasController({
      canvasRef: { value: makeCanvas() },
      imageRef: { value: null },
      roisRef,
      drawingTypeRef,
      getTypeName: () => '门缝检测区',
      idFactory: () => 'roi-test',
    })

    controller.handleMouseDown({ clientX: 20, clientY: 30 })
    controller.handleMouseUp({ clientX: 70, clientY: 55 })

    expect(roisRef.value).toEqual([
      {
        id: 'roi-test',
        name: '门缝检测区',
        type: 'door',
        x: 20,
        y: 20,
        width: 100,
        height: 50,
        frame_width: 200,
        frame_height: 100,
      },
    ])
    expect(drawingTypeRef.value).toBe(null)
  })

  it('draws saved rois against the current image size when frame metadata differs', () => {
    const context = {
      clearRect: vi.fn(),
      strokeRect: vi.fn(),
      fillRect: vi.fn(),
      fillText: vi.fn(),
    }
    const canvas = {
      ...makeCanvas(),
      width: 1920,
      height: 1080,
      getContext: vi.fn(() => context),
    }
    const controller = createRoiCanvasController({
      canvasRef: { value: canvas },
      imageRef: { value: null },
      roisRef: {
        value: [
          {
            id: 'roi-1',
            name: '门缝检测区',
            type: 'door',
            x: 100,
            y: 50,
            width: 200,
            height: 100,
            frame_width: 960,
            frame_height: 540,
          },
        ],
      },
      drawingTypeRef: { value: null },
      getTypeName: (type) => type,
    })

    controller.drawRois()

    expect(context.strokeRect).toHaveBeenCalledWith(200, 100, 400, 200)
    expect(context.fillRect).toHaveBeenCalledWith(200, 100, 400, 200)
  })

  it('aligns the canvas over a centered displayed image', () => {
    const canvas = makeCanvas()
    const parent = {
      scrollLeft: 0,
      scrollTop: 0,
      getBoundingClientRect: () => ({ left: 10, top: 20, width: 520, height: 360 }),
    }
    canvas.offsetParent = parent
    const image = {
      naturalWidth: 640,
      naturalHeight: 480,
      width: 320,
      height: 240,
      getBoundingClientRect: () => ({ left: 110, top: 70, width: 320, height: 240 }),
    }
    const controller = createRoiCanvasController({
      canvasRef: { value: canvas },
      imageRef: { value: image },
      roisRef: { value: [] },
      drawingTypeRef: { value: null },
      getTypeName: (type) => type,
    })

    controller.onImageLoad()

    expect(canvas.width).toBe(640)
    expect(canvas.height).toBe(480)
    expect(canvas.style.width).toBe('320px')
    expect(canvas.style.height).toBe('240px')
    expect(canvas.style.left).toBe('100px')
    expect(canvas.style.top).toBe('50px')
  })

  it('upscales canvas backing resolution for low-res video displayed larger', () => {
    const canvas = makeCanvas()
    const image = {
      naturalWidth: 352,
      naturalHeight: 288,
      width: 704,
      height: 576,
      getBoundingClientRect: () => ({ left: 0, top: 0, width: 704, height: 576 }),
    }
    const controller = createRoiCanvasController({
      canvasRef: { value: canvas },
      imageRef: { value: image },
      roisRef: { value: [] },
      drawingTypeRef: { value: null },
      getTypeName: (type) => type,
    })

    controller.onImageLoad()

    expect(canvas.width).toBeGreaterThanOrEqual(704)
    expect(canvas.height).toBeGreaterThanOrEqual(576)
  })

  it('selects and drags an existing roi to move it when not drawing', () => {
    const roisRef = {
      value: [
        { id: 'roi-1', name: '门缝检测区', type: 'door', x: 20, y: 20, width: 60, height: 40 },
      ],
    }
    const selectedIdRef = { value: null }
    const controller = createRoiCanvasController({
      canvasRef: { value: makeCanvas() },
      imageRef: { value: null },
      roisRef,
      drawingTypeRef: { value: null },
      selectedIdRef,
      getTypeName: (type) => type,
    })

    // Click at canvas (40, 40) -> client (30, 40)
    controller.handleMouseDown({ clientX: 30, clientY: 40 })
    expect(selectedIdRef.value).toBe('roi-1')

    // Drag by +10 CSS px X (+20 canvas X), +5 CSS px Y (+10 canvas Y)
    controller.handleMouseMove({ clientX: 40, clientY: 45 })
    controller.handleMouseUp({ clientX: 40, clientY: 45 })

    expect(roisRef.value[0].x).toBe(40)
    expect(roisRef.value[0].y).toBe(30)
  })

  it('resizes a selected roi via its southeast corner handle', () => {
    const roisRef = {
      value: [
        { id: 'roi-1', name: '门槛区', type: 'doorway', x: 20, y: 20, width: 60, height: 40 },
      ],
    }
    const selectedIdRef = { value: 'roi-1' }
    const controller = createRoiCanvasController({
      canvasRef: { value: makeCanvas() },
      imageRef: { value: null },
      roisRef,
      drawingTypeRef: { value: null },
      selectedIdRef,
      getTypeName: (type) => type,
    })

    // Southeast corner is at canvas (80, 60) -> client (50, 50)
    controller.handleMouseDown({ clientX: 50, clientY: 50 })
    controller.handleMouseMove({ clientX: 60, clientY: 55 })
    controller.handleMouseUp({ clientX: 60, clientY: 55 })

    expect(roisRef.value[0].width).toBe(80)
    expect(roisRef.value[0].height).toBe(50)
  })
})
