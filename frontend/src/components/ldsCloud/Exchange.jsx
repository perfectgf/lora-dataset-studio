// "Your datasets and LoRAs" on the LDS Cloud page: datasets of this computer go to the rented machine, and what was
// made there comes back into this LDS from the work it saves here (backend lds_cloud/exchange).
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { apiFetch, postJson } from '../../api/fetchClient'
import { useToast } from '../common/Toast'
import { INPUT_CLASS } from '../settings/primitives'
import { BASE, datasetDetail, formatDuration, loraDetail, percent, plural, waitingLine } from '../../utils/ldsCloud'
import { BTN, LINK, PRIMARY } from './styles'

const ROW = 'flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3'
const LIST = 'max-h-96 space-y-2 overflow-y-auto'

function Row({ name, detail, warn = false, children }) {
  return <li className={ROW}>
    <span className="min-w-0">
      <span className="block break-words font-medium">{name}</span>
      <span className={'block text-xs ' + (warn ? 'text-amber-500' : 'text-content-muted')}>{detail}</span>
    </span>
    {children && <span className="flex flex-wrap gap-2">{children}</span>}
  </li>
}

// The datasets on their way to the machine: exported for tests/lds-cloud-exchange-render.test.mjs, like SavedList.
export function WaitingList({ sync, ready, busy, onSend, onForget }) {
  if (!sync?.waiting?.length) return null
  return <ul className="space-y-2">
    {sync.waiting.map(item => {
      const going = !item.error && sync.datasets?.state === 'running' && sync.datasets.id === item.id
      return <Row key={item.id} name={item.name} detail={waitingLine(item, sync.datasets, ready)} warn={Boolean(item.error)}>
        {item.error && <button type="button" className={BTN} disabled={busy} onClick={() => onSend([item.id])}>Try again</button>}
        {!going && <button type="button" className={BTN} disabled={busy} onClick={() => onForget(item.id)}>Remove</button>}
      </Row>
    })}
  </ul>
}

function Picker({ mine, busy, onSend, onCancel }) {
  const [picked, setPicked] = useState([])
  if (!mine.length) return <p className="text-content-muted">There is no other dataset on this computer.</p>
  const toggle = (id) => setPicked(ids => (ids.includes(id) ? ids.filter(other => other !== id) : [...ids, id]))
  return <>
    <ul className={LIST}>
      {mine.map(item => <li key={item.id}>
        <label className={ROW + ' cursor-pointer'}>
          <span className="flex min-w-0 items-center gap-3">
            <input type="checkbox" className="accent-primary" checked={picked.includes(item.id)} onChange={() => toggle(item.id)} />
            <span className="min-w-0 break-words font-medium">{item.name}</span>
          </span>
          <span className="text-xs text-content-muted">{datasetDetail(item)}</span>
        </label>
      </li>)}
    </ul>
    <div className="flex flex-wrap gap-2">
      <button type="button" className={PRIMARY} disabled={busy || !picked.length} onClick={() => onSend(picked)}>
        {picked.length ? `Send ${plural(picked.length, 'dataset')}` : 'Send'}</button>
      <button type="button" className={BTN} disabled={busy} onClick={onCancel}>Cancel</button>
    </div>
  </>
}

