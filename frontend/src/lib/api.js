// API client — talks to FastAPI backend (proxied in dev, same-origin in prod)
const BASE = '';

export async function fetchHealth() {
  const r = await fetch(`${BASE}/api/health`);
  if (!r.ok) throw new Error('Health check failed');
  return r.json();
}

export async function fetchEngines() {
  const r = await fetch(`${BASE}/api/engines`);
  if (!r.ok) throw new Error('Failed to load engines');
  return r.json();
}

export async function uploadAndExtract(file, options) {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('engine', options.engine || 'auto');
  fd.append('language', options.language || 'eng');
  fd.append('dpi', String(options.dpi || 300));
  fd.append('deskew', String(!!options.deskew));
  fd.append('denoise', String(!!options.denoise));
  fd.append('binarize', String(!!options.binarize));
  fd.append('extract_tables', String(!!options.extractTables));
  fd.append('max_pages', String(options.maxPages || 50));
  const r = await fetch(`${BASE}/api/ocr`, { method: 'POST', body: fd });
  if (!r.ok) {
    const t = await r.text();
    throw new Error(t || 'Upload failed');
  }
  return r.json();
}

export async function fetchJob(id) {
  const r = await fetch(`${BASE}/api/jobs/${id}`);
  if (!r.ok) throw new Error('Job not found');
  return r.json();
}

export async function fetchJobs() {
  const r = await fetch(`${BASE}/api/jobs`);
  if (!r.ok) return [];
  return r.json();
}

export async function fetchSample() {
  const r = await fetch(`${BASE}/api/sample`);
  if (!r.ok) throw new Error('Sample failed');
  return r.json();
}

export async function deleteJob(id) {
  const r = await fetch(`${BASE}/api/jobs/${id}`, { method: 'DELETE' });
  return r.ok;
}

export function downloadUrl(jobId, fmt) {
  return `${BASE}/api/jobs/${jobId}/download/${fmt}`;
}

export function pagePreviewUrl(jobId, page, dpi = 150) {
  return `${BASE}/api/jobs/${jobId}/pages/${page}?dpi=${dpi}`;
}
