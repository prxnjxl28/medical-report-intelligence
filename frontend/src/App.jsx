import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, validateFile } from './api.js'
import { isImageFile, recognizePhoto, recognizeHandwriting } from './ocr.js'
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
CRP 42 mg/L
BP 138/88 mmHg
SpO2 97 %`

const STATUS = { normal: '#3EE6C4', borderline: '#FFB454', attention: '#FF6B7A', critical: '#FF6B7A' }
// Organ anchors on the particle body. Systemic markers (CRP, ESR, WBC…)
// deliberately get NO organ spot — they glow across the whole body.
const ORGANS = {
  blood: { pos: [.17, .82, .24], labelPos: [1.05, 1.22, 0] },
  pancreas: { pos: [-.14, .30, .21], labelPos: [-1.08, .02, 0] },
  liver: { pos: [.22, .48, .20], labelPos: [1.08, .62, 0] },
  kidney: { pos: [-.20, .18, .16], labelPos: [-1.08, -.28, 0] },
  heart: { pos: [-.12, .88, .24], labelPos: [-1.08, 1.18, 0] },
  thyroid: { pos: [0, 1.34, .16], labelPos: [1.02, 1.52, 0] },
  bone: { pos: [.16, -.95, .14], labelPos: [1.02, -1.15, 0] },
  wholeBody: { pos: [.74, -.48, .05], labelPos: [1.12, -.92, 0], whole: true },
}
const WHOLE = ['crp', 'esr', 'wbc', 'procalcitonin', 'il6', 'ferritin']
function organFor(c) {
  const id = c.id.toLowerCase(), cat = (c.category || '').toLowerCase()
  if (WHOLE.some((w) => id.includes(w))) return 'wholeBody'
  if (/glucose|sugar|hba1c|insulin/.test(id)) return 'pancreas'
  if (/sgpt|sgot|alt|ast|bilirubin|albumin|alp|ggt|liver/.test(id + cat)) return 'liver'
  if (/creatinine|urea|egfr|kidney|urine/.test(id + cat)) return 'kidney'
  if (/tsh|t3|t4|thyroid/.test(id + cat)) return 'thyroid'
  if (/cholesterol|ldl|hdl|triglyceride|bp_|troponin|bnp|heart|lipid/.test(id + cat)) return 'heart'
  if (/vitamin_d|calcium|phosphorus|pth|bone/.test(id + cat)) return 'bone'
  return 'blood'
}

export default function App() {
  const { t } = useTranslation()
  const [screen, setScreen] = useState('home') // home | report | prescription
  const [step, setStep] = useState(1) // 1 add, 2 profile, 3 confirm, 4 results
  const [params, setParams] = useState([])
  const [values, setValues] = useState({})
  const [sources, setSources] = useState({})
  const [ranges, setRanges] = useState({}) // printed reference ranges from the report
  const [text, setText] = useState('')
  const [msg, setMsg] = useState('')
  const [age, setAge] = useState('')
  const [sex, setSex] = useState('')
  const [pregnant, setPregnant] = useState(false)
  const [paramId, setParamId] = useState('')
  const [manualVal, setManualVal] = useState('')
  const [result, setResult] = useState(null)
  const [view, setView] = useState('body')
  const [selectedId, setSelectedId] = useState(null)
  const [sheetH, setSheetH] = useState(440)
  const [focusId, setFocusId] = useState(null)
  const [rxText, setRxText] = useState('')
  const [rxMsg, setRxMsg] = useState('')
  const [rxResult, setRxResult] = useState(null)
  const [rxHandwriting, setRxHandwriting] = useState(true) // doctor handwriting mode
  const [rxSuggestions, setRxSuggestions] = useState([]) // confirm-first name recovery
  const [rxLowWords, setRxLowWords] = useState([]) // OCR words read with low confidence
  const [busy, setBusy] = useState('')
  const [ocrPct, setOcrPct] = useState(null) // on-device photo OCR progress
  const ageNum = age === '' ? null : Number(age)
  const ageInvalid = ageNum !== null && (!Number.isFinite(ageNum) || ageNum < 0 || ageNum > 120)
  const [consent, setConsent] = useState(false)
  const [rxConsent, setRxConsent] = useState(false)
  const [savedExists, setSavedExists] = useState(
    () => { try { return !!localStorage.getItem('mri_prev') } catch { return false } })
  const fileRef = useRef(null), rxFileRef = useRef(null), dragRef = useRef(null)
  const reducedMotion = useMemo(
    () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches, [])

  useEffect(() => {
    api.params().then((ps) => { setParams(ps); if (ps.length) setParamId(ps[0].id) })
      .catch(() => setMsg(t('add.apiError')))
  }, [t])

  const nameOf = (id) => (params.find((p) => p.id === id) || {}).name || id
  const unitOf = (id) => (params.find((p) => p.id === id) || {}).unit || ''
  // Never mix one report's values or profile into the next one.
  const resetReport = () => { setValues({}); setSources({}); setRanges({}); setText(''); setMsg(''); setResult(null); setAge(''); setSex(''); setPregnant(false); setFocusId(null) }
  const merge = (v, s, r) => { setValues((p) => ({ ...p, ...(v || {}) })); setSources((p) => ({ ...p, ...(s || {}) })); setRanges((p) => ({ ...p, ...(r || {}) })) }
  const removeValue = (k) => { setValues((p) => { const n = { ...p }; delete n[k]; return n }); setSources((p) => { const n = { ...p }; delete n[k]; return n }); setRanges((p) => { const n = { ...p }; delete n[k]; return n }) }

  async function parseText(txt = text) {
    setBusy('parse')
    try {
      const d = await api.parse(txt); merge(d.values, d.sources, d.ranges)
      setMsg(`${t('add.valuesFound', { count: Object.keys(d.values || {}).length })} ${t('add.confirmNote')}`)
    } catch { setMsg(t('add.apiError')) } finally { setBusy('') }
  }
  async function uploadFile() {
    const f = fileRef.current?.files[0]
    if (!f) return setMsg(t('add.chooseFile'))
    if (!consent) return setMsg(t('privacy.consentNeeded'))
    const bad = validateFile(f)
    if (bad) return setMsg(t(bad === 'tooLarge' ? 'privacy.fileTooLarge' : 'privacy.fileType'))
    setBusy('upload')
    try {
      // Photo: read it on this device first — only the extracted text
      // is sent for parsing. Server upload is only a fallback.
      if (isImageFile(f)) {
        try {
          setOcrPct(0)
          const ocrText = await recognizePhoto(f, (p) => setOcrPct(Math.round(p * 100)))
          setOcrPct(null)
          if (ocrText) {
            setText(ocrText)
            const d = await api.parse(ocrText)
            merge(d.values, d.sources, d.ranges)
            const n = Object.keys(d.values || {}).length
            if (n) return setMsg(`${t('add.valuesFound', { count: n })} ${t('privacy.ocrOnDevice')} ${t('add.confirmNote')}`)
          }
        } catch { setOcrPct(null) /* fall through to server upload */ }
      }
      const d = await api.upload(f, consent)
      if (d.code === 'rate_limited') return setMsg(t('privacy.rateLimited'))
      if (d.error) return setMsg(d.error)
      if (d.text) setText(d.text)
      merge(d.values, d.sources, d.ranges)
      const n = Object.keys(d.values || {}).length
      setMsg(n
        ? `${t('add.valuesFound', { count: n })} ${d.warning || ''} ${t('add.confirmNote')}`
        : (d.warning || t('privacy.ocrFailed')))
    } catch { setMsg(t('add.apiError')) } finally {
      setBusy('')
      if (fileRef.current) fileRef.current.value = '' // drop the file from the page
    }
  }
  function addManual() {
    const v = parseFloat(manualVal)
    if (paramId && !isNaN(v)) { merge({ [paramId]: v }, { [paramId]: '' }); setRanges((p) => { const n = { ...p }; delete n[paramId]; return n }); setManualVal('') }
  }
  // Analysis runs ONLY from the confirm step, after the user checks values.
  async function analyse() {
    if (ageInvalid) return setMsg(t('profile.ageError'))
    setBusy('analyze')
    try {
      // Printed reference ranges take priority over typical ranges.
      const payload = Object.fromEntries(Object.entries(values).map(([k, v]) =>
        [k, ranges[k] ? { value: v, ref_low: ranges[k].ref_low ?? null, ref_high: ranges[k].ref_high ?? null } : v]))
      const r = await api.analyze(payload, ageNum, sex || null, pregnant)
      setResult(r); setSelectedId(r.cards[0]?.id || null); setFocusId(null); setMsg(''); setStep(4)
    } catch { setMsg(t('add.apiError')) } finally { setBusy('') }
  }
  async function uploadRx() {
    const f = rxFileRef.current?.files[0]
    if (!f) return setRxMsg(t('prescription.chooseFile'))
    if (!rxConsent) return setRxMsg(t('privacy.consentNeeded'))
    const bad = validateFile(f)
    if (bad) return setRxMsg(t(bad === 'tooLarge' ? 'privacy.fileTooLarge' : 'privacy.fileType'))
    setBusy('rxupload')
    try {
      // Photo: on-device OCR first; names are shown for checking and
      // nothing is explained until the user taps Explain.
      if (isImageFile(f)) {
        try {
          setOcrPct(0)
          // Handwriting mode: multi-pass OCR, best-confidence pass wins.
          // Either way the text is shown for checking and nothing is
          // explained until the user confirms names and taps Explain.
          const read = rxHandwriting
            ? await recognizeHandwriting(f, (p) => setOcrPct(Math.round(p * 100)))
            : { text: await recognizePhoto(f, (p) => setOcrPct(Math.round(p * 100))), lowWords: [] }
          setOcrPct(null)
          if (read.text) {
            setRxText(read.text); setRxResult(null); setRxLowWords(read.lowWords || [])
            await loadRxSuggestions(read.text)
            return setRxMsg(`${t('prescription.ocrDone')} ${t('privacy.ocrOnDevice')}`)
          }
        } catch { setOcrPct(null) /* fall through to server upload */ }
      }
      const d = await api.prescriptionUpload(f, rxConsent)
      if (d.code === 'rate_limited') return setRxMsg(t('privacy.rateLimited'))
      if (d.error) return setRxMsg(d.error)
      if (d.text) { setRxText(d.text); await loadRxSuggestions(d.text) }
      setRxResult(null) // names must be checked before explaining
      setRxMsg(d.text
        ? `${t('prescription.medicinesFound', { count: d.count ?? 0 })} ${d.warning || ''}`
        : (d.warning || t('privacy.ocrFailed')))
    } catch { setRxMsg(t('add.apiError')) } finally {
      setBusy('')
      if (rxFileRef.current) rxFileRef.current.value = ''
    }
  }
  // Near-miss medicine names from handwriting OCR: suggestions only.
  // Nothing is corrected or explained until the user confirms a name
  // against the paper prescription.
  async function loadRxSuggestions(text) {
    try {
      const d = await api.prescriptionSuggest(text)
      setRxSuggestions(d.suggestions || [])
    } catch { setRxSuggestions([]) }
  }
  function acceptRxSuggestion(sug) {
    setRxText((prev) => prev.replace(sug.read_as, sug.use_text || sug.suggestion))
    setRxSuggestions((prev) => prev.filter((x) => x !== sug))
    setRxResult(null)
  }
  async function explainRx() {
    setBusy('rx')
    try { setRxResult(await api.prescription(rxText)) }
    catch { setRxMsg(t('add.apiError')) } finally { setBusy('') }
  }

  const prev = useMemo(() => { try { return JSON.parse(localStorage.getItem('mri_prev') || '{}') } catch { return {} } }, [result])
  const trend = (c) => prev[c.id] == null ? ''
    : c.value > prev[c.id] ? ` ↑ ${t('results.previously', { value: prev[c.id] })}`
    : c.value < prev[c.id] ? ` ↓ ${t('results.previously', { value: prev[c.id] })}`
    : ` = ${t('results.unchanged')}`
  const statusLabel = (c) => t(`results.${{ normal: 'normal', borderline: 'borderline', attention: 'attention', critical: 'critical' }[c.severity]}`)
    + (c.status?.endsWith('_low') ? ` · ${t('results.low')}` : c.status?.endsWith('_high') ? ` · ${t('results.high')}` : '')

  function deleteSaved() {
    try { localStorage.removeItem('mri_prev') } catch { /* already gone */ }
    setSavedExists(false)
    setMsg(t('privacy.deleted'))
  }
  // One dot per organ (not one per test): colour = worst severity in the
  // organ, label carries the test count, tapping lists that organ's tests.
  const markers = useMemo(() => {
    if (!result) return []
    const order = { critical: 0, attention: 1, borderline: 2, normal: 3 }
    const groups = new Map()
    for (const c of result.cards) {
      const organ = organFor(c)
      if (!groups.has(organ)) groups.set(organ, [])
      groups.get(organ).push(c)
    }
    return [...groups.entries()].map(([organ, cards]) => {
      const base = ORGANS[organ]
      const worst = [...cards].sort((a, b) => order[a.severity] - order[b.severity])[0]
      return { id: organ, organ: t(`markers.${organ}`), whole: !!base.whole,
        pos: base.pos, side: base.labelPos[0] < 0 ? 'left' : 'right',
        count: cards.length, cardIds: cards.map((c) => c.id),
        name: cards.map((c) => c.name).join(', '),
        color: STATUS[worst.severity] || '#EAF4FF' }
    })
  }, [result, t])
  const selCard = result?.cards.find((c) => c.id === selectedId) || result?.cards[0]
  const selMarker = selCard ? markers.find((m) => m.id === organFor(selCard)) || null : null
  const organCards = selCard && result
    ? result.cards.filter((c) => organFor(c) === organFor(selCard)) : []

  const rangeBar = (c) => {
    const span = (c.ref_high ?? c.value) - (c.ref_low ?? 0) || 1
    const dMin = Math.min(c.ref_low ?? c.value, c.value) - span * .6
    const dMax = Math.max(c.ref_high ?? c.value, c.value) + span * .6
    const pct = (v) => `${Math.max(0, Math.min(100, ((v - dMin) / (dMax - dMin)) * 100))}%`
    return (
      <div>
        <div className="rangebar" role="img"
          aria-label={`${t('results.normalRange', { low: c.ref_low ?? '—', high: c.ref_high ?? '—', unit: c.unit })}. ${c.value} ${c.unit}. ${statusLabel(c)}`}>
          <div className="range-band" style={{ left: pct(c.ref_low ?? dMin), width: `calc(${pct(c.ref_high ?? dMax)} - ${pct(c.ref_low ?? dMin)})` }} />
          <div className="range-marker" style={{ left: pct(c.value), background: STATUS[c.severity], boxShadow: `0 0 12px ${STATUS[c.severity]}` }} />
        </div>
        {/* Edge numbers sit exactly at the ends of the green normal band,
            not at the ends of the whole bar. */}
        <div className="range-labels">
          {c.ref_low != null && (
            <span className="range-edge" style={{ left: pct(c.ref_low) }}>{c.ref_low}</span>)}
          {c.ref_high != null && (
            <span className="range-edge" style={{ left: pct(c.ref_high) }}>{c.ref_high}</span>)}
        </div>
        <div className="range-caption"><small>
          {t('results.normalRange', { low: c.ref_low ?? '—', high: c.ref_high ?? '—', unit: c.unit })}
          {c.range_profile ? ` (${c.range_profile === 'printed' ? t('results.printedRange') : t('results.rangeProfile', { profile: c.range_profile })})` : ''}
        </small></div>
      </div>)
  }
  const cardDetail = (c) => (
    <div key={c.id}>
      <p>{c.meaning}</p>
      {organFor(c) === 'wholeBody' && <p><small>{t('results.wholeBodyHelp')}</small></p>}
      {c.possible_reasons?.length > 0 && (<><b>{t('results.possibleReasons')}</b>
        <ul>{c.possible_reasons.map((x, i) => <li key={i}>{x}</li>)}</ul></>)}
      {c.severity !== 'normal' && c.control?.length > 0 && (<><b>{t('results.nextSteps')}</b>
        <ul>{c.control.map((x, i) => <li key={i}>{x}</li>)}</ul></>)}
      {c.rag?.text && (<><b>{t('results.ragTitle')}</b>
        <p>{c.rag.text}</p>
        <small>{t('results.ragSources')}: {c.rag.citations.map(x => `[${x.n}] ${x.title}`).join(' · ')}</small></>)}
      <b>{t('results.sourceLine')}</b>
      <p><small>{sources[c.id] || t('results.noSource')}</small></p>
    </div>)

  const safety = (
    <div className="disclaimer" role="note"><b>{t('safety.title')}.</b> {t('safety.body')}</div>)
  const topBar = (back) => (
    <header className="topbar">
      <button className="ghost" onClick={back}>← {t('app.back')}</button>
      <span className="brand">{t('app.name')}</span>
    </header>)

  if (screen === 'home') return (
    <main className="wrap home">
      <header className="topbar home-topbar"><span className="brand">{t('app.name')}</span></header>
      <h1 className="hero-h">{t('app.headline')}</h1>
      <p className="hero-sub">{t('app.tagline')}</p>
      <div className="home-body" aria-label={t('home.bodyHint')}>
        <Body3D markers={[]} reducedMotion={reducedMotion} autoRotate
          loadingLabel={t('app.bodyLoading')} />
      </div>
      {savedExists && (
        <p className="home-saved"><small>{t('home.savedTrend')} {t('privacy.savedNote')}</small>{' '}
          <button className="text-link" onClick={deleteSaved}>{t('privacy.deleteSaved')}</button></p>)}
      {msg && screen === 'home' && <p role="status"><small>{msg}</small></p>}
      <div className="choices">
        <button className="choice" onClick={() => { resetReport(); setScreen('report'); setStep(1) }}>
          <b>{t('home.report')}</b><span>{t('home.reportHelp')}</span></button>
        <button className="choice" onClick={() => setScreen('prescription')}>
          <b>{t('home.prescription')}</b><span>{t('home.prescriptionHelp')}</span></button>
      </div>
      <button className="text-link" onClick={() => { resetReport(); setScreen('report'); setStep(1); setText(DEMO); parseText(DEMO) }}>
        {t('home.sample')}</button>
      {safety}
    </main>)

  if (screen === 'prescription') return (
    <main className="wrap">
      {topBar(() => setScreen('home'))}
      <h1>{t('prescription.title')}</h1>
      <p className="sub">{t('prescription.help')}</p>
      <p className="disclaimer"><b>{t('safety.title')}.</b> {t('safety.noDose')}</p>
      <section className="card"><b>{t('prescription.uploadTitle')}</b>
        <p><small>{t('prescription.uploadHelp')}</small></p>
        <div className="row">
          <label className="check"><input type="checkbox" checked={rxConsent}
            onChange={(e) => setRxConsent(e.target.checked)} /> <small>{t('privacy.consent')}</small></label>
          <label className="check"><input type="checkbox" checked={rxHandwriting}
            onChange={(e) => setRxHandwriting(e.target.checked)} /> <small>{t('prescription.handwriting')}</small></label>
          <input type="file" ref={rxFileRef} accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.bmp,.tif,.tiff,.heic,.heif" aria-label={t('prescription.uploadTitle')} />
          <button disabled={busy === 'rxupload' || !rxConsent} onClick={uploadRx}>{busy === 'rxupload' && ocrPct !== null ? t('privacy.ocrReading', { pct: ocrPct }) : t('prescription.upload')}</button>
        </div>
        {rxMsg && <p role="status"><small>{rxMsg}</small></p>}
      </section>
      <section className="card"><b>{t('prescription.textTitle')}</b>
        <textarea value={rxText} onChange={(e) => setRxText(e.target.value)}
          placeholder={t('prescription.placeholder')} aria-label={t('prescription.textTitle')} />
        <div className="row">
          <button disabled={busy === 'rx' || !rxText.trim()} onClick={explainRx}>{t('prescription.explain')}</button>
          <button disabled={!rxText.trim()} onClick={() => loadRxSuggestions(rxText)}>{t('prescription.checkNames')}</button>
        </div>
        {rxLowWords.length > 0 && (
          <p><small>{t('prescription.lowConfidence', { words: rxLowWords.join(', ') })}</small></p>)}
        {rxSuggestions.length > 0 && (
          <div>
            <p><small>{t('prescription.suggestionsHelp')}</small></p>
            {rxSuggestions.map((sug, i) => (
              <div className="row" key={i}>
                <small>{t('prescription.readAs', { read: sug.read_as, suggestion: sug.suggestion })}
                  {sug.ambiguous ? ` ${t('prescription.ambiguous', { alternatives: sug.alternatives.join(', ') })}` : ''}</small>
                <button onClick={() => acceptRxSuggestion(sug)}>{t('prescription.useName', { suggestion: sug.suggestion })}</button>
                <button onClick={() => setRxSuggestions((prev) => prev.filter((x) => x !== sug))}>{t('prescription.keepName')}</button>
              </div>))}
          </div>)}
      </section>
      {rxResult && (
        <section>
          {rxResult.medicines.length
            ? rxResult.medicines.map((m, i) => (
              <article className="card" key={i}>
                <b>{m.medicine}</b> <small>({m.matched_as})</small>
                <p>{m.purpose}</p>
                <p><b>{t('prescription.timing')}:</b> {m.general_timing}</p>
                {m.timing_codes_on_prescription.length > 0 &&
                  <p><b>{t('prescription.codeOnPrescription')}:</b> {m.timing_codes_on_prescription.join(' · ')}</p>}
                {m.cautions.length > 0 && (<><b>{t('prescription.cautions')}</b>
                  <ul>{m.cautions.map((x, j) => <li key={j}>{x}</li>)}</ul></>)}
              </article>))
            : <p><small>{t('prescription.noneFound')}</small></p>}
          <p><small>{rxResult.note}<br />{rxResult.disclaimer}</small></p>
        </section>)}
      {safety}
    </main>)

  // Report flow — one step per screen.
  const stepNames = ['add', 'profile', 'confirm', 'results']
  return (
    <main className="wrap">
      {topBar(() => step > 1 && step < 4 ? setStep(step - 1) : setScreen('home'))}
      <nav className="steps" aria-label={t('steps.stepOf', { step })}>
        {stepNames.map((s, i) => (
          <span key={s} className={i + 1 === step ? 'step on' : 'step'} aria-current={i + 1 === step ? 'step' : undefined}>
            {i + 1}. {t(`steps.${s}`)}</span>))}
      </nav>
      {msg && step < 4 && <p role="status"><small>{msg}</small></p>}

      {step === 1 && (<>
        <h1>{t('add.title')}</h1>
        <section className="card"><b>{t('add.uploadTitle')}</b>
          <p><small>{t('add.uploadHelp')}</small></p>
          <label className="check"><input type="checkbox" checked={consent}
            onChange={(e) => setConsent(e.target.checked)} /> <small>{t('privacy.consent')}</small></label>
          <div className="row">
            <input type="file" ref={fileRef} accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.bmp,.tif,.tiff,.heic,.heif" aria-label={t('add.uploadTitle')} />
            <button disabled={busy === 'upload' || !consent} onClick={uploadFile}>{busy === 'upload' && ocrPct !== null ? t('privacy.ocrReading', { pct: ocrPct }) : t('add.upload')}</button>
          </div>
        </section>
        <section className="card"><b>{t('add.pasteTitle')}</b>
          <p><small>{t('add.pasteHelp')}</small></p>
          <textarea value={text} onChange={(e) => setText(e.target.value)}
            placeholder={t('add.pastePlaceholder')} aria-label={t('add.pasteTitle')} />
          <div className="row">
            <button disabled={busy === 'parse' || !text.trim()} onClick={() => parseText()}>{t('add.readValues')}</button>
            <button className="ghost" onClick={() => { resetReport(); setText(DEMO); parseText(DEMO) }}>{t('add.demo')}</button>
          </div>
        </section>
        <section className="card"><b>{t('add.manualTitle')}</b>
          <div className="row">
            <select value={paramId} onChange={(e) => setParamId(e.target.value)} aria-label={t('add.manualTitle')}>
              {params.map((p) => <option key={p.id} value={p.id}>{p.category} · {p.name} ({p.unit})</option>)}
            </select>
            <input type="number" step="any" placeholder={t('add.value')} value={manualVal}
              onChange={(e) => setManualVal(e.target.value)} aria-label={t('add.value')} />
            <button className="ghost" onClick={addManual}>{t('add.add')}</button>
          </div>
          <div className="row">
            {Object.entries(values).length
              ? Object.entries(values).map(([k, v]) => (
                <button key={k} className="badge picked" aria-label={t('add.remove', { name: nameOf(k) })}
                  onClick={() => removeValue(k)}>
                  {nameOf(k)}: {v} {unitOf(k)} ×</button>))
              : <small>{t('add.noValues')}</small>}
          </div>
        </section>
        <button className="primary" disabled={!Object.keys(values).length}
          onClick={() => setStep(2)}>{t('app.continue')}</button>
        {!Object.keys(values).length && <p><small>{t('add.needValues')}</small></p>}
        {safety}
      </>)}

      {step === 2 && (<>
        <h1>{t('profile.title')}</h1>
        <p className="sub">{t('profile.help')}</p>
        <section className="card">
          <div className="row">
            <label>{t('profile.age')}<br />
              <input type="number" min="0" max="120" step="1" value={age}
                aria-invalid={ageInvalid} aria-describedby={ageInvalid ? 'age-error' : undefined}
                onChange={(e) => setAge(e.target.value)} /></label>
            <label>{t('profile.sex')}<br />
              <select value={sex} onChange={(e) => setSex(e.target.value)}>
                <option value="">{t('profile.chooseSex')}</option>
                <option value="female">{t('profile.female')}</option>
                <option value="male">{t('profile.male')}</option>
              </select></label>
            <label className="check"><input type="checkbox" checked={pregnant}
              onChange={(e) => setPregnant(e.target.checked)} /> {t('profile.pregnant')}</label>
          </div>
          {ageInvalid && <p id="age-error" role="alert"><small>{t('profile.ageError')}</small></p>}
        </section>
        <button className="primary" disabled={ageInvalid} onClick={() => setStep(3)}>{t('app.continue')}</button>
        {safety}
      </>)}

      {step === 3 && (<>
        <h1>{t('confirm.title')}</h1>
        <p className="sub">{t('confirm.help')}</p>
        <section className="card">
          {Object.entries(values).map(([k, v]) => (
            <div className="confirm-row" key={k}>
              <div><b>{nameOf(k)}</b><br />
                <small>{sources[k] ? `${t('confirm.source')}: “${sources[k]}”` : t('confirm.manualSource')}</small>
                {ranges[k] && <><br /><small>{t('confirm.printedRange', { low: ranges[k].ref_low ?? '—', high: ranges[k].ref_high ?? '—', unit: unitOf(k) })}</small></>}</div>
              <label><input type="number" step="any" value={v} aria-label={nameOf(k)}
                onChange={(e) => setValues((p) => ({ ...p, [k]: parseFloat(e.target.value) }))} /> {unitOf(k)}</label>
              <button className="ghost" aria-label={t('add.remove', { name: nameOf(k) })}
                onClick={() => removeValue(k)}>×</button>
            </div>))}
        </section>
        <button className="primary" disabled={busy === 'analyze' || !Object.keys(values).length || !Object.values(values).every(Number.isFinite)} onClick={analyse}>
          {busy === 'analyze' ? t('confirm.analysing') : t('confirm.analyse')}</button>
        {safety}
      </>)}

      {step === 4 && result && (<>
        <h1>{t('results.title')}</h1>
        {result.urgent.length > 0 && (
          <div className="urgent" role="alert">{t('results.urgent', { names: result.urgent.join(', ') })}</div>)}
        <div className="card"><b>{t('results.overview')}:</b>{' '}
          <span className="badge critical">{t('results.critical')} {result.counts.critical}</span>{' '}
          <span className="badge attention">{t('results.attention')} {result.counts.attention}</span>{' '}
          <span className="badge borderline">{t('results.borderline')} {result.counts.borderline}</span>{' '}
          <span className="badge normal">{t('results.normal')} {result.counts.normal}</span></div>
        <div className="row" role="tablist" aria-label={t('results.title')}>
          <button className={view === 'body' ? '' : 'ghost'} onClick={() => setView('body')}>{t('results.bodyView')}</button>
          <button className={view === 'list' ? '' : 'ghost'} onClick={() => setView('list')}>{t('results.listView')}</button>
        </div>

        {view === 'body' && selCard && (
          <section className="hero">
            <p className="hero-sub">{t('results.dragHint')}</p>
            <div className="hero-canvas">
              <Body3D markers={markers} selected={selMarker} focus={markers.find((m) => m.id === focusId) || null} reducedMotion={reducedMotion}
                loadingLabel={t('app.bodyLoading')}
                onSelect={(m) => { if (m) { setSelectedId(m.cardIds[0]); setFocusId(m.id); setSheetH((h) => Math.max(h, 440)) } else setFocusId(null) }} />
            </div>
            <div className="sheet" style={{ height: sheetH }}>
              <div className="sheet-handle" role="slider" aria-label={t('results.dragSheet')}
                aria-valuenow={sheetH} tabIndex={0}
                onKeyDown={(e) => setSheetH((h) => Math.max(220, Math.min(680, h + (e.key === 'ArrowUp' ? 40 : e.key === 'ArrowDown' ? -40 : 0))))}
                onPointerDown={(e) => { dragRef.current = { y: e.clientY, h: sheetH }; e.currentTarget.setPointerCapture(e.pointerId) }}
                onPointerMove={(e) => { if (dragRef.current) setSheetH(Math.max(220, Math.min(680, dragRef.current.h + dragRef.current.y - e.clientY))) }}
                onPointerUp={() => { dragRef.current = null }} />
              <div className="sheet-head"><div>
                <small style={{ color: STATUS[selCard.severity] }}>{t(`markers.${organFor(selCard)}`)} · {statusLabel(selCard)}</small>
                <h2>{selCard.name}</h2></div>
                <div className="sheet-val" style={{ color: STATUS[selCard.severity] }}>
                  {selCard.value}<small> {selCard.unit}</small></div></div>
              <small>{trend(selCard)}</small>
              {rangeBar(selCard)}
              {cardDetail(selCard)}
              {organCards.length > 1 && (
                <div className="organ-tests" aria-label={t(`markers.${organFor(selCard)}`)}>
                  {organCards.map((c) => (
                    <button key={c.id} className="ghost" style={{ borderColor: STATUS[c.severity] }}
                      aria-pressed={c.id === selCard.id} onClick={() => setSelectedId(c.id)}>
                      {c.name}: {c.value} {c.unit} · {statusLabel(c)}</button>))}
                </div>)}
            </div>
          </section>)}

        {view === 'list' && result.cards.map((c) => (
          <article className="card" key={c.id}>
            <b>{c.name}</b> — {c.value} {c.unit}{' '}
            <span className={`badge ${c.severity}`}>{statusLabel(c)}</span>
            <small>{trend(c)}</small>
            {rangeBar(c)}
            {cardDetail(c)}
          </article>))}

        <p><small>{result.disclaimer}</small></p>
        <div className="row">
          <button className="ghost" onClick={() => { localStorage.setItem('mri_prev', JSON.stringify(values)); setSavedExists(true); setMsg(t('results.saved')) }}>
            {t('results.save')}</button>
          {savedExists && (
            <button className="ghost" onClick={deleteSaved}>{t('privacy.deleteSaved')}</button>)}
          <button className="ghost" onClick={() => { setResult(null); setValues({}); setSources({}); setRanges({}); setText(''); setStep(1) }}>
            {t('results.startAgain')}</button>
        </div>
        {msg && <p role="status"><small>{msg}</small></p>}
        {safety}
      </>)}
    </main>)
}
