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
// mode 'threshold': adaptive local thresholding, which keeps faint pen
// strokes that a global contrast stretch washes out (handwriting).
async function preprocess(file, mode = 'contrast') {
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
    const grey = new Float32Array(w * h)
    for (let i = 0, p = 0; i < d.length; i += 4, p++) {
      grey[p] = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]
    }
    if (mode === 'threshold') {
      // Adaptive threshold via integral image: a pixel is ink when it
      // is clearly darker than its neighbourhood mean. Handles uneven
      // light and faint handwriting far better than a global cutoff.
      const integral = new Float64Array((w + 1) * (h + 1))
      for (let y = 0; y < h; y++) {
        let rowSum = 0
        for (let x = 0; x < w; x++) {
          rowSum += grey[y * w + x]
          integral[(y + 1) * (w + 1) + x + 1] =
            integral[y * (w + 1) + x + 1] + rowSum
        }
      }
      const half = 20 // 41x41 window
      for (let y = 0; y < h; y++) {
        const y0 = Math.max(0, y - half), y1 = Math.min(h, y + half + 1)
        for (let x = 0; x < w; x++) {
          const x0 = Math.max(0, x - half), x1 = Math.min(w, x + half + 1)
          const sum = integral[y1 * (w + 1) + x1] - integral[y0 * (w + 1) + x1]
            - integral[y1 * (w + 1) + x0] + integral[y0 * (w + 1) + x0]
          const mean = sum / ((x1 - x0) * (y1 - y0))
          const v = grey[y * w + x] < mean - 14 ? 0 : 255
          const i = (y * w + x) * 4
          d[i] = d[i + 1] = d[i + 2] = v
        }
      }
    } else {
      for (let i = 0, p = 0; i < d.length; i += 4, p++) {
        const c = Math.max(0, Math.min(255, (grey[p] - 128) * 1.25 + 128))
        d[i] = d[i + 1] = d[i + 2] = c
      }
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

// --- Handwritten prescription OCR --------------------------------------
// Tesseract is trained mainly on print, so a single pass over doctor
// handwriting is weak. Handwriting mode therefore runs several passes
// (different preprocessing + page segmentation), scores each by its
// per-word confidence, and keeps the best. The result is STILL only
// shown for confirmation, and near-miss medicine names are recovered
// server-side as confirm-first suggestions (/api/prescription/suggest)
// — handwriting is never auto-explained.
function collectWords(data) {
  if (Array.isArray(data?.words) && data.words.length) return data.words
  const words = []
  for (const block of data?.blocks || [])
    for (const para of block.paragraphs || [])
      for (const line of para.lines || [])
        for (const word of line.words || []) words.push(word)
  return words
}

function scorePass(data) {
  const text = (data?.text || '').trim()
  const words = collectWords(data)
    .filter((wd) => /[A-Za-z]{2,}/.test(wd.text || ''))
  if (!words.length) {
    const alpha = (text.match(/[A-Za-z]/g) || []).length
    return { text, score: alpha, confidence: null, lowWords: [] }
  }
  let weighted = 0, chars = 0
  const lowWords = []
  for (const wd of words) {
    const conf = typeof wd.confidence === 'number' ? wd.confidence : 50
    weighted += conf * wd.text.length
    chars += wd.text.length
    if (conf < 60) lowWords.push(wd.text)
  }
  const confidence = chars ? weighted / chars : null
  // Reward both confidence and amount of readable text, so a pass that
  // reads one word perfectly does not beat one that reads the page.
  return { text, score: (confidence || 0) * Math.sqrt(chars),
           confidence, lowWords: [...new Set(lowWords)].slice(0, 12) }
}

// -> { text, confidence (0-100 or null), lowWords[] }
export async function recognizeHandwriting(file, onProgress) {
  const { createWorker, PSM } = await import('tesseract.js')
  const passes = [
    { image: await preprocess(file, 'contrast'), psm: PSM?.AUTO ?? '3' },
    { image: await preprocess(file, 'threshold'), psm: PSM?.SPARSE_TEXT ?? '11' },
    { image: await preprocess(file, 'threshold'), psm: PSM?.AUTO ?? '3' },
  ]
  let worker = null
  try {
    worker = await createWorker('eng', undefined, {
      logger: (m) => {
        if (m.status === 'recognizing text' && onProgress) onProgress(m.progress || 0)
      },
    })
    let best = null
    for (const pass of passes) {
      await worker.setParameters({
        tessedit_pageseg_mode: pass.psm,
        preserve_interword_spaces: '1',
      })
      const recognize = worker.recognize(pass.image, {}, { text: true, blocks: true })
      const timeout = new Promise((_, reject) =>
        setTimeout(() => reject(new Error('ocr_timeout')), 120_000))
      const { data } = await Promise.race([recognize, timeout])
      const scored = scorePass(data)
      if (scored.text && (!best || scored.score > best.score)) best = scored
      // A confident, complete read needs no further passes.
      if (best && best.confidence !== null && best.confidence >= 88
          && best.text.length >= 40) break
    }
    return best
      ? { text: best.text, confidence: best.confidence, lowWords: best.lowWords }
      : { text: '', confidence: null, lowWords: [] }
  } finally {
    if (worker) { try { await worker.terminate() } catch { /* already gone */ } }
  }
}
