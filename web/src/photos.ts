import { makeId, type Photo } from './store'

function readBytes(file: Blob): Promise<ArrayBuffer> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as ArrayBuffer)
    reader.onerror = reader.onabort = () => reject(new Error('无法读取这张照片'))
    reader.readAsArrayBuffer(file)
  })
}

function makeThumbnail(original: Blob): Promise<Blob> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(original)
    const image = new Image()
    const failed = () => reject(new Error('无法打开这张照片'))
    image.onerror = () => {
      URL.revokeObjectURL(url)
      failed()
    }
    image.onload = () => {
      URL.revokeObjectURL(url)
      const scale = Math.min(1, 400 / Math.max(image.naturalWidth, image.naturalHeight))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
      const context = canvas.getContext('2d')
      if (!context) return failed()
      try {
        context.fillStyle = '#f7f8f5'
        context.fillRect(0, 0, canvas.width, canvas.height)
        context.drawImage(image, 0, 0, canvas.width, canvas.height)
        canvas.toBlob(blob => blob ? resolve(blob) : failed(), 'image/jpeg', 0.82)
      } catch {
        failed()
      }
    }
    image.src = url
  })
}

export async function copyPhoto(file: File): Promise<Photo> {
  if ((file.type && !file.type.startsWith('image/')) || file.type === 'image/svg+xml') {
    throw new Error('请选择照片')
  }
  // Copy the bytes while Android still grants access to the selected URI.
  const original = new Blob([await readBytes(file)], { type: file.type })
  const thumbnail = await makeThumbnail(original)
  return { id: makeId(), original, thumbnail }
}
