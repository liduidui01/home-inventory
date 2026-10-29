import { api } from '../store'

export interface PhotoData { mime: 'image/jpeg'; data: string; hash?: string }
const limit = 96 * 1024
const cache = new Map<string, string>()
const pending = new Map<string, Promise<string>>()
let readers = 0
const waiting: Array<() => void> = []

export function photoUrl(photo: PhotoData) { return `data:${photo.mime};base64,${photo.data}` }

export function readPhoto(id: number, hash: string): Promise<string> {
  const key = `${id}:${hash}`
  const hit = cache.get(key)
  if (hit) return Promise.resolve(hit)
  const active = pending.get(key)
  if (active) return active
  const request = (async () => {
    if (readers >= 4) await new Promise<void>(resolve => waiting.push(resolve))
    readers++
    try {
      const photo = await api<PhotoData>(`/items/${id}/photo`)
      if (photo.mime !== 'image/jpeg' || !/^[A-Za-z0-9+/]*={0,2}$/.test(photo.data) || photo.data.length > Math.ceil(limit / 3) * 4) throw new Error('图片内容无法读取')
      const url = photoUrl(photo)
      if (photo.hash === hash) {
        cache.set(key, url)
        if (cache.size > 100) cache.delete(cache.keys().next().value!)
      }
      return url
    } finally { readers--; waiting.shift()?.(); pending.delete(key) }
  })()
  pending.set(key, request)
  return request
}

/** Remove JPEG EXIF before browser decoding, so old/new WebViews rotate alike. */
function jpegInput(buffer: ArrayBuffer): { blob: Blob; orientation: number } {
  const bytes = new Uint8Array(buffer), view = new DataView(buffer)
  let orientation = 1, offset = 2
  const parts: Uint8Array[] = [bytes.slice(0, 2)]
  if (bytes[0] !== 0xff || bytes[1] !== 0xd8) return { blob: new Blob([buffer]), orientation }
  while (offset + 4 <= bytes.length && bytes[offset] === 0xff) {
    const marker = bytes[offset + 1]!
    if (marker === 0xda || marker === 0xd9) { parts.push(bytes.slice(offset)); offset = bytes.length; break }
    const length = view.getUint16(offset + 2)
    if (length < 2 || offset + 2 + length > bytes.length) throw new Error('照片文件不完整，请重新选择')
    const end = offset + length + 2
    if (marker === 0xe1 && length >= 16 && view.getUint32(offset + 4) === 0x45786966 && view.getUint16(offset + 8) === 0) {
      const tiff = offset + 10
      const little = view.getUint16(tiff) === 0x4949
      if (view.getUint16(tiff + 2, little) === 42) {
        const directory = tiff + view.getUint32(tiff + 4, little)
        if (directory >= tiff && directory + 2 <= end) {
          const count = view.getUint16(directory, little)
          for (let i = 0; i < count; i++) {
            const entry = directory + 2 + i * 12
            if (entry + 12 > end) break
            if (view.getUint16(entry, little) === 0x0112 && view.getUint16(entry + 2, little) === 3 && view.getUint32(entry + 4, little) === 1) orientation = view.getUint16(entry + 8, little)
          }
        }
      }
    }
    if (!(marker >= 0xe1 && marker <= 0xef) && marker !== 0xfe) parts.push(bytes.slice(offset, end))
    offset = end
  }
  if (offset < bytes.length) parts.push(bytes.slice(offset))
  return { blob: new Blob(parts, { type: 'image/jpeg' }), orientation: orientation >= 1 && orientation <= 8 ? orientation : 1 }
}

function loadImage(blob: Blob): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob), image = new Image()
    image.onload = () => { URL.revokeObjectURL(url); resolve(image) }
    image.onerror = () => { URL.revokeObjectURL(url); reject(new Error('无法读取这张图片，请选择 JPEG、PNG 或 WebP 图片')) }
    image.src = url
  })
}

export async function preparePhoto(file: File): Promise<PhotoData> {
  if (!/^(image\/(jpeg|png|webp))$/i.test(file.type) && !/\.(jpe?g|png|webp)$/i.test(file.name)) throw new Error('请选择 JPEG、PNG 或 WebP 图片')
  if (!file.size || file.size > 30 * 1024 * 1024) throw new Error('请选择小于 30 MB 的图片')
  const buffer = await file.arrayBuffer()
  const input = jpegInput(buffer)
  const image = await loadImage(input.blob)
  const width = image.naturalWidth, height = image.naturalHeight
  if (!width || !height || width * height > 48_000_000) throw new Error('图片尺寸过大，请先缩小后选择')
  let scale = Math.min(1, 960 / Math.max(width, height))
  const canvas = document.createElement('canvas'), context = canvas.getContext('2d')
  if (!context) throw new Error('当前设备无法处理图片，请重启应用后再试')
  for (let attempt = 0; attempt < 7; attempt++) {
    const w = Math.max(1, Math.round(width * scale)), h = Math.max(1, Math.round(height * scale))
    const rotated = input.orientation >= 5
    canvas.width = rotated ? h : w; canvas.height = rotated ? w : h
    context.fillStyle = '#ffffff'; context.fillRect(0, 0, canvas.width, canvas.height)
    const transforms: Record<number, [number, number, number, number, number, number]> = {
      2: [-1, 0, 0, 1, w, 0], 3: [-1, 0, 0, -1, w, h], 4: [1, 0, 0, -1, 0, h],
      5: [0, 1, 1, 0, 0, 0], 6: [0, 1, -1, 0, h, 0], 7: [0, -1, -1, 0, h, w], 8: [0, -1, 1, 0, 0, w],
    }
    const transform = transforms[input.orientation]
    if (transform) context.setTransform(...transform)
    context.drawImage(image, 0, 0, w, h)
    context.setTransform(1, 0, 0, 1, 0, 0)
    for (const quality of [0.86, 0.74, 0.62, 0.50, 0.38]) {
      const result = canvas.toDataURL('image/jpeg', quality)
      const encoded = result.split(',')[1] || ''
      // Chromium can attach its own ICC APP2 segment on canvas export. Keep
      // only image coding segments so every platform stores metadata-free JPEG.
      const decoded = Uint8Array.from(atob(encoded), character => character.charCodeAt(0))
      const clean = new Uint8Array(await jpegInput(decoded.buffer).blob.arrayBuffer())
      if (clean.length && clean.length <= limit) {
        let binary = ''
        for (let offset = 0; offset < clean.length; offset += 8192) binary += String.fromCharCode(...clean.slice(offset, offset + 8192))
        return { mime: 'image/jpeg', data: btoa(binary) }
      }
    }
    scale *= 0.75
  }
  throw new Error('图片压缩失败，请选择尺寸较小的图片')
}