function ToMachine({ sync, ready, onMove }) {
  const toast = useToast()
  const [mine, setMine] = useState(null)         // the datasets of this computer, while the person picks
  const [busy, setBusy] = useState(false)
  const run = async (work) => {
    setBusy(true)
    try { await work() } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  const choose = () => run(async () => {
    const waiting = (sync.waiting || []).map(item => item.id)
    setMine((await apiFetch(`${BASE}/work/datasets`)).datasets.filter(item => !waiting.includes(item.id)))
  })
  const send = (ids) => run(async () => { await postJson(`${BASE}/work/send`, { ids }); setMine(null); await onMove() })
  const forget = (id) => run(async () => { await postJson(`${BASE}/work/send/forget`, { id }); await onMove() })
  return <div className="space-y-2">
    <h3 className="font-medium text-content">Send datasets to your machine</h3>
    <p className="text-content-muted">LDS copies the datasets you choose to your rented machine{ready ? '' : ' as soon as it is ready'},
      with their images, captions and settings. The ones on this computer stay as they are.</p>
    <WaitingList sync={sync} ready={ready} busy={busy} onSend={send} onForget={forget} />
    {mine ? <Picker mine={mine} busy={busy} onSend={send} onCancel={() => setMine(null)} />
      : <button type="button" className={BTN} disabled={busy} onClick={choose}>Choose datasets</button>}
  </div>
}

// What one save holds, with what this computer already has.
export function SavedList({ work, bring, busy, onAdd, onAddLora, children }) {
  const adding = bring?.state === 'running'
  return <>
    {work.problem && <p role="alert" className="text-amber-500">{work.problem}</p>}
    {!work.problem && !work.datasets.length && !work.loras.length && <p className="text-content-muted">
      This save holds no dataset and no LoRA.</p>}
    {work.datasets.length > 0 && <p className="text-xs font-medium text-content-muted">Datasets</p>}
    {work.datasets.length > 0 && <ul aria-label="Saved datasets" className={LIST}>
      {work.datasets.map(item => <Row key={item.id} name={item.name} detail={datasetDetail(item)}>
        <button type="button" className={BTN} disabled={busy || adding} onClick={() => onAdd(item.id)}>
          {adding && bring.id === item.id ? 'Adding…' : item.here ? 'Add a copy' : 'Add to this LDS'}</button>
      </Row>)}
    </ul>}
    {children}
    {work.loras.length > 0 && <p className="text-xs font-medium text-content-muted">LoRAs</p>}
    {work.loras.length > 0 && <ul aria-label="Saved LoRAs" className={LIST}>
      {work.loras.map(item => <Row key={`${item.root}/${item.path}`} name={item.name} detail={loraDetail(item)}>
        {item.can_add && !item.here && <button type="button" className={BTN} disabled={busy} onClick={() => onAddLora(item)}>
          Add to ComfyUI</button>}
        <a className={BTN} download href={`${BASE}/work/lora?${new URLSearchParams({ save: work.id, root: item.root, path: item.path })}`}>
          Download</a>
      </Row>)}
    </ul>}
  </>
}

// How the last "Add to this LDS" ended.
export function Added({ bring }) {
  if (bring?.state === 'failed') return <p role="alert" className="text-amber-500">{bring.message}</p>
  if (bring?.state !== 'done') return null
  return <div role="status" className="space-y-1">
    <p>Added to this LDS as "{bring.added}"{bring.loras ? `, with ${plural(bring.loras, 'LoRA')} in your ComfyUI` : ''}.{' '}
      <Link to="/datasets" className={LINK}>Open your datasets</Link></p>
    {bring.skipped?.map(line => <p key={line} className="text-xs text-amber-500">{line}</p>)}
  </div>
}

function FromMachine({ sync, saved, ready, onMove }) {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [work, setWork] = useState(null)         // what the save holds, or null when nothing is saved yet
  const [busy, setBusy] = useState(false)
  const [folder, setFolder] = useState('')
  const [followed, setFollowed] = useState(false)
  const saving = sync.backup?.state === 'running', adding = sync.bring?.state === 'running'
  const read = useCallback(async (save, fresh = false) => {
    setWork((await apiFetch(`${BASE}/work?${new URLSearchParams({ save: save || '', fresh: fresh ? '1' : '' })}`)).work)
  }, [])
  const run = async (job) => {
    setBusy(true)
    try { await job() } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  useEffect(() => { if (adding) setFollowed(true) }, [adding])
  // Read again once a save ended or a dataset came in (a newer save may have replaced the one shown), not when the list opens.
  const seen = useRef('')
  useEffect(() => {
    const now = `${saving} ${adding} ${saved?.key}`
    if (open && !saving && !adding && seen.current !== now) read(work?.id).catch(() => {})
    seen.current = now
  }, [open, saving, adding, saved?.key, work?.id, read])
  const show = () => run(async () => { await read('', true); setOpen(true); await onMove() })
  const add = (id) => run(async () => { await postJson(`${BASE}/work/add`, { save: work.id, id }); await onMove() })
  const addLora = (item) => run(async () => {
    const { name } = await postJson(`${BASE}/work/lora`, { save: work.id, root: item.root, path: item.path })
    toast.success(`${name} is in your ComfyUI.`)
    await read(work.id)
  })
  const openFiles = () => run(async () => setFolder((await postJson(`${BASE}/work/open`, { save: work.id })).folder))
  if (!saved && !ready) {
    return <div className="space-y-2">
      <h3 className="font-medium text-content">Bring back what you made there</h3>
      <p className="text-content-muted">Nothing yet. LDS saves your work on this computer while a machine runs, and lists it here.</p>
    </div>
  }
  return <div className="space-y-2">
    <h3 className="font-medium text-content">Bring back what you made there</h3>
    <p className="text-content-muted">Add a dataset to this LDS with its training runs, LoRAs and Test Studio pictures, or take one LoRA.
      They come from the work LDS saves on this computer: your machine does not have to run.</p>
    {!open && <button type="button" className={BTN} disabled={busy} onClick={show}>{busy ? 'Reading your saved work…' : 'Show datasets and LoRAs'}</button>}
    {open && <>
      {saving && <p role="status" className="text-xs text-content-muted">Saving the last changes of your machine{percent(sync.backup.done, sync.backup.total)}…
        This list updates by itself.</p>}
      {!work && !saving && <p className="text-content-muted">Nothing is saved on this computer yet.</p>}
      {work?.at && <p className="text-xs text-content-muted">Saved {formatDuration(Date.now() / 1000 - work.at)} ago.</p>}
      {work?.saves.length > 1 && <label className="block text-xs text-content-muted">Several saves are kept here: choose one
        <select value={work.id} disabled={busy} onChange={e => run(() => read(e.target.value))} className={INPUT_CLASS}>
          {work.saves.map(save => <option key={save.id} value={save.id}>
            {new Date((save.at || 0) * 1000).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })}</option>)}
        </select>
      </label>}
      {work && <SavedList work={work} bring={sync.bring} busy={busy} onAdd={add} onAddLora={addLora}>
        {followed && <Added bring={sync.bring} />}
      </SavedList>}
      {work && !work.problem && <button type="button" className={BTN} disabled={busy} onClick={openFiles}>Open the saved files</button>}
      {folder && <p className="break-all text-xs text-content-muted">Your saved files: {folder}</p>}
    </>}
  </div>
}

export default function Exchange({ sync, saved, ready, onMove }) {
  return <section className="rounded-xl border border-border bg-surface p-5">
    <h2 className="text-base font-semibold text-content">Your datasets and LoRAs</h2>
    <div className="mt-3 space-y-5 text-sm text-content">
      <ToMachine sync={sync} ready={ready} onMove={onMove} />
      <FromMachine sync={sync} saved={saved} ready={ready} onMove={onMove} />
    </div>
  </section>
}
