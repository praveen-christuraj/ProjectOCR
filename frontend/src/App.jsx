import { useCallback, useEffect, useRef, useState } from 'react'
import {
  deleteJob, downloadUrl, fetchEngines, fetchHealth, fetchJob, fetchJobs,
  fetchSample, pagePreviewUrl, uploadAndExtract,
} from './lib/api.js'

const ENGINE_META = {
  auto: { icon: '✨', name: 'Auto', desc: 'Smart-picks the best engine. Uses native text if available, else Paddle → Tesseract → Rapid.', best: 'Recommended for most PDFs' },
  paddle: { icon: '🐼', name: 'PaddleOCR', desc: 'PP-OCRv4 deep-learning text detection and recognition.', best: 'Scans and multilingual text' },
  tesseract: { icon: '🔤', name: 'Tesseract', desc: 'Classic fast OCR. Excellent for clean printed text, invoices & forms. 100+ languages.', best: 'Clean scans, speed' },
  both: { icon: '⚖️', name: 'Compare Both', desc: 'Runs Paddle + Tesseract and keeps the higher-confidence result per page.', best: 'Compare engine scores' },
}

const LANGS = [
  ['eng', 'English'], ['hin', 'Hindi'], ['ara', 'Arabic'], ['chi_sim', 'Chinese (Simplified)'],
  ['chi_tra', 'Chinese (Traditional)'], ['fra', 'French'], ['deu', 'German'], ['spa', 'Spanish'],
  ['por', 'Portuguese'], ['rus', 'Russian'], ['jpn', 'Japanese'], ['kor', 'Korean'],
  ['ita', 'Italian'], ['nld', 'Dutch'], ['tur', 'Turkish'], ['vie', 'Vietnamese'],
  ['tha', 'Thai'], ['ind', 'Indonesian'], ['mal', 'Malayalam'], ['tam', 'Tamil'],
  ['tel', 'Telugu'], ['kan', 'Kannada'], ['guj', 'Gujarati'], ['pan', 'Punjabi'],
  ['ben', 'Bengali'], ['mar', 'Marathi'], ['urd', 'Urdu'],
]

const EXPORTS = [
  { fmt: 'docx', icon: '📘', label: 'DOCX', sub: 'Styled Word doc' },
  { fmt: 'xlsx', icon: '📗', label: 'XLSX', sub: 'Multi-sheet Excel' },
  { fmt: 'pdf', icon: '📕', label: 'PDF', sub: 'Searchable PDF' },
  { fmt: 'txt', icon: '📄', label: 'TXT', sub: 'Plain text' },
  { fmt: 'md', icon: '📝', label: 'Markdown', sub: 'Docling-style MD' },
  { fmt: 'json', icon: '🧩', label: 'JSON', sub: 'Structured data' },
  { fmt: 'csv', icon: '📊', label: 'CSV', sub: 'Tables as CSV' },
]

