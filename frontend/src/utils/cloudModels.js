// Pure helpers of Test Studio's "Add a model" on a machine LDS Cloud rented
// (components/ldsCloud/StudioAddModel.jsx): plain JS so node --test imports them.
import { formatBytes } from './ldsCloud.js'

export const BASE = '/api/cloud-machine'
export const POLL_MS = 3000
const ACTIVE = ['waiting', 'downloading', 'checking']

export function isActive(job) {
  return ACTIVE.includes(job?.state)
}

// A model page (with or without modelVersionId) or a download link on Civitai.
export function looksLikeCivitaiLink(text) {
  return /^(https?:\/\/)?(www\.)?civitai\.(com|red|green)\/(models|api\/download\/models)\/\d+/i
    .test(String(text || '').trim())
}

export function jobTitle(job) {
  if (!job?.name) return job?.link || ''
  return job.version ? `${job.name} · ${job.version}` : job.name
}

// The status line of one download.
export function jobLine(job) {
  switch (job?.state) {
    case 'waiting': return job.message || 'Waiting for LDS on your computer.'
    case 'downloading': {
      const { done = 0, total = 0 } = job.progress || {}
      const size = formatBytes(total || job.bytes)
      return total ? `Downloading ${Math.floor((done * 100) / total)}% of ${size}` : 'Downloading…'
    }
    case 'checking': return 'Checking the file against the SHA-256 Civitai publishes…'
    case 'done': return `Added to ComfyUI: ${job.dest}`
    case 'failed': return job.message || 'The download failed.'
    default: return ''
  }
}
