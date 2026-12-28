const BASE = import.meta.env.VITE_API_BASE || '';
const MAX_BYTES = 10 * 1024 * 1024;
const ALLOWED = ['application/pdf', 'image/png', 'image/jpeg', 'image/jpg', 'image/webp', 'text/plain'];
async function handle(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || data.message || ('Request failed: ' + res.status));
  return data;
}
function postJson(path, body) {
  return fetch(BASE + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(handle);
}
function postFile(path, file, consent) {
  const form = new FormData();
  form.append('file', file);
  form.append('consent', String(Boolean(consent)));
  return fetch(BASE + path, { method: 'POST', body: form }).then(handle);
}
export const api = {
  health: () => fetch(BASE + '/api/health').then(handle),
  params: () => fetch(BASE + '/api/params').then(handle).then((d) => (Array.isArray(d) ? d : d.params || [])),
  parse: (text) => postJson('/api/parse', { text }),
  analyze: (values, age, sex, pregnant) => postJson('/api/analyze', { values, age, sex, pregnant }),
  upload: (file, consent) => postFile('/api/upload', file, consent),
  prescription: (text) => postJson('/api/prescription', { text }),
  prescriptionUpload: (file, consent) => postFile('/api/prescription/upload', file, consent),
  validateFile: (file) => {
    if (!file) return 'type';
    if (file.size > MAX_BYTES) return 'tooLarge';
    const name = (file.name || '').toLowerCase();
    if (!ALLOWED.includes(file.type) && !/\.(pdf|png|jpe?g|webp|txt)$/.test(name)) return 'type';
    return null;
  },
};
export default api;
export const validateFile = api.validateFile;
