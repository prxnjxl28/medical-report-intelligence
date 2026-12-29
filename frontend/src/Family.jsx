import { useEffect, useState } from 'react'
import { api, validateFile } from './api.js'
import { isImageFile, recognizePhoto } from './ocr.js'

function Trend({ points }) {
  if (!points?.length) return null
  const vals = points.map(p => p.value), min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1
  const pts = points.map((p, i) => `${points.length === 1 ? 150 : i * 300 / (points.length - 1)},${78 - (p.value - min) / span * 64}`).join(' ')
  return <svg className="trend-svg" viewBox="0 0 300 90" role="img" aria-label="Trend graph">
    <polyline points={pts} fill="none" stroke="#3EE6C4" strokeWidth="3" />
    {points.map((p, i) => <circle key={i} cx={points.length === 1 ? 150 : i * 300 / (points.length - 1)} cy={78 - (p.value - min) / span * 64} r="4" fill="#FFB454" />)}
  </svg>
}

export default function Family({ t }) {
  const [token, setToken] = useState(() => { try { return localStorage.getItem('mri_token') } catch { return null } })
  const [email, setEmail] = useState(''), [password, setPassword] = useState('')
  const [members, setMembers] = useState([]), [memberId, setMemberId] = useState('')
  const [name, setName] = useState(''), [relation, setRelation] = useState(''), [birthYear, setBirthYear] = useState('')
  const [text, setText] = useState(''), [valuesJson, setValuesJson] = useState('{}')
  const [docDate, setDocDate] = useState(new Date().toISOString().slice(0, 10))
  const [consent, setConsent] = useState(false), [docs, setDocs] = useState([]), [trends, setTrends] = useState({})
  const [msg, setMsg] = useState('')

  async function loadMembers() { const d = await api.members(); if (d.ok) { setMembers(d.members); if (d.members[0]) setMemberId(String(d.members[0].id)) } }
  async function loadHistory(id = memberId) {
    if (!id) return
    const [a, b] = await Promise.all([api.timeline(id), api.trends(id)])
    if (a.ok) setDocs(a.documents); if (b.ok) setTrends(b.trends)
  }
  useEffect(() => { if (token) loadMembers() }, [token])
  useEffect(() => { if (memberId) loadHistory(memberId) }, [memberId])

  async function auth(create) {
    const d = create ? await api.register(email, password) : await api.login(email, password)
    if (!d.ok) return setMsg(d.error || t('family.error'))
    localStorage.setItem('mri_token', d.token); setToken(d.token); setMsg('')
  }
  async function readText(txt) {
    const d = await api.parse(txt); setValuesJson(JSON.stringify(d.values || {}, null, 2))
    setMsg(`${Object.keys(d.values || {}).length} values found. Please confirm them below.`)
  }
  async function upload(e) {
    const f = e.target.files[0]; if (!f || validateFile(f)) return setMsg(t('family.error'))
    try {
      if (isImageFile(f)) { const ocr = await recognizePhoto(f); if (ocr) { setText(ocr); return readText(ocr) } }
      const d = await api.upload(f, true)
      if (d.text) setText(d.text)
      setValuesJson(JSON.stringify(d.values || {}, null, 2)); setMsg(d.warning || 'Please confirm the values below.')
    } catch { setMsg(t('family.error')) }
  }
  async function save() {
    let values; try { values = JSON.parse(valuesJson) } catch { return setMsg('Values must be valid JSON.') }
    const d = await api.saveDocument(memberId, { title: 'Lab report', doc_date: docDate, values, consent })
    if (!d.ok) return setMsg(d.error || t('family.error'))
    setMsg(t('family.saved')); loadHistory()
  }

  if (!token) return <section className="card family-grid"><h1>{t('family.title')}</h1><p>{t('family.help')}</p>
    {msg && <p role="status">{msg}</p>}
    <label>{t('family.email')}<input type="email" value={email} onChange={e => setEmail(e.target.value)} /></label>
    <label>{t('family.password')}<input type="password" value={password} onChange={e => setPassword(e.target.value)} /></label>
    <div className="family-row"><button onClick={() => auth(false)}>{t('family.signIn')}</button>
      <button className="ghost" onClick={() => auth(true)}>{t('family.create')}</button></div></section>

  return <div className="family-grid"><h1>{t('family.title')}</h1><p>{t('family.help')}</p>
    {msg && <p role="status">{msg}</p>}
    <section className="card family-grid"><div className="family-row">
      <label>{t('family.name')}<input value={name} onChange={e => setName(e.target.value)} /></label>
      <label>{t('family.relation')}<input value={relation} onChange={e => setRelation(e.target.value)} /></label>
      <label>{t('family.birthYear')}<input inputMode="numeric" value={birthYear} onChange={e => setBirthYear(e.target.value)} /></label>
      <button onClick={async () => { const d = await api.addMember({ name, relation, birth_year: birthYear }); if (d.ok) { setName(''); loadMembers() } else setMsg(d.error) }}>{t('family.addMember')}</button>
      <button className="ghost" onClick={async () => { await api.logout(); localStorage.removeItem('mri_token'); setToken(null) }}>{t('family.signOut')}</button></div>
      <div className="family-row">{members.map(m => <button key={m.id} className={String(m.id) === memberId ? '' : 'ghost'} onClick={() => setMemberId(String(m.id))}>{m.name}{m.relation ? ` (${m.relation})` : ''}</button>)}</div></section>
    {memberId && <><section className="card family-grid"><b>{t('family.saveTitle')}</b><p><small>{t('family.saveHelp')}</small></p>
      <label>{t('family.upload')}<input type="file" accept=".pdf,image/*" onChange={upload} /></label>
      <label>{t('family.paste')}<textarea rows="5" value={text} onChange={e => setText(e.target.value)} /></label>
      <button className="ghost" onClick={() => readText(text)}>{t('family.readText')}</button>
      <label>{t('family.confirmValues')}<textarea rows="6" value={valuesJson} onChange={e => setValuesJson(e.target.value)} /></label>
      <label>{t('family.docDate')}<input type="date" value={docDate} onChange={e => setDocDate(e.target.value)} /></label>
      <label className="check"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />{t('family.consent')}</label>
      <button onClick={save}>{t('family.save')}</button></section>
    <section className="card"><b>{t('family.history')}</b>
      {docs.length ? docs.map(d => <p key={d.id}>{d.doc_date} — {d.title}: {Object.entries(d.values).map(([k, v]) => `${k} ${v}`).join(', ')}</p>) : <p>{t('family.noReports')}</p>}</section>
    <Platform memberId={memberId} setMsg={setMsg} />
    <section className="card family-grid"><b>{t('family.trends')}</b>
      {Object.entries(trends).map(([k, pts]) => <div key={k}><p>{k}: {pts.map(p => `${p.date} ${p.value}`).join(' → ')}</p><Trend points={pts} /></div>)}</section></>}
  </div>
}

