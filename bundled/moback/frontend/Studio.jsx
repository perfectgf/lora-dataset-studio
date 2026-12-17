import { useEffect, useRef, useState } from 'react'
import { del, postForm } from '@lds/plugin-sdk'
import { API, formOf, issue } from './model.js'
import { ErrorNote, GHOST, Icon, NOTE, readBlob, useObjectUrl } from './controls.jsx'
import Inspector from './Inspector.jsx'
import Preview from './Preview.jsx'
import { History, Result, useResults } from './Results.jsx'

const EMPTY = { prompt: '', mode: 'text', refs: [], precision: 'fp8', memory: 'auto', side: 720,
  seed: 42, audio: true, start: 0, count: 49 }
const release = token => del(`${API}/sources/${token}`, { background: true })
  .catch(() => { /* An abandoned source is swept by the server after six hours. */ })

function useSource(file, videoUrl, clipId, onSource) {
  const [source, update] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [attempt, retry] = useState(0)
  const ready = useRef(onSource)
  ready.current = onSource
  useEffect(() => {
    update(null)
    setError('')
    if (!file && !videoUrl) { setLoading(false); return }
    const controller = new AbortController()
    const { signal } = controller
    let token
    async function load() {
      setLoading(true)
      const blob = file || await readBlob(videoUrl, 'The Studio clip could not be read.', signal)
      if (blob.size > 1024 ** 3) throw new Error('Choose an MP4 up to 1 GiB.')
      const form = new FormData()
      form.set('file', blob, 'source.mp4')
      if (clipId) form.set('clip_id', String(clipId))
      const result = await postForm(`${API}/sources`, form, { signal, background: true })
      if (signal.aborted) { release(result.token); return }
      token = result.token
      update(result)
      ready.current(result)
      setLoading(false)
    }
    load().catch(problem => {
      if (!signal.aborted) { setError(problem.message || 'Could not open this MP4.'); setLoading(false) }
    })
    return () => { controller.abort(); if (token) release(token) }
  }, [file, videoUrl, clipId, attempt])
  return { source, loading, error, retry: () => retry(n => n + 1) }
}

export default function Studio({ clip, videoUrl, onChanged, onClose }) {
  const [file, selectFile] = useState(null)
  const [edit, update] = useState(EMPTY)
  const [current, onFrame] = useState(0)
  const [report, setReport] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef(false)
  const top = useRef(null)
  const uploaded = useRef(new Map())
  const results = useResults(clip)
  const preview = useObjectUrl(file)
  const state = useSource(file, videoUrl, clip?.id, source => {
    update(old => ({ ...old, start: 0, count: Math.min(source.frames, 81), audio: source.audio,
      refs: old.mode === 'text' ? [] : [{ id: Date.now(), frame: 0, file: null }] }))
    setError('')
  })
  const { source } = state
  const allowed = report?.ok && report.precision === edit.precision
  const problem = issue(edit, source, report?.max_frames || 241)
  const set = patch => { update(old => ({ ...old, ...patch })); setError('') }
  const canFile = !!clip || !!globalThis.window?.lds?.plugins?.()?.some(plugin => plugin.hosts?.includes('video.clip.action'))
  const selected = results.item
  useEffect(() => {
    if (selected?.id) top.current?.scrollIntoView({ block: 'start' })
  }, [selected?.id])
  const original = selected?.clip_id && canFile
    ? videoUrl || `/api/video-studio/clip/${selected.clip_id}/video`
    : source && uploaded.current.get(selected?.id) === source.token ? preview : ''

  async function run() {
    if (!allowed || lock.current || problem || state.loading) return
    lock.current = true
    setError(''); setSubmitting(true)
    try {
      const job = await postForm(`${API}/jobs`, formOf(edit, source), { background: true })
      if (!job.clip_id) uploaded.current.set(job.id, source.token)
      results.put(job); results.select(job.id)
    } catch (failure) {
      setError(failure.message || 'Could not queue this edit.')
      results.refresh()
    } finally { lock.current = false; setSubmitting(false) }
  }

  return <div ref={top} className="mx-auto w-full max-w-6xl scroll-mt-20 space-y-3 text-content">
    <header className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <span className="hidden shrink-0 rounded-lg border border-primary/30 bg-primary/10 p-2 text-primary sm:block"><Icon name="scene" size={23} /></span>
        <div>
          <div className="flex flex-wrap items-center gap-x-3">
            <h2 className="text-lg font-bold tracking-tight">MoBack</h2>
            {!selected && results.jobs.length > 0 && <button type="button" className="min-h-10 text-xs font-semibold text-primary underline underline-offset-2"
              onClick={() => results.select(results.jobs[0].id)}>Latest render</button>}
          </div>
          <p className={NOTE}>Change the background and light of a video without drawing a mask.</p>
        </div>
      </div>
      {onClose && <button type="button" className={GHOST + ' shrink-0'} data-moback-close disabled={submitting} onClick={onClose}><Icon name="close" />Close</button>}
    </header>
    {selected ? <>
      <Result key={selected.id} results={results} onChanged={onChanged} canFile={canFile} original={original} />
      <History results={results} />
    </> : <div className="grid min-w-0 items-start gap-3 lg:grid-cols-[minmax(0,1.35fr)_minmax(22rem,1fr)]">
      <div className="min-w-0 space-y-3">
        <Preview url={videoUrl || preview} clip={clip} source={source} loading={state.loading}
          edit={edit} limit={report?.max_frames || 241} current={current} onFrame={onFrame} select={selectFile} set={set} disabled={submitting} />
        {state.error && <div className="flex flex-wrap items-center gap-2"><ErrorNote>{state.error}</ErrorNote>
          <button type="button" className={GHOST} onClick={state.retry}>Retry source</button></div>}
      </div>
      <Inspector edit={edit} set={set} source={source} currentFrame={current} busy={submitting} onReport={setReport}
        run={run} error={error} problem={problem} ready={allowed && !state.loading} />
      {(results.jobs.length > 0 || results.error) && <div className="min-w-0 lg:col-span-2"><History results={results} /></div>}
    </div>}
  </div>
}
