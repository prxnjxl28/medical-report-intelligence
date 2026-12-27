import { useEffect, useRef, useState } from 'react'
import { api } from './api.js'
import Body3D from './Body3D.jsx'

const DEMO = `Hemoglobin 10.2 g/dL
WBC 12500 /uL
Platelets 1.1 lakh/uL
Fasting Blood Sugar 118 mg/dL
HbA1c 6.1 %
Total Cholesterol 232 mg/dL
LDL 148 mg/dL
HDL 36 mg/dL
SGPT 68 U/L
Creatinine 1.1 mg/dL
TSH 6.8 uIU/mL
Vitamin D 14 ng/mL
Vitamin B12 160 pg/mL
BP 138/88 mmHg
SpO2 97 %`

export default function App() {
  const [params, setParams] = useState([])
  const [values, setValues] = useState({})
  const [text, setText] = useState('')
  const [confirmMsg, setConfirmMsg] = useState('')
  const [uploadMsg, setUploadMsg] = useState('')
  const [age, setAge] = useState('')
  const [sex, setSex] = useState('')
  const [pregnant, setPregnant] = useState(false)
  const [paramId, setParamId] = useState('')
  const [manualVal, setManualVal] = useState('')
  const [result, setResult] = useState(null)
  const [rxText, setRxText] = useState('')
  const [rxMsg, setRxMsg] = useState('')
  const [rxResult, setRxResult] = useState(null)
  const [busy, setBusy] = useState('')
  const fileRef = useRef(null)
  const rxFileRef = useRef(null)
  const [organ, setOrgan] = useState(null)
  const [sheetH, setSheetH] = useState(210)
  const dragRef = useRef(null)

  useEffect(() => {
    api.params().then((ps) => {
      setParams(ps)
      if (ps.length) setParamId(ps[0].id)
    }).catch(() => setUploadMsg('⚠️ API nahi mili — backend chalao (uvicorn app:app --port 8000).'))
  }, [])

  const nameOf = (id) => (params.find((p) => p.id === id) || {}).name || id
  const mergeValues = (v) => setValues((prev) => ({ ...prev, ...(v || {}) }))

  async function parseText(t = text) {
    setBusy('parse')
    try {
      const d = await api.parse(t)
      mergeValues(d.values)
      setConfirmMsg(`${Object.keys(d.values).length} values mile. ⚠️ ${d.note}`)
    } finally { setBusy('') }
  }

  function demo() { setText(DEMO); parseText(DEMO) }

  async function uploadFile() {
    const f = fileRef.current?.files[0]
    if (!f) return alert('Pehle PDF/photo chuno')
    setBusy('upload')
    try {
      const d = await api.upload(f)
      if (d.error) return setUploadMsg(`⚠️ ${d.error}`)
      if (d.text) setText(d.text)
      mergeValues(d.values)
      setUploadMsg(`${d.kind} · ${d.method} · ${Object.keys(d.values || {}).length} values mile. ` +
        `${d.warning ? '⚠️ ' + d.warning + ' ' : ''}⚠️ ${d.note}`)
    } finally { setBusy('') }
  }

  function addManual() {
    const v = parseFloat(manualVal)
    if (paramId && !isNaN(v)) { mergeValues({ [paramId]: v }); setManualVal('') }
  }

  async function run() {
    if (!Object.keys(values).length) return alert('Pehle values add karo')
    setBusy('analyze')
    try {
      const a = parseFloat(age)
      setResult(await api.analyze(values, isNaN(a) ? null : a, sex || null, pregnant))
    } finally { setBusy('') }
  }

  function saveReport() {
    localStorage.setItem('mri_prev', JSON.stringify(values))
    alert('Save ho gaya — agli report me trend (↑↓) dikhega')
  }

  async function uploadRx() {
    const f = rxFileRef.current?.files[0]
    if (!f) return alert('Pehle prescription photo/PDF chuno')
    setBusy('rxupload')
    try {
      const d = await api.prescriptionUpload(f)
      if (d.error) return setRxMsg(`⚠️ ${d.error}`)
      if (d.text) setRxText(d.text)
      setRxMsg(`${d.kind} · ${d.method} · ${d.count} dawai mili. ` +
        `${d.warning ? '⚠️ ' + d.warning + ' ' : ''}⚠️ ${d.note}`)
      setRxResult(d)
    } finally { setBusy('') }
  }

  async function explainRx() {
    setBusy('rx')
    try { setRxResult(await api.prescription(rxText)) } finally { setBusy('') }
  }

  const prev = JSON.parse(localStorage.getItem('mri_prev') || '{}')
  const trend = (c) => prev[c.id] == null ? ''
    : c.value > prev[c.id] ? ` ↑ pehle ${prev[c.id]}`
    : c.value < prev[c.id] ? ` ↓ pehle ${prev[c.id]}` : ' = pehle jitna'


  const STATUS = { normal:'#3EE6C4', borderline:'#FFB454', attention:'#FF6B7A', critical:'#FF6B7A' }
  const card = (ids) => result?.cards.find((c) => ids.includes(c.id))
  const mk = (id, organName, pos, labelPos, ids, fb, extra = {}) => { const c = card(ids)
    return c ? { id, organ: organName, pos, labelPos, ...extra, name: c.name, value: c.value, unit: c.unit,
      low: c.ref_low, high: c.ref_high, status: c.severity, color: STATUS[c.severity] || '#EAF4FF', meaning: extra.explain || c.meaning }
    : { id, organ: organName, pos, labelPos, ...extra, ...fb, meaning: extra.explain || fb.meaning, color: STATUS[fb.status] } }
  // Labels spaced apart (different sides/heights) with leader lines; CRP is a
  // whole-body marker — it shows inflammation anywhere, not a chest spot.
  const markers = [
    mk('blood','Blood',[.17,.82,.24],[1.05,1.22,0],['hemoglobin','hb'],{name:'Haemoglobin',value:13.2,unit:'g/dL',low:13,high:17,status:'normal',meaning:'Khoon me oxygen le jaane wala hissa.'}),
    mk('pancreas','Pancreas',[-.14,.30,.21],[-1.08,.02,0],['fasting_glucose','fbs','hba1c'],{name:'Fasting Sugar',value:118,unit:'mg/dL',low:70,high:99,status:'borderline',meaning:'Pancreas insulin banata hai, sugar control karta hai.'}),
    mk('immune','Whole body · CRP',[.74,-.48,.05],[1.12,-.92,0],['crp','wbc'],{name:'CRP',value:42,unit:'mg/L',low:0,high:5,status:'attention',meaning:''},
      { whole: true, explain: 'CRP poore shareer ki soojan dikhata hai — kisi ek jagah ki nahi, isliye poora body glow karta hai.' }),
  ]
  const selectOrgan = (id) => { setOrgan(id); if (id) setSheetH((h) => Math.max(h, 280)) }
  const sel = markers.find((m) => m.id === organ) || markers[0]
  const span = (sel.high ?? sel.value) - (sel.low ?? 0) || 1
  const dMin = Math.min(sel.low ?? sel.value, sel.value) - span * .6
  const dMax = Math.max(sel.high ?? sel.value, sel.value) + span * .6
  const pct = (v) => `${Math.max(0, Math.min(100, ((v - dMin) / (dMax - dMin)) * 100))}%`
  const sheetDrag = (e) => { const y = e.touches ? e.touches[0].clientY : e.clientY
    if (dragRef.current == null) return
    setSheetH(Math.max(150, Math.min(460, dragRef.current.h + dragRef.current.y - y))) }

  return (
    <div className="wrap">
      <section className="hero">
        <h1 className="hero-h">Your body,<br />beautifully clear.</h1>
        <p className="hero-sub">Drag to rotate · tap a marker — CRP glows across the whole body</p>
        <div className="hero-canvas"><Body3D markers={markers} selected={organ ? sel : null}
          onSelect={(m) => selectOrgan(m ? m.id : null)} /></div>
        <div className="sheet" style={{ height: sheetH }}>
          <div className="sheet-handle" role="slider" aria-label="Drag sheet"
            onPointerDown={(e) => { dragRef.current = { y: e.clientY, h: sheetH }; e.currentTarget.setPointerCapture(e.pointerId) }}
            onPointerMove={sheetDrag} onPointerUp={() => { dragRef.current = null }} />
          <div className="sheet-head"><div><small style={{ color: sel.color }}>{sel.organ}</small>
            <h2>{sel.name}</h2></div>
            <div className="sheet-val" style={{ color: sel.color }}>{sel.value}<small> {sel.unit}</small></div></div>
          <p>{sel.meaning}</p>
          <div className="rangebar" aria-label={`Normal ${sel.low} to ${sel.high} ${sel.unit}, your value ${sel.value}`}>
            <div className="range-band" style={{ left: pct(sel.low ?? dMin), width: `calc(${pct(sel.high ?? dMax)} - ${pct(sel.low ?? dMin)})` }} />
            <div className="range-marker" style={{ left: pct(sel.value), background: sel.color, boxShadow: `0 0 12px ${sel.color}` }} />
          </div>
          <div className="range-labels"><span>{sel.low ?? '—'}</span>
            <span>Normal {sel.low ?? '—'}–{sel.high ?? '—'} {sel.unit}</span><span>{sel.high ?? '—'}</span></div>
          <div className="row">{markers.map((m) => (
            <button key={m.id} className="ghost" style={{ borderColor: m.color, color: '#EAF4FF' }}
              onClick={() => selectOrgan(m.id)}>{m.organ}</button>))}</div>
        </div>
      </section>

      <h1>🩺 Medical Report Intelligence</h1>
      <p className="sub">Report ke levels simple language me — kya dikkat ho sakti hai, kyun badha/gata, control kaise kare.</p>
      <p className="disclaimer"><small>⚠️ Ye educational tool hai, <b>diagnosis nahi</b>. Possible reasons diye jaate hain — doctor se confirm karo.
        Critical value par turant doctor/emergency. Dawai/dose kabhi khud se mat badlo.</small></p>

      <div className="card"><b>1) Report PDF / photo upload karo</b><br />
        <small>PDF se text auto niklega; photo ke liye server par OCR chahiye.
          Values pehle dikhengi — <b>confirm karke</b> hi aage badho, auto-analysis nahi hota.</small>
        <div className="row">
          <input type="file" ref={fileRef} accept=".pdf,image/*" />
          <button disabled={busy === 'upload'} onClick={uploadFile}>Upload karke values nikalo</button>
        </div>
        {uploadMsg && <small>{uploadMsg}</small>}
      </div>

      <div className="card"><b>Ya report text paste karo</b> <small>(PDF se copy, ya photo ka OCR text)</small>
        <textarea value={text} onChange={(e) => setText(e.target.value)}
          placeholder={'Hemoglobin 10.2 g/dL\nFasting Blood Sugar 118 mg/dL\nTSH 6.8 ...'} />
        <div className="row">
          <button disabled={busy === 'parse'} onClick={() => parseText()}>Values nikalo</button>
          <button className="ghost" onClick={demo}>Demo report try karo</button>
        </div>
        {confirmMsg && <small>{confirmMsg}</small>}
      </div>

      <div className="card"><b>Apni jaankari (range sahi lagega)</b><br />
        <small>Umar/sex se normal range badalta hai (jaise Hb, creatinine). Report par chhapi range phir bhi sabse upar.</small>
        <div className="row">
          <input type="number" min="0" max="120" placeholder="Umar (saal)" style={{ width: 120 }}
            value={age} onChange={(e) => setAge(e.target.value)} />
          <select value={sex} onChange={(e) => setSex(e.target.value)}>
            <option value="">Sex chuno</option>
            <option value="female">Aurat (Female)</option>
            <option value="male">Mard (Male)</option>
          </select>
          <label><small><input type="checkbox" checked={pregnant}
            onChange={(e) => setPregnant(e.target.checked)} /> Pregnancy</small></label>
        </div>
      </div>

      <div className="card"><b>2) Ya manually add karo</b>
        <div className="row">
          <select value={paramId} onChange={(e) => setParamId(e.target.value)}>
            {params.map((p) => (
              <option key={p.id} value={p.id}>{p.category} · {p.name} ({p.unit})</option>
            ))}
          </select>
          <input type="number" step="any" placeholder="value" value={manualVal}
            onChange={(e) => setManualVal(e.target.value)} />
          <button className="ghost" onClick={addManual}>Add</button>
        </div>
        <div className="row">
          {Object.entries(values).length
            ? Object.entries(values).map(([k, v]) => (
              <span key={k} className="badge borderline picked" title="Hatane ke liye click karo"
                onClick={() => setValues((prev) => { const n = { ...prev }; delete n[k]; return n })}>
                {nameOf(k)}: {v} ✕
              </span>))
            : <small>Abhi koi value nahi</small>}
        </div>
        <div className="row">
          <button disabled={busy === 'analyze'} onClick={run}>Report samjhao →</button>
          <button className="ghost" onClick={saveReport}>Save (trend ke liye)</button>
        </div>
      </div>

      {result && (
        <div>
          {result.urgent.length > 0 && (
            <div className="urgent">🚨 Critical: {result.urgent.join(', ')} — turant doctor/emergency se sampark karo.</div>)}
          <div className="card"><b>Overview:</b> 🔴 Critical {result.counts.critical} · 🟠 Dhyaan do {result.counts.attention} · 🟡 Borderline {result.counts.borderline} · 🟢 Normal {result.counts.normal}</div>
          {result.cards.map((c) => (
            <div className="card" key={c.id}>
              <b>{c.name}</b> — {c.value} {c.unit}{' '}
              <span className={`badge ${c.severity}`}>{c.status.replace('_', ' ')}</span>{' '}
              <small>Normal: {c.ref_low ?? '—'} – {c.ref_high ?? '—'} {c.unit}
                {c.range_profile ? ` (${c.range_profile} range)` : ''}{trend(c)}</small>
              <p>{c.meaning}</p>
              {c.possible_reasons.length > 0 && (<>
                <b>Possible reasons:</b>
                <ul>{c.possible_reasons.map((x, i) => <li key={i}>{x}</li>)}</ul></>)}
              {c.severity !== 'normal' && (<>
                <b>Control kaise kare:</b>
                <ul>{c.control.map((x, i) => <li key={i}>{x}</li>)}</ul></>)}
            </div>
          ))}
          <p><small>{result.disclaimer}</small></p>
        </div>
      )}

      <div className="card"><b>3) Prescription samjho</b><br />
        <small>Dawai kis kaam ki hai aur timing code (1-0-1, BD, HS…) ka matlab.
          <b> Dose yahan nahi bataya jata</b> — doctor ki likhi dose/timing hi follow karo.</small>
        <div className="row">
          <input type="file" ref={rxFileRef} accept=".pdf,image/*" />
          <button disabled={busy === 'rxupload'} onClick={uploadRx}>Photo/PDF se padho (OCR)</button>
        </div>
        <small>OCR text neeche aayega — <b>dawai ke naam paper se mila ke confirm karo</b>, haath ki likhai galat padh sakta hai.</small>
        <textarea value={rxText} onChange={(e) => setRxText(e.target.value)}
          placeholder={'Tab Dolo 1-0-1 khane ke baad\nTab Pantocid OD subah\nTab Telma OD'} />
        <div className="row">
          <button disabled={busy === 'rx'} onClick={explainRx}>Prescription samjhao</button>
        </div>
        {rxMsg && <small>{rxMsg}</small>}
        {rxResult && (
          <div>
            {rxResult.medicines.length
              ? rxResult.medicines.map((m, i) => (
                <div className="card" key={i}>
                  <b>{m.medicine}</b> <small>({m.matched_as})</small>
                  <p>{m.purpose}</p>
                  <p><b>Timing:</b> {m.general_timing}</p>
                  {m.timing_codes_on_prescription.length > 0 &&
                    <p><b>Prescription code:</b> {m.timing_codes_on_prescription.join(' · ')}</p>}
                  {m.cautions.length > 0 && (<>
                    <b>Dhyaan do:</b>
                    <ul>{m.cautions.map((x, j) => <li key={j}>{x}</li>)}</ul></>)}
                </div>))
              : <small>Koi jaani-pehchani dawai nahi mili — naam doctor/pharmacist se confirm karo.</small>}
            <p><small>{rxResult.note}<br />{rxResult.disclaimer}</small></p>
          </div>
        )}
      </div>

      <p><small>⚠️ Ye educational tool hai, diagnosis nahi. Possible reasons diye jaate hain — doctor se confirm karo.
        Critical value par turant doctor/emergency. Dawai/dose kabhi khud se mat badlo.</small></p>
    </div>
  )
}