async function authFetch(path, method = 'GET', body) {
  const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json',
    Authorization: `Bearer ${localStorage.getItem('mri_token') || ''}` },
    body: body ? JSON.stringify(body) : undefined })
  try { return await r.json() } catch { return { ok: false } }
}
const L = {
  en: { meds: 'Medicines & reminders', add: 'Add confirmed medicine', upcoming: 'Upcoming doses',
        taken: 'Taken', missed: 'Missed', skipped: 'Skipped', assistant: 'Health assistant',
        ask: 'Ask', speak: 'Voice input', listen: 'Listen', elder: 'Elder-friendly mode',
        notes: 'Notifications', pending: 'Pending prescription confirmation', share: 'Doctor sharing & data' },
  hi: { meds: 'दवाइयाँ और रिमाइंडर', add: 'पुष्ट दवा जोड़ें', upcoming: 'आने वाली खुराक',
        taken: 'ली', missed: 'छूटी', skipped: 'छोड़ी', assistant: 'स्वास्थ्य सहायक',
        ask: 'पूछें', speak: 'आवाज़ से पूछें', listen: 'सुनें', elder: 'बुज़ुर्ग-अनुकूल मोड',
        notes: 'सूचनाएँ', pending: 'लंबित पर्चा पुष्टि', share: 'डॉक्टर साझाकरण और डेटा' },
  hinglish: { meds: 'Dawaiyaan & reminders', add: 'Confirmed dawai add karo', upcoming: 'Aane wali doses',
        taken: 'Li', missed: 'Miss hui', skipped: 'Skip', assistant: 'Health assistant',
        ask: 'Poochho', speak: 'Voice se poochho', listen: 'Suno', elder: 'Elder-friendly mode',
        notes: 'Notifications', pending: 'Pending prescription confirmation', share: 'Doctor sharing & data' },
}
function Platform({ memberId, setMsg }) {
  const [lang, setLang] = useState('en'), [elder, setElder] = useState(false)
  const [meds, setMeds] = useState([]), [upcoming, setUpcoming] = useState([])
  const [notes, setNotes] = useState([]), [pending, setPending] = useState([])
  const [activity, setActivity] = useState([]), [orgs, setOrgs] = useState([])
  const [form, setForm] = useState({ name: '', generic: '', dosage: '', frequency: '', times: '09:00', food: '', quantity: '', refill_threshold: '' })
  const [allergies, setAllergies] = useState(''), [q, setQ] = useState(''), [answer, setAnswer] = useState('')
  const [rxText, setRxText] = useState(''), [shareToken, setShareToken] = useState('')
  const [orgName, setOrgName] = useState(''), [intake, setIntake] = useState('')
  const t2 = L[lang], base = `/api/family/members/${memberId}`
  async function load() {
    const [a, b, c, d, e] = await Promise.all([authFetch(`${base}/medications`),
      authFetch('/api/family/notifications'), authFetch(`${base}/pending-prescriptions`),
      authFetch(`${base}/activity`), authFetch('/api/family/organizations')])
    if (a.ok) { setMeds(a.medications); setUpcoming(a.upcoming) }
    if (b.ok) setNotes(b.notifications); if (c.ok) setPending(c.pending)
    if (d.ok) setActivity(d.activity); if (e.ok) setOrgs(e.organizations)
  }
  useEffect(() => { load() }, [memberId])
  useEffect(() => { // browser notifications while app is open; server keeps them persistent
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {})
    const id = setInterval(load, 60000); return () => clearInterval(id)
  }, [memberId])
  async function addMed() {
    const d = await authFetch(`${base}/medications`, 'POST', { ...form,
      times: form.times.split(',').map(s => s.trim()).filter(Boolean),
      quantity: form.quantity === '' ? null : Number(form.quantity),
      refill_threshold: form.refill_threshold === '' ? null : Number(form.refill_threshold),
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, source: 'manual', confirmed: true })
    if (!d.ok) return setMsg(d.error || 'Error')
    setMsg((d.warnings || []).map(w => w.message).join(' ') || 'Medicine saved.'); load()
  }
  async function dose(u, status) {
    await authFetch(`${base}/dose`, 'POST', { medication_id: u.medication_id, scheduled_at: u.scheduled_at, status }); load()
  }
  async function ask() {
    const d = await authFetch(`${base}/assistant`, 'POST', { question: q, lang })
    setAnswer(d.answer || d.error || '')
  }
  function voiceIn() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) return setMsg('Voice input is not supported in this browser.')
    const rec = new SR(); rec.lang = lang === 'en' ? 'en-IN' : 'hi-IN'
    rec.onresult = e => setQ(e.results[0][0].transcript); rec.start()
  }
  function voiceOut() {
    if (!answer || !window.speechSynthesis) return
    const u = new SpeechSynthesisUtterance(answer); u.lang = lang === 'en' ? 'en-IN' : 'hi-IN'
    speechSynthesis.speak(u)
  }
  async function downloadPdf() {
    const d = await authFetch(`${base}/doctor-pdf`); if (!d.ok) return setMsg(d.error)
    const url = URL.createObjectURL(new Blob([d.pdf_text], { type: 'application/pdf' }))
    const a = document.createElement('a'); a.href = url; a.download = d.filename; a.click(); URL.revokeObjectURL(url)
  }
  async function exportData() {
    const d = await authFetch('/api/family/export'); if (!d.ok) return setMsg(d.error)
    const url = URL.createObjectURL(new Blob([JSON.stringify(d.export, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a'); a.href = url; a.download = 'health-memory-export.json'; a.click(); URL.revokeObjectURL(url)
  }
  const set = k => e => setForm({ ...form, [k]: e.target.value })
  return <div className="family-grid" style={elder ? { fontSize: '1.25rem' } : undefined}>
    <section className="card family-grid"><div className="family-row">
      {['en', 'hi', 'hinglish'].map(x => <button key={x} className={lang === x ? '' : 'ghost'} onClick={() => setLang(x)}>{x === 'hi' ? 'हिंदी' : x}</button>)}
      <label className="check"><input type="checkbox" checked={elder} onChange={e => setElder(e.target.checked)} />{t2.elder}</label>
      <button className="ghost" onClick={async () => {
        try {
          if (!('serviceWorker' in navigator) || !('PushManager' in window)) return setMsg('Push is not supported in this browser; in-app reminders still work.')
          if (await Notification.requestPermission() !== 'granted') return setMsg('Notification permission was not granted.')
          const reg = await navigator.serviceWorker.register('/sw.js')
          const key = await authFetch('/api/family/push/public-key')
          if (!key.public_key) return setMsg('Server push is not configured yet; in-app reminders still work.')
          const raw = atob(key.public_key.replace(/-/g, '+').replace(/_/g, '/'))
          const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(raw, ch => ch.charCodeAt(0)) })
          const d = await authFetch('/api/family/push/subscribe', 'POST', sub.toJSON())
          setMsg(d.ok ? 'Medicine push reminders enabled on this device.' : (d.error || 'Push setup failed.'))
        } catch { setMsg('Push setup failed; in-app reminders still work.') }
      }}>{t2.notes}</button>
    </div>{notes.map(n => <p key={n.id}>{n.read_at ? '' : '• '}<b>{n.title}</b> {n.body}
      {!n.read_at && <button className="ghost" onClick={async () => { await authFetch('/api/family/notifications/read', 'POST', { id: n.id }); load() }}>OK</button>}</p>)}</section>

    <section className="card family-grid"><b>{t2.meds}</b>
      <div className="family-row">
        <label>Allergies<input value={allergies} onChange={e => setAllergies(e.target.value)} placeholder="penicillin" /></label>
        <button className="ghost" onClick={async () => { await authFetch(`${base}/allergies`, 'POST', { allergies }); setMsg('Allergies saved.') }}>Save allergies</button></div>
      <div className="family-row">
        <label>Medicine<input value={form.name} onChange={set('name')} /></label>
        <label>Generic<input value={form.generic} onChange={set('generic')} /></label>
        <label>Dosage (as prescribed)<input value={form.dosage} onChange={set('dosage')} /></label>
        <label>Frequency<input value={form.frequency} onChange={set('frequency')} placeholder="1-0-1" /></label>
        <label>Times<input value={form.times} onChange={set('times')} placeholder="09:00,21:00" /></label>
        <label>Food<input value={form.food} onChange={set('food')} placeholder="after food" /></label>
        <label>Quantity left<input inputMode="numeric" value={form.quantity} onChange={set('quantity')} /></label>
        <label>Refill at<input inputMode="numeric" value={form.refill_threshold} onChange={set('refill_threshold')} /></label>
        <button onClick={addMed}>{t2.add}</button></div>
      {meds.map(m => <p key={m.id}>{m.name} {m.dosage} — {m.frequency} [{m.status}]
        {m.status === 'active' && <><button className="ghost" onClick={async () => { await authFetch(`${base}/medications/${m.id}`, 'POST', { status: 'completed' }); load() }}>Completed</button>
        <button className="ghost" onClick={async () => { await authFetch(`${base}/medications/${m.id}`, 'POST', { status: 'discontinued' }); load() }}>Discontinued</button></>}</p>)}
      <b>{t2.upcoming}</b>
      {upcoming.slice(0, 14).map((u, i) => <p key={i}>{new Date(u.scheduled_at).toLocaleString()} — {u.medicine} {u.dosage} [{u.status}]
        {u.status === 'upcoming' && <><button className="ghost" onClick={() => dose(u, 'taken')}>{t2.taken}</button>
        <button className="ghost" onClick={() => dose(u, 'missed')}>{t2.missed}</button>
        <button className="ghost" onClick={() => dose(u, 'skipped')}>{t2.skipped}</button></>}</p>)}
    </section>

    <section className="card family-grid"><b>{t2.pending}</b>
      <label>Prescription text (confirm each medicine before any schedule)<textarea rows="3" value={rxText} onChange={e => setRxText(e.target.value)} /></label>
      <button className="ghost" onClick={async () => { const d = await authFetch(`${base}/pending-prescription`, 'POST', { text: rxText }); setMsg(d.note || d.error); load() }}>Save pending</button>
      {pending.map(p => <p key={p.id}>{p.text}</p>)}</section>

    <section className="card family-grid"><b>{t2.assistant}</b>
      <label>Question<input value={q} onChange={e => setQ(e.target.value)} placeholder="Papa ki pichhli sugar report se ab kitna difference hai?" /></label>
      <div className="family-row"><button onClick={ask}>{t2.ask}</button>
        <button className="ghost" onClick={voiceIn}>{t2.speak}</button>
        <button className="ghost" onClick={voiceOut}>{t2.listen}</button></div>
      {answer && <p role="status">{answer}</p>}</section>

    <section className="card family-grid"><b>{t2.share}</b>
      <div className="family-row">
        <button onClick={downloadPdf}>Doctor PDF summary</button>
        <button className="ghost" onClick={exportData}>Export my data</button>
        <button className="ghost" onClick={async () => { const d = await authFetch(`${base}/share`, 'POST', { consent: true, hours: 72 }); setShareToken(d.token || d.error) }}>Create doctor share (72h)</button>
        <button className="ghost" onClick={async () => { await authFetch(`${base}/share-revoke`, 'POST', {}); setShareToken(''); setMsg('Shares revoked.') }}>Revoke shares</button>
        <button className="ghost" onClick={async () => { if (confirm('Delete account and all family health data?')) { const d = await authFetch('/api/family/account/delete', 'POST', { confirm: 'DELETE' }); if (d.ok) { localStorage.removeItem('mri_token'); location.reload() } } }}>Delete account</button></div>
      {shareToken && <p>Share token (give only to your doctor): <code>{shareToken}</code></p>}
      <div className="family-row"><label>Lab/hospital/pharmacy name<input value={orgName} onChange={e => setOrgName(e.target.value)} /></label>
        <button className="ghost" onClick={async () => { const d = await authFetch('/api/family/organizations', 'POST', { name: orgName, kind: 'lab' }); setMsg(d.ok ? 'Organisation created.' : d.error); load() }}>Create organisation</button></div>
      {orgs.map(o => <p key={o.id}>{o.name} ({o.kind}, {o.role})
        <button className="ghost" onClick={async () => { const d = await authFetch(`${base}/lab-intake`, 'POST', { org_id: o.id, consent: true }); setIntake(d.qr_payload || d.error) }}>Lab QR intake link</button></p>)}
      {intake && <p>QR payload: <code>{intake}</code></p>}
      <b>Health activity</b>{activity.map((a, i) => <p key={i}>{a.at} {a.text}</p>)}
    </section>
  </div>
}
