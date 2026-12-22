// ☁ Test Studio's "Add a model", only on a machine LDS Cloud rented (caps.cloud_machine).
// pages/StudioPage.jsx mounts it with one line; its logic, state and styles all live here.
// A pasted Civitai link waits until LDS on the person's computer reads Civitai with their key and
// hands over a temporary download link: the link stays the same whatever keys the machine holds.
// The machine then downloads the file into ComfyUI, checks its SHA-256 and records it for the
// cloud profile.
import { useCallback, useEffect, useState } from 'react'
import { Plus } from 'lucide-react'
import { apiFetch, postJson } from '../../api/fetchClient'
import { useCapabilities } from '../../context/CapabilitiesContext'
import { useToast } from '../common/Toast'
import { INPUT_CLASS } from '../settings/primitives'
import { BASE, POLL_MS, isActive, jobLine, jobTitle, looksLikeCivitaiLink } from '../../utils/cloudModels'

const BTN = 'min-h-10 lg:min-h-0 inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-sm font-semibold text-content hover:bg-surface-raised disabled:opacity-50'
const PRIMARY = 'min-h-10 lg:min-h-0 inline-flex items-center gap-1.5 rounded-lg border border-primary bg-primary px-3 py-1.5 text-sm font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-50'

function AddModel() {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [link, setLink] = useState('')
  const [busy, setBusy] = useState(false)
  const [data, setData] = useState(null)
  const load = useCallback(async () => {
    try { setData(await apiFetch(`${BASE}/models`, { background: true })) } catch { /* the next look tries again */ }
  }, [])
  useEffect(() => { if (open) load() }, [open, load])
  const jobs = data?.jobs || []
  const active = jobs.some(isActive)
  useEffect(() => {
    if (!open || !active) return undefined
    const timer = setTimeout(load, POLL_MS)
    return () => clearTimeout(timer)
  }, [open, active, data, load])
  const add = async (event) => {
    event.preventDefault()
    setBusy(true)
    try {
      await postJson(`${BASE}/models`, { link: link.trim() })
      setLink('')
      await load()
    } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  const retry = async (id) => {
    try { await postJson(`${BASE}/models/${encodeURIComponent(id)}/retry`, {}); await load() } catch (e) { toast.error(e.message) }
  }
  return <div className="mb-2">
    <div className="flex justify-end">
      <button type="button" className={BTN} aria-expanded={open} onClick={() => setOpen(value => !value)}>
        <Plus aria-hidden="true" className="h-4 w-4" />Add a model
      </button>
    </div>
    {open && <section aria-label="Add a model" className="mt-2 space-y-3 rounded-xl border border-border bg-surface p-3 text-sm">
      <p className="text-content-muted">Paste the link of a LoRA or a checkpoint on Civitai. LDS downloads it into ComfyUI,
        checks it, and keeps it in your cloud profile for your next machine. LDS on your computer opens the link with your
        Civitai key: keep it running there.</p>
      <form onSubmit={add} className="flex flex-wrap items-end gap-2">
        <label className="min-w-0 flex-1 font-medium">Civitai link
          <input type="text" inputMode="url" autoComplete="off" placeholder="https://civitai.com/models/…" value={link}
            onChange={e => setLink(e.target.value)} className={INPUT_CLASS} />
        </label>
        <button type="submit" className={PRIMARY} disabled={busy || !looksLikeCivitaiLink(link)}>{busy ? 'Adding…' : 'Add'}</button>
      </form>
      {jobs.length > 0 && <ul className="space-y-2">
        {jobs.map(job => <li key={job.id} className="space-y-1 rounded-lg border border-border p-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="min-w-0 break-all font-medium text-content">{jobTitle(job)}</span>
            {job.state === 'failed' && <button type="button" className={BTN} onClick={() => retry(job.id)}>Retry</button>}
          </div>
          <p role={job.state === 'failed' ? 'alert' : undefined}
            className={job.state === 'failed' ? 'text-amber-500' : 'text-content-muted'}>{jobLine(job)}</p>
          {job.note && <p className="text-xs text-content-muted">{job.note}</p>}
          {job.state === 'done' && <p className="text-xs text-content-muted">Reload the page to choose it in the Studio.</p>}
        </li>)}
      </ul>}
    </section>}
  </div>
}

export default function StudioAddModel() {
  const { caps } = useCapabilities()
  return caps?.cloud_machine ? <AddModel /> : null
}
