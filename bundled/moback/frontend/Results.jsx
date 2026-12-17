import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch, del, postForm, postJson, useToast } from '@lds/plugin-sdk'
import { progressLabel } from '@lds/plugin-sdk/ui'
import { API, derivedForm, FINISHED, MODES, WORK } from './model.js'
import { CARD, ErrorNote, GHOST, Icon, NOTE, PRIMARY, readBlob, SOFT } from './controls.jsx'
import Player from './Player.jsx'

const page = id => `${API}/jobs/${id}`
const statusOf = job => WORK[job.status] || 'Waiting'
const visible = (job, clip) => !clip || job.clip_id === clip.id

export function useResults(clip) {
  const [rows, setRows] = useState([])
  const [selected, select] = useState(null)
  const [error, setError] = useState('')
  const [revision, retry] = useState(0)
  const put = useCallback(job => {
    setRows(old => [job, ...old.filter(row => row.id !== job.id)].sort((a, b) => b.created - a.created))
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    apiFetch(`${API}/jobs`, { signal: controller.signal, background: true }).then(reply => {
      if (controller.signal.aborted) return
      setRows(current => {
        const fresh = new Map(reply.jobs.map(row => [row.id, row]))
        for (const row of current) {
          const next = fresh.get(row.id)
          if (!next || row.filed || !FINISHED.has(next.status)) fresh.set(row.id, row)
        }
        return [...fresh.values()].sort((a, b) => b.created - a.created)
      })
      setError('')
    }).catch(problem => { if (!controller.signal.aborted) setError(problem.message) })
    return () => controller.abort()
  }, [revision])

  const watched = rows.filter(job => visible(job, clip) && !FINISHED.has(job.status)).map(job => job.id).sort().join(',')
  useEffect(() => {
    if (!watched) return
    const controller = new AbortController()
    const { signal } = controller
    let timer
    async function poll() {
      const current = await Promise.allSettled(watched.split(',').map(id => apiFetch(page(id), { signal, background: true })))
      if (signal.aborted) return
      for (const result of current) {
        if (result.status === 'fulfilled') {
          const updated = result.value
          setRows(old => old.map(job => job.id === updated.id && !FINISHED.has(job.status) ? updated : job))
        }
      }
      const problem = current.find(row => row.status === 'rejected')
      if (problem) { setError(problem.reason.message || 'Could not refresh the queue.'); return }
      timer = setTimeout(poll, 2300)
    }
    poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [watched, revision])

  return {
    jobs: rows.filter(job => visible(job, clip)),
    item: rows.find(row => row.id === selected && visible(row, clip)),
    select, put, error, refresh: () => retry(n => n + 1),
    forget: id => { select(null); setRows(old => old.filter(job => job.id !== id)) },
  }
}

export function History({ results }) {
  const { jobs, select, error, refresh } = results
  const [limit, setLimit] = useState(6)
  if (!jobs.length && !error) return null
  return <section className={CARD + ' space-y-2 p-3'}>
    <header className="flex items-center justify-between gap-2">
      <h3 className="text-sm font-semibold">MoBack renders</h3>
      <span className={NOTE}>{jobs.length}</span>
    </header>
    {error && <><ErrorNote>{error}</ErrorNote><button type="button" className={GHOST} onClick={refresh}>Refresh</button></>}
    {jobs.slice(0, limit).map(job =>
      <button type="button" key={job.id} aria-pressed={job.id === results.item?.id} onClick={() => select(job.id)}
        className={`flex w-full min-w-0 items-center gap-3 rounded-lg border p-2 text-left hover:border-primary/60 ${job.id === results.item?.id ? 'border-primary/60 bg-primary/5' : 'border-border bg-app/40'}`}>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-xs font-medium">{job.prompt}</span>
          <span className={NOTE}>{job.clip_id ? `Clip #${job.clip_id} · ` : ''}{MODES[job.mode]} · {job.count} frames · {job.width}×{job.height}</span>
        </span>
        <span className={`shrink-0 text-xs ${job.status === 'done' ? 'text-emerald-400' : 'text-content-muted'}`}>{statusOf(job)}</span>
      </button>)}
    {limit < jobs.length && <button type="button" className={GHOST} onClick={() => setLimit(n => n + 6)}>More renders</button>}
  </section>
}

export function Result({ results, onChanged, canFile, original }) {
  const { item: job, put, forget, select } = results
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [added, setAdded] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const lock = useRef(false)
  const toast = useToast()
  const endpoint = page(job.id)
  const finished = FINISHED.has(job.status)
  const filed = added || job.filed

  async function perform(task) {
    if (lock.current) return
    lock.current = true
    setBusy(true); setError('')
    try { await task() }
    catch (failure) { setError(failure.message || 'The action could not be completed.') }
    finally { lock.current = false; setBusy(false) }
  }

  const file = async () => {
    const video = await readBlob(`${endpoint}/video`, 'The rendered MP4 could not be read.')
    const reply = await postForm(`/api/video-studio/clip/${job.clip_id}/derived`, derivedForm(job, video))
    const id = reply.clip?.id
    if (!id) throw new Error('Check video history before retrying. LDS did not return a clip number.')
    setAdded(id)
    put({ ...job, filed: id })
    toast.success(`Added clip #${id} to Video history.`)
    try { await postJson(`${endpoint}/filed`, { clip_id: id }, { background: true }) }
    catch { setError(`Clip #${id} is in Video history. Its link could not be saved in MoBack.`) }
    try { await onChanged?.() }
    catch { /* The history refreshes on its next poll. The new clip is already saved. */ }
  }

  return <section className={CARD + ' overflow-hidden'} aria-label="MoBack result">
    <div className="flex items-center justify-between gap-2 px-4 py-3">
      <h3 className="text-sm font-semibold">MoBack · {statusOf(job)}</h3>
      <button type="button" className={GHOST} onClick={() => select(null)} disabled={busy}>Back to source</button>
    </div>
    {job.status === 'done' && <Player job={job} url={`${endpoint}/video`} original={original} />}
    <div className="space-y-3 p-4">
      {!finished && <div role="status" className="space-y-2 rounded-lg border border-border bg-app p-4">
        <p className="flex items-center gap-2 text-sm"><span className="h-2 w-2 animate-pulse rounded-full bg-primary" />{statusOf(job)}
          {job.progress && ' · ' + progressLabel(job.progress)}</p>
        <p className={NOTE}>You can close this view and find the result in Studio → MoBack.</p>
      </div>}
      <p className="break-words text-sm">{job.prompt}</p>
      <p className={NOTE}>{MODES[job.mode]} · {job.precision.toUpperCase()} · seed {job.seed} · {job.width} × {job.height} · frames {job.start}–{job.start + job.count - 1} · {job.audio ? 'Sound on' : 'Silent'}</p>
      <ErrorNote>{error || job.error}</ErrorNote>
      <div className="flex flex-wrap items-center gap-2">
        {job.status === 'done' && <>
          {job.clip_id && canFile && !filed && <button type="button" className={PRIMARY} disabled={busy}
            onClick={() => perform(file)}>{busy ? 'Saving…' : 'Add to Video history'}</button>}
          {filed && <span className="flex items-center gap-1 text-xs text-emerald-400"><Icon name="check" />Saved as clip #{filed}</span>}
          <a className={SOFT} download href={`${endpoint}/video?download=1`}><Icon name="download" />Download MP4</a>
        </>}
        {!finished && job.status !== 'finishing' && <button type="button" className={GHOST}
          disabled={busy || job.status === 'cancel_requested'} onClick={() => perform(async () => put(await postJson(`${endpoint}/cancel`, {})))}>Cancel render</button>}
        {job.retry_export && <button type="button" className={SOFT} disabled={busy}
          onClick={() => perform(async () => put(await postJson(`${endpoint}/export`, {})))}>Retry export</button>}
        {finished && !confirm && <button type="button" disabled={busy} className={GHOST + ' ml-auto'} onClick={() => setConfirm(true)}>Remove</button>}
      </div>
      {confirm && <div className="space-y-2">
        <p className={NOTE}>Delete this MoBack result? The source, clips in Video history and files in the ComfyUI output folder stay intact.</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={GHOST} disabled={busy} onClick={() => setConfirm(false)}>Keep</button>
          <button type="button" className={GHOST + ' text-rose-300'} disabled={busy}
            onClick={() => perform(async () => { await del(endpoint); forget(job.id) })}>Delete result</button>
        </div>
      </div>}
    </div>
  </section>
}
