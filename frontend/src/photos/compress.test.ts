import { afterEach, expect, test, vi } from 'vitest'
import { compressImage, fitSize, MAX_SIDE } from './compress.ts'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('long side shrinks to 1600 px keeping proportions', () => {
  expect(fitSize(4000, 3000)).toEqual({ width: MAX_SIDE, height: 1200 })
  expect(fitSize(3000, 4000)).toEqual({ width: 1200, height: MAX_SIDE })
})

test('small photo keeps its size', () => {
  expect(fitSize(800, 600)).toEqual({ width: 800, height: 600 })
})

test('photo is redrawn and saved as JPEG', async () => {
  const close = vi.fn()
  vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 4000, height: 3000, close }))
  const drawImage = vi.fn()
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    drawImage,
  } as unknown as CanvasRenderingContext2D)
  const toBlob = vi
    .spyOn(HTMLCanvasElement.prototype, 'toBlob')
    .mockImplementation((callback, type) => callback(new Blob(['x'], { type })))

  const blob = await compressImage(new Blob(['raw'], { type: 'image/heic' }))

  expect(blob.type).toBe('image/jpeg')
  expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, 1600, 1200)
  expect(toBlob.mock.calls[0][1]).toBe('image/jpeg')
  expect(close).toHaveBeenCalled()
})
