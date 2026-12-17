import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch, HelpBadge, postJson } from '@lds/plugin-sdk'
import { SettingsLink } from '@lds/plugin-sdk/ui'
import { fmtSize } from '@lds/plugin-sdk/setup'
import { Link } from 'react-router'
import { API } from './model.js'
import { CARD, ErrorNote, GHOST, LINK, NOTE, Options, SOFT } from './controls.jsx'

const PRECISION = { fp8: 'FP8', bf16: 'BF16' }
const INSTALL = 'https://github.com/ShaoDingBao/ComfyUI-MoBack#installation'
const REGISTRY = 'https://registry.comfy.org/publishers/shaodingbao/nodes/comfyui-moback'
const phase = state => ['queued', 'running'].includes(state)
const read = (keys, signal) => apiFetch(`/api/setup/install-all/status?actions=${encodeURIComponent(keys.join(','))}`,
  { signal, background: true }).then(reply => reply.statuses || {})

export function Preparation({ precision, onPrecision, onReport, onDone, disabled, compact = false }) {
  const [state, setState] = useState(null)
  const [error, setError] = useState('')
  const [tracking, setTracking] = useState([])
  const [progress, setProgress] = useState({})
  const immediate = useRef({})
  const labels = useRef({})
  const [starting, setStarting] = useState(false)
  const [revision, update] = useState(0)
  const live = useRef(true)
  const callback = useRef({ onReport, onDone })
  callback.current = { onReport, onDone }
  const reload = useCallback(() => update(n => n + 1), [])
  const checking = !state || state.precision !== precision
  const working = starting || tracking.length > 0
  const spaceLow = state?.free_bytes != null && state.free_bytes < state.bytes
  const other = state?.available?.find(p => p !== precision)

  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setState(null)
    callback.current.onReport?.(null)
    async function check() {
      const current = await apiFetch(`${API}/status?precision=${precision}`, { signal, background: true })
      if (signal.aborted) return
      labels.current = Object.fromEntries(current.actions.map(item => [item.id, item.name]))
      setState(current)
      callback.current.onReport?.(current)
      if (!current.actions_all?.length || current.ok) return
      const status = await read(current.actions_all, signal)
      if (signal.aborted) return
      const active = current.actions_all.filter(key => phase(status[key]?.state))
      if (active.length) { immediate.current = {}; setProgress(status); setTracking(active) }
    }
    check().catch(failure => {
      if (!signal.aborted) setError(failure.message || 'Could not check the connection.')
    })
    return () => controller.abort()
  }, [precision, revision])

  useEffect(() => {
    if (!tracking.length) return
    const controller = new AbortController()
    const { signal } = controller
    let timer
    let failures = 0
    async function poll() {
      try {
        const remaining = tracking.filter(key => !immediate.current[key])
        const status = { ...(remaining.length ? await read(remaining, signal) : {}), ...immediate.current }
        if (signal.aborted) return
        setProgress(status)
        if (tracking.every(action => ['success', 'error', 'cancelled'].includes(status[action]?.state))) {
          const failed = tracking.filter(action => status[action].state !== 'success')
          if (failed.length) {
            const item = status[failed[0]]
            const reason = item.error || item.manual_steps?.join(' ') || item.log?.at(-1) || 'Preparation failed.'
            setError(`${labels.current[failed[0]] || 'MoBack'} — ${reason}\nRecheck and retry only what is missing.`)
          }
          setTracking([])
          reload()
          callback.current.onDone?.()
          return
        }
        if (!tracking.some(key => phase(status[key]?.state))) throw new Error('Pending status')
        failures = 0
      } catch {
        if (signal.aborted) return
        if (++failures >= 4) {
          setTracking([])
          setError('Progress is unavailable. Recheck before retrying. Downloads may still be running.')
          return
        }
      }
      timer = setTimeout(poll, 1800)
    }
    poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [tracking, reload])

  async function prepare(nodesOnly) {
    if (working || checking || disabled || (!nodesOnly && spaceLow)) return
    const actions = state.actions.map(item => item.id).filter(id => (id === 'moback_nodes') === nodesOnly)
    if (!actions.length) return
    setError(''); setStarting(true)
    try {
      const current = await apiFetch(`${API}/status?precision=${precision}`, { background: true, cache: 'no-store' })
      if (!live.current) return
      if (current.target_id !== state.target_id || JSON.stringify(current.actions) !== JSON.stringify(state.actions)
          || (!nodesOnly && (current.external.length || (current.free_bytes != null && current.free_bytes < current.bytes)))) {
        setError('The files or destination changed. Review the current list and confirm again.')
        reload()
        return
      }
      const reply = await postJson(`${API}/preparation`, { actions }, { background: true })
      if (!live.current) return
      if (!reply.plan?.length) throw new Error('No components were scheduled. Recheck MoBack.')
      immediate.current = Object.fromEntries(Object.entries(reply.statuses || {}).filter(([, item]) => item?.state === 'error'))
      setProgress(reply.statuses || {})
      setTracking(reply.plan)
    } catch (failure) {
      if (live.current) setError(failure.message || 'Preparation could not start.')
    } finally { if (live.current) setStarting(false) }
  }

  return <section aria-label="MoBack setup" className={compact ? 'space-y-2' : CARD + ' space-y-3 p-4'}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-1.5 text-sm font-semibold">
        {compact ? 'MoBack-Turbo' : 'Prepare MoBack'} <HelpBadge topic="moback.setup" />
        {state?.ok && !checking && <span className="text-xs font-normal text-emerald-400">Ready</span>}
      </div>
      <div className="w-36"><Options label="Model precision" options={PRECISION} value={precision}
        disabled={working || disabled} onChange={next => { setError(''); onPrecision(next) }} /></div>
    </div>
    {checking && !error && <p className={NOTE}>Checking ComfyUI…</p>}
    {!checking && !state.ok && <>
      <p className={NOTE}>{state.detail}</p>
      {other && !state.available.includes(precision) && <button type="button" className={SOFT}
        disabled={working || disabled} onClick={() => onPrecision(other)}>Use installed {PRECISION[other]} models</button>}
      {state.actions.length > 0 && <details className={NOTE} open={working || state.preserve || undefined}>
        <summary className="cursor-pointer py-1">{state.actions.length} missing component{state.actions.length !== 1 ? 's' : ''}
          {state.bytes > 0 && ` · ${fmtSize(state.bytes)}`}</summary>
        <ul className="mt-1 space-y-1 break-all">
          {state.actions.map(item => <li key={item.id} className="flex flex-wrap items-center justify-between gap-1">
            <span>{item.name}</span><span>{working && progress[item.id]?.state || (item.bytes ? fmtSize(item.bytes) : 'Nodes')}</span>
          </li>)}
        </ul>
      </details>}
      {state.preserve && <p className={NOTE}>The original stays in ComfyUI/lds-model-backups. LDS verifies the replacement first. Recheck after the repair for any remaining downloads.</p>}
      {state.bytes > 0 && state.free_bytes != null && !working && <p className={NOTE}>
        {fmtSize(state.free_bytes)} free on the models drive.
        {spaceLow && <span className="font-semibold"> Free more space{precision === 'bf16' ? ' or choose FP8' : ''} before downloading.</span>}
      </p>}
      <div className="flex flex-wrap items-center gap-2">
        {state.configured && !state.installed &&
          <button type="button" className={SOFT} disabled={working || disabled} onClick={() => prepare(true)}>Prepare nodes</button>}
        {state.configured && !state.external.length && state.bytes > 0 &&
          <button type="button" className={SOFT} disabled={working || disabled || spaceLow} onClick={() => prepare(false)}>
            {state.preserve ? 'Keep backups and replace' : 'Download models'} · {fmtSize(state.bytes)}
          </button>}
        {(!state.configured || !state.reachable) &&
          <SettingsLink section="local-tools" focus="comfyui-base-dir">Local tools</SettingsLink>}
        {(state.needs_restart || !state.reachable || state.installed) && <Link className={LINK} to="/setup?step=comfyui">ComfyUI setup</Link>}
        {(!state.installed || state.needs_restart || state.external.length > 0) &&
          <a className={LINK} target="_blank" rel="noreferrer" href={INSTALL}>Installation guide</a>}
        {!state.ffmpeg && <a className={LINK} target="_blank" rel="noreferrer" href="https://ffmpeg.org/download.html">Get ffmpeg</a>}
      </div>
      {state.configured && !state.installed && <p className={NOTE}>
        Prepare nodes downloads the original archive from LDS (about 765 KB) and checks its SHA-256. If the mirror is unavailable,
        choose Recheck and retry Prepare nodes later. If LDS cannot verify your Python environment, search for <a className={LINK} href={REGISTRY} target="_blank"
          rel="noreferrer">comfyui-moback</a> in ComfyUI Manager and install version 1.0.1 or later. Keep one copy.
      </p>}
    </>}
    {!compact && <p className={NOTE}>
      Qwen3-VL can fail on video with Transformers 5.3.0. If versions conflict, use a separate ComfyUI
      environment with Transformers 4.57.6 and huggingface-hub 0.36.2.{' '}
      <a className={LINK} href={INSTALL} target="_blank" rel="noreferrer">Node installation</a>
    </p>}
    {working && <p role="status" className={NOTE}>Preparing components · {tracking.filter(k => progress[k]?.state === 'success').length} of {tracking.length || state?.actions.length} ready</p>}
    <ErrorNote>{error && <span className="whitespace-pre-wrap">{error}</span>}</ErrorNote>
    {error && <Link className={LINK} to="/plugins/moback/settings">Plugin settings</Link>}
    {(!compact || !state?.ok || error) && <button type="button" className={GHOST} disabled={working}
      onClick={() => { setError(''); reload() }}>Recheck</button>}
  </section>
}

export default function Setup({ onDone }) {
  const [precision, setPrecision] = useState('fp8')
  return <Preparation precision={precision} onPrecision={setPrecision} onDone={onDone} />
}
