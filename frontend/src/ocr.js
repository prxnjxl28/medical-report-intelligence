// On-device photo OCR (Tesseract.js / WASM), lazy-loaded only when a
// photo is chosen, so the main bundle stays small.
//
// Privacy: the photo itself never leaves the device on this path —
// only the extracted text is sent to /api/parse or /api/prescription.
// The OCR engine, core and English language data are downloaded once
// from the jsDelivr CDN (pinned by the tesseract.js version); no image
// data is sent to the CDN. If on-device OCR fails, the caller falls
// back to the server upload path (consent-gated, deleted after reading).
//
// Safety: OCR output is only ever shown to the user for confirmation.
// It is never analysed automatically, and handwriting can be misread.

const IMAGE_EXT = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'heic', 'heif']

export function isImageFile(file) {
  if (!file) return false
  if (file.type && file.type.startsWith('image/')) return true
  const ext = (file.name.split('.').pop() || '').toLowerCase()
  return IMAGE_EXT.includes(ext)
}

// Upscale small photos and boost contrast — printed lab tables read far
// better at ~2000px wide in greyscale. Falls back to the original file
// whenever the browser cannot decode it (e.g. HEIC outside Safari).
async function preprocess(file) {
  try {
    const bmp = await createImageBitmap(file)
    const scale = Math.min(3, Math.max(1, 2000 / bmp.width))
    const w = Math.round(bmp.width * scale)
    const h = Math.round(bmp.height * scale)
    if (w * h > 16_000_000) { bmp.close?.(); return file }
    const canvas = document.createElement('canvas')
    canvas.width = w; canvas.height = h
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    ctx.drawImage(bmp, 0, 0, w, h)
    bmp.close?.()
    const img = ctx.getImageData(0, 0, w, h)
    const d = img.data
    for (let i = 0; i < d.length; i += 4) {
      const g = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]
      const c = Math.max(0, Math.min(255, (g - 128) * 1.25 + 128))
      d[i] = d[i + 1] = d[i + 2] = c
    }
    ctx.putImageData(img, 0, 0)
    const blob = await new Promise((res) => canvas.toBlob(res, 'image/png'))
    return blob || file
  } catch {
    return file
  }
}

// -> extracted text ('' when nothing readable). Throws on engine failure
// so the caller can fall back to the server upload path.
// onProgress(0..1) reports recognition progress.
export async function recognizePhoto(file, onProgress) {
  const { createWorker, PSM } = await import('tesseract.js')
  const image = await preprocess(file)
  let worker = null
  try {
    worker = await createWorker('eng', undefined, {
      logger: (m) => {
        if (m.status === 'recognizing text' && onProgress) onProgress(m.progress || 0)
      },
    })
    // Uniform block of text: keeps lab-table rows on single lines so the
    // parser sees "name value range unit" together.
    await worker.setParameters({
      tessedit_pageseg_mode: PSM?.SINGLE_BLOCK ?? '6',
      preserve_interword_spaces: '1',
    })
    const recognize = worker.recognize(image)
    const timeout = new Promise((_, reject) =>
      setTimeout(() => reject(new Error('ocr_timeout')), 120_000))
    const { data } = await Promise.race([recognize, timeout])
    return (data?.text || '').trim()
  } finally {
    if (worker) { try { await worker.terminate() } catch { /* already gone */ } }
  }
}
