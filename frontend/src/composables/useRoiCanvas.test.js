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
})
