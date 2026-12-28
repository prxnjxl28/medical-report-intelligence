// Same API contract as backend/server.py and backend/app.py (FastAPI).
// Uploads require explicit consent; the server reads the file once,
// then deletes it. Report text is never logged by the server.
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024
const ALLOWED_EXT = ['pdf', 'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tif', 'tiff', 'heic', 'heif']

export function validateFile(file) {
  if (!file) return 'choose'
  if (file.size > MAX_UPLOAD_BYTES) return 'tooLarge'
  const ext = (file.name.split('.').pop() || '').toLowerCase()
  if (!ALLOWED_EXT.includes(ext)) return 'type'
  return null
}

async function readJson(r) {
  try { return await r.json() } catch { return { ok: false, error: null, status: r.status } }
}

async function jsonPost(path, body) {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  return readJson(r)
}

async function filePost(path, file, consent) {
  const fd = new FormData()
  fd.append('consent', consent ? 'true' : 'false')
  fd.append('file', file)
  const r = await fetch(path, { method: 'POST', body: fd })
  return readJson(r)
}

export const api = {
  params: () => fetch('/api/params').then((r) => r.json()),
  parse: (text) => jsonPost('/api/parse', { text }),
  analyze: (values, age, sex, pregnant) =>
    jsonPost('/api/analyze', { values, age, sex, pregnant }),
  upload: (file, consent) => filePost('/api/upload', file, consent),
  prescription: (text) => jsonPost('/api/prescription', { text }),
  prescriptionSuggest: (text) => jsonPost('/api/prescription/suggest', { text }),
  prescriptionUpload: (file, consent) => filePost('/api/prescription/upload', file, consent),
}