function fmtSize(bytes) {
  if (!bytes) return '0 KB'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function App() {
  const [theme, setTheme] = useState(() => localStorage.getItem('documind-theme') || 'dark')
  const [view, setView] = useState('studio')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [engines, setEngines] = useState([])
  const [health, setHealth] = useState(null)
  const [jobs, setJobs] = useState([])
  const [file, setFile] = useState(null)
  const [dragOver, setDragOver] = useState(false)
  const [options, setOptions] = useState({ engine: 'auto', language: 'eng', dpi: 300, deskew: true, denoise: true, binarize: false, extractTables: true, maxPages: 50 })
  const [jobId, setJobId] = useState(null)
  const [job, setJob] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [tab, setTab] = useState('text')
  const [previewPage, setPreviewPage] = useState(1)
  const [copied, setCopied] = useState(false)
  const fileRef = useRef(null)
  const pollRef = useRef(null)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    localStorage.setItem('documind-theme', theme)
  }, [theme])

  const loadMeta = useCallback(async () => {
    try { setHealth(await fetchHealth()) } catch { /* backend may be starting */ }
    try {
      const e = await fetchEngines()
      setEngines(e.engines || [])
    } catch { /* ignore */ }
    try { setJobs(await fetchJobs()) } catch { /* ignore */ }
  }, [])

  useEffect(() => { loadMeta() }, [loadMeta])

  const pollJob = useCallback((id) => {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = setInterval(async () => {
      try {
        const j = await fetchJob(id)
        setJob(j)
        if (j.status === 'done' || j.status === 'error') {
          clearInterval(pollRef.current)
          setBusy(false)
          loadMeta()
        }
      } catch { /* keep polling */ }
    }, 1200)
  }, [loadMeta])

  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current) }, [])

  const selectFile = (f) => {
    if (!f || busy) return
    const ok = /\.(pdf|png|jpe?g|tiff?|bmp|webp)$/i.test(f.name)
    if (!ok) { setError('Please choose a PDF or image file (PDF, PNG, JPG, TIFF…).'); return }
    setError('')
    setFile(f)
    setJob(null)
    setJobId(null)
  }

  const startExtraction = async () => {
    if (!file || busy) return
    setBusy(true); setError(''); setTab('text'); setPreviewPage(1)
    try {
      const res = await uploadAndExtract(file, options)
      setJobId(res.job_id)
      setJob({ id: res.job_id, status: 'processing', progress: 2, message: 'Queued…', filename: res.filename })
      pollJob(res.job_id)
    } catch (e) {
      setError(e.message || 'Upload failed. Is the backend running?')
      setBusy(false)
    }
  }

  const trySample = async () => {
    setBusy(true); setError('')
    try {
      const res = await fetchSample()
      setJobId(res.job_id)
      setJob({ id: res.job_id, status: 'processing', progress: 2, message: 'Generating sample…', filename: res.filename })
      pollJob(res.job_id)
    } catch (e) {
      setError(e.message || 'Sample failed.')
      setBusy(false)
    }
  }

  const openJob = async (id) => {
    if (pollRef.current) clearInterval(pollRef.current)
    setPreviewPage(1)
    setView('studio')
    setJobId(id)
    try {
      const j = await fetchJob(id)
      setJob(j)
      if (j.status === 'processing' || j.status === 'queued') { setBusy(true); pollJob(id) }
      else setBusy(false)
    } catch { setError('Could not load that job.') }
  }

  const removeJob = async (id, ev) => {
    ev?.stopPropagation()
    await deleteJob(id)
    if (jobId === id) { setJob(null); setJobId(null) }
    loadMeta()
  }

  const copyText = async () => {
    if (!job?.result?.full_text) return
    try { await navigator.clipboard.writeText(job.result.full_text); setCopied(true); setTimeout(() => setCopied(false), 1600) } catch { /* noop */ }
  }

  const result = job?.result
  const stats = result?.stats
  const engineAvail = Object.fromEntries(engines.map(e => [e.id, e.available]))

  return (
    <div className="app">
      {/* ── Sidebar ─────────────────────────────────────────────────────── */}
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">🧠</div>
          <div>
            <div className="brand-name">DocuMind</div>
            <div className="brand-sub">OCR Studio</div>
          </div>
        </div>
        <nav className="nav">
          <button className={`nav-btn ${view === 'studio' ? 'active' : ''}`} onClick={() => { setView('studio'); setSidebarOpen(false) }}>
            <span className="ico">🏠</span> Studio
          </button>
          <button className={`nav-btn ${view === 'engines' ? 'active' : ''}`} onClick={() => { setView('engines'); setSidebarOpen(false) }}>
            <span className="ico">⚙️</span> Engines
          </button>
          <button className={`nav-btn ${view === 'history' ? 'active' : ''}`} onClick={() => { setView('history'); setSidebarOpen(false) }}>
            <span className="ico">🕘</span> History <span style={{ marginLeft: 'auto', fontSize: 12, color: 'var(--ink-3)' }}>{jobs.length}</span>
          </button>
        </nav>

        <div className="side-section">
          <div className="side-title">OCR Engines</div>
          {engines.length === 0 && <div style={{ fontSize: 13, color: 'var(--ink-3)' }}>Checking…</div>}
          {engines.map(e => (
            <div className="engine-row" key={e.id}>
              <span className={`dot ${e.available ? 'on' : 'off'}`} />
              <span>{e.name}</span>
              <span className="ver">{e.version || (e.available ? 'ready' : 'missing')}</span>
            </div>
          ))}
          <button className="btn btn-sm" style={{ width: '100%', marginTop: 10 }} onClick={loadMeta}>↻ Refresh status</button>
        </div>

        <div className="side-section" style={{ flex: 1 }}>
          <div className="side-title">Recent Jobs</div>
          {jobs.length === 0 && <div style={{ fontSize: 13, color: 'var(--ink-3)' }}>No extractions yet.<br />Drop a PDF to begin.</div>}
          {jobs.slice(0, 8).map(j => (
            <div key={j.id} className={`history-item ${jobId === j.id ? 'active' : ''}`} onClick={() => openJob(j.id)}>
              <div className="history-name">{j.filename}</div>
              <div className="history-meta">
                <span className={`badge ${j.status}`}>{j.status}</span>
                <span>{new Date(j.created_at).toLocaleDateString()}</span>
                {j.stats && <span>· {j.stats.page_count}p · {j.stats.table_count} tables</span>}
                <button className="btn-ghost" style={{ marginLeft: 'auto', border: 'none', background: 'none', color: 'var(--ink-3)', cursor: 'pointer' }} onClick={(e) => removeJob(j.id, e)} title="Delete">✕</button>
              </div>
            </div>
          ))}
        </div>

        <div className="side-section" style={{ fontSize: 12, color: 'var(--ink-3)', lineHeight: 1.6 }}>
          🔒 Documents stay on this server. Models may download on first use.<br />
          <a href="/api/docs" target="_blank" rel="noreferrer">API docs ↗</a>
        </div>
      </aside>

      {/* ── Main ────────────────────────────────────────────────────────── */}
      <div className="main">
        <header className="topbar">
          <button className="btn btn-sm mobile-menu-btn" onClick={() => setSidebarOpen(!sidebarOpen)}>☰</button>
          <div>
            <h1>{view === 'studio' ? 'PDF OCR Studio' : view === 'engines' ? 'OCR Engines' : 'History'}</h1>
            <div className="crumb">PaddleOCR + Tesseract → TXT · DOCX · XLSX · PDF</div>
          </div>
          <div className="topbar-right">
            <span className={`badge ${health ? 'done' : 'processing'}`}>{health ? '● Backend online' : '● Connecting…'}</span>
            <div className="theme-toggle" role="tablist" aria-label="Theme">
              <button className={theme === 'light' ? 'active' : ''} onClick={() => setTheme('light')}>☀️ Light</button>
              <button className={theme === 'dark' ? 'active' : ''} onClick={() => setTheme('dark')}>🌙 Dark</button>
            </div>
          </div>
        </header>

        <div className="content">
          {view === 'engines' && <EnginesView engines={engines} onRefresh={loadMeta} />}
          {view === 'history' && (
            <HistoryView jobs={jobs} onOpen={openJob} onDelete={removeJob} />
          )}

          {view === 'studio' && (
            <>
              <div className="hero">
                <h2>Turn PDFs into structured data ✨</h2>
                <p>Extract text, headings and tables from scanned or digital PDFs with PaddleOCR &amp; Tesseract — then export to Word, Excel, searchable PDF and more. Documents are processed on your machine.</p>
                <div className="hero-chips">
                  <span className="chip">🐼 PaddleOCR PP-OCRv4</span>
                  <span className="chip">🔤 Tesseract</span>
                  <span className="chip">📊 Table extraction</span>
                  <span className="chip">📘 DOCX · 📗 XLSX · 📕 PDF</span>
                </div>
              </div>

              {stats && (
                <div className="stats-grid">
                  <div className="stat-card"><div className="stat-label">Pages</div><div className="stat-value">{stats.page_count}</div><div className="stat-sub">processed</div></div>
                  <div className="stat-card"><div className="stat-label">Words</div><div className="stat-value">{stats.word_count.toLocaleString()}</div><div className="stat-sub">extracted</div></div>
                  <div className="stat-card"><div className="stat-label">Tables</div><div className="stat-value">{stats.table_count}</div><div className="stat-sub">detected</div></div>
                  <div className="stat-card"><div className="stat-label">Confidence</div><div className="stat-value">{stats.avg_confidence}%</div><div className="stat-sub">engine score*</div></div>
                  <div className="stat-card"><div className="stat-label">Time</div><div className="stat-value">{stats.processing_time_sec}s</div><div className="stat-sub">engine: {result.engine_used}</div></div>
                </div>
              )}

              {error && <div className="alert alert-error">⚠️ {error}</div>}
              {result?.warnings?.length > 0 && (
                <div className="alert alert-warn">
                  <strong>Notes:</strong>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                    {result.warnings.slice(0, 5).map((w, i) => <li key={i}>{w}</li>)}
                  </ul>
                </div>
              )}
              {job?.status === 'error' && <div className="alert alert-error">❌ Extraction failed: {job.error}</div>}

              <div className="grid-2">
                {/* Left: upload + engines */}
                <div>
                  <div className="card">
                    <h3 className="card-title">📤 Upload document</h3>
                    <p className="card-sub">Drag &amp; drop your PDF here, or click to browse. Upload size limit is configured on the server.</p>
                    <div
                      className={`dropzone ${dragOver ? 'drag' : ''}`}
                      role="button" tabIndex={0} aria-label="Choose a document"
                      onKeyDown={(e) => { if (!busy && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); fileRef.current?.click() } }}
                      onClick={() => { if (!busy) fileRef.current?.click() }}
                      onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
                      onDragLeave={() => setDragOver(false)}
                      onDrop={(e) => { e.preventDefault(); setDragOver(false); selectFile(e.dataTransfer.files?.[0]) }}
                    >
                      <div className="big-ico">📄</div>
                      <h3>{file ? 'Change file' : 'Drop your PDF here'}</h3>
                      <p>or click to browse your computer<br />Scanned PDFs, digital PDFs &amp; images supported</p>
                      <div className="formats">
                        <span className="fmt-tag">PDF</span><span className="fmt-tag">PNG</span>
                        <span className="fmt-tag">JPG</span><span className="fmt-tag">TIFF</span>
                      </div>
                    </div>
                    <input ref={fileRef} type="file" accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp" style={{ display: 'none' }} onChange={(e) => selectFile(e.target.files?.[0])} />
                    {file && (
                      <div className="file-chip">
                        <span className="f-ico">📕</span>
                        <div>
                          <div className="f-name">{file.name}</div>
                          <div className="f-size">{fmtSize(file.size)}</div>
                        </div>
                        <button className="f-remove" onClick={() => setFile(null)} title="Remove">✕</button>
                      </div>
                    )}
                    <div style={{ display: 'flex', gap: 10, marginTop: 14, flexWrap: 'wrap' }}>
                      <button className="btn btn-primary btn-block" style={{ flex: 1 }} disabled={!file || busy} onClick={startExtraction}>
                        {busy ? <><span className="spinner" /> Extracting…</> : '⚡ Extract with OCR'}
                      </button>
                      <button className="btn" disabled={busy} onClick={trySample}>🧪 Try sample PDF</button>
                    </div>
                    {job && (job.status === 'processing' || job.status === 'queued') && (
                      <div className="progress-wrap">
                        <div className="progress-bar"><div className="progress-fill" style={{ width: `${job.progress || 5}%` }} /></div>
                        <div className="progress-msg"><span><span className="spinner" />{job.message || 'Processing…'}</span><span>{job.progress || 0}%</span></div>
                      </div>
                    )}
                  </div>

                  <div className="card">
                    <h3 className="card-title">🧠 OCR engine</h3>
                    <p className="card-sub">Choose how text is recognised. Auto is best for most documents.</p>
                    <div className="engine-grid">
                      {Object.entries(ENGINE_META).map(([id, m]) => {
                        const unavailable = (id === 'paddle' && engineAvail.paddle === false) || (id === 'tesseract' && engineAvail.tesseract === false)
                        return (
                          <button key={id} className={`engine-card ${options.engine === id ? 'selected' : ''} ${unavailable ? 'unavailable' : ''}`} onClick={() => setOptions({ ...options, engine: id })}>
                            <div className="e-head">{m.icon} {m.name} <span className={`radio-dot ${options.engine === id ? 'on' : ''}`} /></div>
                            <div className="e-desc">{m.desc}</div>
                            <div className="e-best">{unavailable ? '⚠️ Not installed — will fall back' : `Best for: ${m.best}`}</div>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                </div>

                {/* Right: options */}
                <div className="card">
                  <h3 className="card-title">🎛️ Extraction options</h3>
                  <p className="card-sub">Fine-tune OCR for your document type. The Docker image includes only the English Tesseract pack; Paddle language support varies.</p>
                  <div className="field">
                    <label>Language</label>
                    <select className="select" value={options.language} onChange={(e) => setOptions({ ...options, language: e.target.value })}>
                      {LANGS.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label>Resolution (DPI) — higher = better OCR, slower</label>
                    <div className="seg">
                      {[200, 300, 400].map(d => (
                        <button key={d} className={options.dpi === d ? 'active' : ''} onClick={() => setOptions({ ...options, dpi: d })}>{d}</button>
                      ))}
                    </div>
                  </div>
                  <Toggle label="Deskew" sub="Auto-straighten tilted scans (OCRmyPDF-style)" on={options.deskew} set={(v) => setOptions({ ...options, deskew: v })} />
                  <Toggle label="Denoise" sub="Remove scan noise & speckles" on={options.denoise} set={(v) => setOptions({ ...options, denoise: v })} />
                  <Toggle label="Binarize" sub="High-contrast black/white (helps faint text)" on={options.binarize} set={(v) => setOptions({ ...options, binarize: v })} />
                  <Toggle label="Extract tables" sub="Detect tables → Excel sheets & Word tables" on={options.extractTables} set={(v) => setOptions({ ...options, extractTables: v })} />
                  <div className="field" style={{ marginTop: 14 }}>
                    <label>Max pages</label>
                    <input className="input" type="number" min="1" max="200" value={options.maxPages} onChange={(e) => setOptions({ ...options, maxPages: Number(e.target.value) || 50 })} />
                  </div>
                  <div className="alert alert-info" style={{ marginTop: 6 }}>
                    💡 <strong>Tip:</strong> Digital PDFs (with text layer) extract instantly. Scanned PDFs use OCR — 300 DPI + deskew gives the best balance.
                  </div>
                </div>
              </div>

              {/* ── Result ─────────────────────────────────────────────── */}
              {result && (
                <div className="card">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
                    <h3 className="card-title" style={{ margin: 0 }}>✅ Extraction complete</h3>
                    <span className="badge done">{result.engine_used}</span>
                    <span style={{ fontSize: 13, color: 'var(--ink-2)' }}>{result.filename}</span>
                    <button className="btn btn-sm" style={{ marginLeft: 'auto' }} onClick={copyText}>{copied ? '✓ Copied!' : '📋 Copy text'}</button>
                  </div>

                  <div className="tabs">
                    <button className={`tab-btn ${tab === 'text' ? 'active' : ''}`} onClick={() => setTab('text')}>📝 Text</button>
                    <button className={`tab-btn ${tab === 'tables' ? 'active' : ''}`} onClick={() => setTab('tables')}>📊 Tables <span className="count">{result.tables.length}</span></button>
                    <button className={`tab-btn ${tab === 'preview' ? 'active' : ''}`} onClick={() => setTab('preview')}>🖼️ Preview</button>
                    <button className={`tab-btn ${tab === 'json' ? 'active' : ''}`} onClick={() => setTab('json')}>🧩 JSON</button>
                  </div>

                  {tab === 'text' && <TextView result={result} />}
                  {tab === 'tables' && <TablesView result={result} />}
                  {tab === 'preview' && (
                    <div>
                      <div className="preview-nav">
                        <button className="btn btn-sm" disabled={previewPage <= 1} onClick={() => setPreviewPage(previewPage - 1)}>← Prev</button>
                        <span className="pg">Page {previewPage} / {result.stats.page_count}</span>
                        <button className="btn btn-sm" disabled={previewPage >= result.stats.page_count} onClick={() => setPreviewPage(previewPage + 1)}>Next →</button>
                      </div>
                      <img className="preview-img" src={pagePreviewUrl(jobId, previewPage)} alt={`Page ${previewPage} preview`} />
                    </div>
                  )}
                  {tab === 'json' && <div className="json-view">{JSON.stringify(result, null, 2)}</div>}

                  <h3 className="card-title" style={{ marginTop: 22 }}>⬇️ Export</h3>
                  <p className="card-sub">Download your structured results in any format.</p>
                  <div className="export-grid">
                    {EXPORTS.map(e => (
                      <a key={e.fmt} className="export-btn" href={downloadUrl(jobId, e.fmt)} download>
                        <span className="e-ico">{e.icon}</span>{e.label}<span className="e-sub">{e.sub}</span>
                      </a>
                    ))}
                  </div>
                </div>
              )}

              {!result && !busy && (
                <div className="card empty">
                  <div className="e-ico">🔍</div>
                  <h3>No results yet</h3>
                  <p>Upload a PDF on the left and click <strong>Extract with OCR</strong>.<br />Or try the sample invoice to see tables in action.</p>
                </div>
              )}
            </>
          )}

          <div className="footer">
            DocuMind OCR Studio · PaddleOCR + Tesseract · Inspired by Docling, OCRmyPDF, img2table &amp; MinerU<br />
            <a href="/api/docs" target="_blank" rel="noreferrer">API documentation</a> · Local document processing with Docker
          </div>
        </div>
      </div>
    </div>
  )
}

function Toggle({ label, sub, on, set }) {
  return (
    <div className="toggle-row">
      <div><div className="t-label">{label}</div><div className="t-sub">{sub}</div></div>
      <button className={`switch ${on ? 'on' : ''}`} onClick={() => set(!on)} aria-label={label} />
    </div>
  )
}

function TextView({ result }) {
  return (
    <div>
      {result.pages.map(page => (
        <div key={page.page_number}>
          <div className="page-sep">Page {page.page_number} · {page.engine} · {page.avg_confidence ? `${page.avg_confidence.toFixed(0)}% conf` : ''}</div>
          {page.blocks?.length > 0 ? page.blocks.map((b, i) => {
            if (b.type === 'heading') return <div key={i} className="block-heading">{b.text}</div>
            if (b.type === 'list') return <div key={i} className="block-list">• {b.text}</div>
            if (b.type === 'caption' || b.type === 'table_caption') return <div key={i} className="block-caption">{b.text}</div>
            return <p key={i} className="block-para">{b.text}</p>
          }) : <div className="text-view">{page.text || '(no text found on this page)'}</div>}
        </div>
      ))}
    </div>
  )
}

function TablesView({ result }) {
  if (!result.tables.length) {
    return (
      <div className="empty">
        <div className="e-ico">📊</div>
        <h3>No tables detected</h3>
        <p>This document may not contain ruled tables, or tables are image-based.<br />Try another OCR engine or resolution; complex table layouts may need manual correction.</p>
      </div>
    )
  }
  return (
    <div>
      {result.tables.map((t, idx) => (
        <div key={t.id || idx}>
          <div className="table-meta">
            <h4>Table {idx + 1}</h4>
            <span className="badge done">Page {t.page}</span>
            <span className="badge queued">{t.method}</span>
            <span style={{ fontSize: 12, color: 'var(--ink-3)' }}>{t.rows.length} rows × {t.rows[0]?.length || 0} cols · {t.confidence?.toFixed(0)}% conf</span>
          </div>
          <div className="table-wrap">
            <table className="data">
              <thead><tr>{t.rows[0]?.map((c, j) => <th key={j}>{c || '—'}</th>)}</tr></thead>
              <tbody>
                {t.rows.slice(1).map((row, i) => (
                  <tr key={i}>{row.map((c, j) => <td key={j}>{c}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  )
}

function EnginesView({ engines, onRefresh }) {
  return (
    <>
      <div className="card">
        <h3 className="card-title">⚙️ OCR Engines</h3>
        <p className="card-sub">DocuMind combines multiple engines — Auto picks the best available for each document.</p>
        <div className="grid-2">
          {engines.map(e => (
            <div key={e.id} className="card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <span className={`dot ${e.available ? 'on' : 'off'}`} style={{ width: 12, height: 12 }} />
                <strong style={{ fontSize: 16 }}>{e.name}</strong>
                <span className={`badge ${e.available ? 'done' : 'error'}`}>{e.available ? 'Available' : 'Not installed'}</span>
                {e.version && <span style={{ marginLeft: 'auto', fontFamily: 'var(--mono)', fontSize: 12, color: 'var(--ink-3)' }}>v{e.version}</span>}
              </div>
              <p style={{ fontSize: 13, color: 'var(--ink-2)', lineHeight: 1.6, margin: '10px 0' }}>{e.description}</p>
              <div style={{ fontSize: 12, color: 'var(--ink-3)' }}><strong>Best for:</strong> {e.best_for}</div>
              <div style={{ fontSize: 12, color: 'var(--ink-3)', marginTop: 4 }}><strong>Languages:</strong> {(e.languages || []).slice(0, 12).join(', ')}{(e.languages?.length > 12 ? '…' : '')}</div>
            </div>
          ))}
        </div>
        <button className="btn" style={{ marginTop: 16 }} onClick={onRefresh}>↻ Refresh status</button>
      </div>
      <div className="card">
        <h3 className="card-title">📚 Inspired by open source</h3>
        <p className="card-sub">DocuMind brings together ideas from the best document-AI projects:</p>
        <ul style={{ fontSize: 14, lineHeight: 1.9, color: 'var(--ink-2)', margin: 0, paddingLeft: 20 }}>
          <li><strong>Docling</strong> — structured conversion &amp; layout-aware export (MD/JSON/DOCX)</li>
          <li><strong>OCRmyPDF</strong> — searchable PDF, deskew &amp; preprocessing pipeline</li>
          <li><strong>PaddleOCR</strong> — PP-OCRv4 text recognition</li>
          <li><strong>img2table</strong> — image/PDF → DataFrame/Excel table extraction</li>
          <li><strong>MinerU</strong> — layout parsing &amp; reading-order awareness</li>
        </ul>
      </div>
    </>
  )
}

function HistoryView({ jobs, onOpen, onDelete }) {
  if (!jobs.length) {
    return (
      <div className="card empty">
        <div className="e-ico">🕘</div>
        <h3>No history yet</h3>
        <p>Your extractions will appear here. They are stored locally in <code>data/jobs/</code>.</p>
      </div>
    )
  }
  return (
    <div className="card">
      <h3 className="card-title">🕘 Extraction history</h3>
      <p className="card-sub">Click any job to view its results and exports.</p>
      {jobs.map(j => (
        <div key={j.id} className="history-item" style={{ border: '1px solid var(--border)', marginBottom: 8, padding: 14 }} onClick={() => onOpen(j.id)}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 22 }}>📕</span>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="history-name">{j.filename}</div>
              <div className="history-meta">
                <span className={`badge ${j.status}`}>{j.status}</span>
                <span>{new Date(j.created_at).toLocaleString()}</span>
                {j.stats && <span>· {j.stats.page_count} pages · {j.stats.word_count} words · {j.stats.table_count} tables · {j.stats.avg_confidence}% conf</span>}
              </div>
            </div>
            <button className="btn btn-sm btn-ghost" onClick={(e) => onDelete(j.id, e)}>🗑️ Delete</button>
          </div>
        </div>
      ))}
    </div>
  )
}
