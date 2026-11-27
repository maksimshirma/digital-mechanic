// Фото с телефона весят 3–10 МБ: уменьшаем до 1600 px по длинной стороне, JPEG
export const MAX_SIDE = 1600
const QUALITY = 0.85

export function fitSize(width: number, height: number, max = MAX_SIDE): { width: number; height: number } {
  const scale = Math.min(1, max / Math.max(width, height))
  return { width: Math.round(width * scale), height: Math.round(height * scale) }
}

async function draw(file: Blob): Promise<HTMLCanvasElement> {
  const bitmap = await createImageBitmap(file)
  const size = fitSize(bitmap.width, bitmap.height)
  const canvas = document.createElement('canvas')
  canvas.width = size.width
  canvas.height = size.height
  canvas.getContext('2d')!.drawImage(bitmap, 0, 0, size.width, size.height)
  bitmap.close()
  return canvas
}

export async function compressImage(file: Blob): Promise<Blob> {
  const canvas = await draw(file)
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('jpeg'))),
      'image/jpeg',
      QUALITY,
    )
  })
}

export async function compressToDataUrl(file: Blob): Promise<string> {
  const canvas = await draw(file)
  return canvas.toDataURL('image/jpeg', QUALITY)
}
