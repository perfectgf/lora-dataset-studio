// ☁ LDS Cloud: from this LDS, a guided way to run the whole studio on a rented vast.ai GPU.
// Five steps: what you get, your vast.ai account, connect LDS, choose a machine, your machine.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { apiFetch, postJson } from '../api/fetchClient'
import { useToast } from '../components/common/Toast'
import VastLink from '../components/common/VastLink'
import VastReferralDisclosure from '../components/common/VastReferralDisclosure'
import Exchange from '../components/ldsCloud/Exchange'
import { DestroyDialog, LeaveProgress, StopDialog } from '../components/ldsCloud/LeaveMachine'
import { InstallTrouble, RentalNotes } from '../components/ldsCloud/MachineNotes'
import { BTN, DANGER, LINK, PRIMARY } from '../components/ldsCloud/styles'
import { INPUT_CLASS } from '../components/settings/primitives'
import { installActionLabel } from '../hooks/useSetupSteps'
import { VAST_REFERRAL_ID, vastSignupUrl } from '../utils/vastReferral'
import {
  BASE, FAST_POLL_MS, LOW_CREDIT, MOVING_POLL_MS, SIGNUP_DISCLOSURE, anotherMachineLine, currentStep, formatBytes, formatDollars,
  formatDuration, isLeaving, isMoving, leaveJob, machinePrice, offerLine, percent, phaseInfo, pollDelay, prepareLine, priceCap, profileDetail,
  profileLabel, returnLine, stepLine,
} from '../utils/ldsCloud'

const STORE = { intro: 'ldsCloud.introSeen', account: 'ldsCloud.accountSeen' }

function remembered(name) {
  try { return window.localStorage.getItem(name) === '1' } catch { return false }
}

function remember(name) {
  try { window.localStorage.setItem(name, '1') } catch { /* private browsing: the step just shows again */ }
}

function Step({ number, title, step, done, children }) {
  const current = number === step
  return <section aria-current={current ? 'step' : undefined}
    className={'rounded-xl border p-5 ' + (current ? 'border-primary/50 bg-surface' : 'border-border')}>
    <h2 className="flex items-center gap-3 text-base font-semibold text-content">
      <span aria-hidden className={'inline-flex h-7 w-7 items-center justify-center rounded-full border text-sm '
        + (done ? 'border-primary bg-primary text-primary-foreground' : current ? 'border-primary text-primary' : 'border-border text-content-muted')}>
        {done ? '✓' : number}
      </span>
      {title}
    </h2>
    {current && <div className="mt-4 space-y-3 text-sm text-content">{children}</div>}
  </section>
}

function Intro({ onNext }) {
  return <>
    <ul className="list-disc space-y-1.5 pl-5 text-content-muted">
      <li>The whole studio on an RTX 4090 or 5090: datasets, captions, test renders and LoRA training, in your browser.</li>
      <li>About $0.45 to $0.55 per hour while the machine runs, plus its first downloads. You pay vast.ai directly, from prepaid credit (from $5, by card or crypto).</li>
      <li>Your work lives on the machine. LDS saves all of it on this computer (datasets, image banks, videos, training runs, LoRAs, pictures) and puts it back on your next machine with your models and plugins.</li>
      <li>You can send datasets of this computer to the machine, and add what you made there to this LDS.</li>
      <li><strong>Stop</strong> keeps everything on the machine and costs only its disk, often $1 to $2 a day. <strong>Destroy</strong> erases the machine and ends every charge.</li>
    </ul>
    <button type="button" className={PRIMARY} onClick={onNext}>Get started</button>
  </>
}

// Exported for tests/lds-cloud-signup-render.test.mjs, which renders both states of the switch.
export function Account({ onNext, referralId = VAST_REFERRAL_ID, disclosure = SIGNUP_DISCLOSURE }) {
  return <>
    <p className="text-content-muted">LDS rents the machine with your own vast.ai account. Create it, then add some credit.</p>
    <div className="flex flex-wrap gap-2">
      <a href={vastSignupUrl(referralId)} target="_blank" rel="noreferrer" className={PRIMARY}>Create my vast.ai account</a>
      <VastLink path="/billing/" referralId={referralId} className={BTN}>Add credit</VastLink>
    </div>
    {disclosure && <VastReferralDisclosure referralId={referralId} className="text-xs text-content-muted" />}
    <button type="button" className={BTN} onClick={onNext}>I have an account: next</button>
  </>
}

function Connect({ status, onSaved }) {
  const toast = useToast()
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const refused = status?.key && status?.account && !status.account.connected
  const save = async (event) => {
    event.preventDefault()
    const key = value.trim()
    if (!key) return
    setBusy(true)
    try {
      await postJson(`${BASE}/key`, { key })
      setValue('')
      await onSaved()
    } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  return <>
    <ol className="list-decimal space-y-1.5 pl-5 text-content-muted">
      <li>Open <VastLink path="/manage-keys/" className={LINK}>Keys</VastLink> in the vast.ai console (left menu, under Account).</li>
      <li>Create a key, copy it, and paste it below. LDS keeps it on this computer only.</li>
    </ol>
    <form onSubmit={save} className="flex flex-wrap items-end gap-2">
      <label className="min-w-0 flex-1 text-sm font-medium">vast.ai API key
        <input type="password" autoComplete="off" value={value} onChange={e => setValue(e.target.value)} className={INPUT_CLASS} />
      </label>
      <button type="submit" className={PRIMARY} disabled={busy || !value.trim()}>{busy ? 'Connecting…' : 'Connect'}</button>
    </form>
    {refused && <p role="alert" className="text-amber-500">{status.account.reason}</p>}
    <p className="text-xs text-content-muted">Cloud training uses the same key: if you set it there, LDS is already connected.</p>
  </>
}

function Offers({ status, onRented }) {
  const toast = useToast()
  const [list, setList] = useState(null)
  const [busy, setBusy] = useState(false)
  const [chosen, setChosen] = useState(null)
  const credit = status?.account?.credit
  const find = async () => {
    setBusy(true); setChosen(null)
    try { setList(await apiFetch(`${BASE}/offers`)) } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  const rent = async () => {
    setBusy(true)
    try {
      // `next`: this confirmation says that LDS takes the next machine like it if this one is gone.
      const { another, machine } = await postJson(`${BASE}/rent`, { offer_id: chosen.id, machine_id: chosen.machine_id,
        gpu: chosen.gpu, per_hour: chosen.per_hour, estimate: chosen.estimate, next: true, confirm: true })
      if (another) toast.info(anotherMachineLine(machine))
      await onRented()
    } catch (e) {
      toast.error(e.message); setChosen(null)
    } finally { setBusy(false) }
  }
  return <>
    <p className="text-content-muted">
      Connected to vast.ai{typeof credit === 'number' ? <> · credit <strong className="text-content">{formatDollars(credit)}</strong></> : null}.
      {' '}LDS shows the best machines for the studio: a 24 GB GPU, a reliable host and a fast connection.
    </p>
    {typeof credit === 'number' && credit < LOW_CREDIT && <p role="alert" className="text-amber-500">
      Your credit is low. <VastLink path="/billing/" className={LINK}>Add credit</VastLink> before renting.</p>}
    <button type="button" className={list ? BTN : PRIMARY} onClick={find} disabled={busy}>{list ? 'Look again' : 'Find machines'}</button>
    {list && list.offers.length === 0 && <p className="text-content-muted">No suitable machine is free right now. Look again in a few minutes.</p>}
    {list && list.offers.length > 0 && <ul className="space-y-2">
      {list.offers.map(offer => <li key={offer.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3">
        <span>{offerLine(offer, list.hours)}</span>
        <button type="button" className={BTN} disabled={busy} onClick={() => setChosen(offer)}>Rent this machine</button>
      </li>)}
    </ul>}
    {chosen && <div role="alertdialog" aria-label="Confirm the rental" className="space-y-2 rounded-lg border border-primary/50 bg-primary/5 p-3">
      <p>This starts billing your vast.ai account: about <strong>{formatDollars(chosen.per_hour)} per hour</strong> for
        the {chosen.gpu} and its {chosen.disk_gb ? `${chosen.disk_gb} GB ` : ''}disk, until you stop or destroy the machine here.
        If someone else takes it first, LDS rents the next {chosen.gpu} like it. If prices moved since this list, LDS pays up
        to {formatDollars(priceCap(chosen.per_hour, list?.price_slack))} per hour, and asks you again above that.</p>
      <p>Your settings and API keys (Civitai, Hugging Face, OpenAI, Gemini, OpenRouter, Reddit, Pexels) are copied to this
        machine so you don't have to enter them again. They stay on its disk until you destroy it.</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={PRIMARY} onClick={rent} disabled={busy}>{busy ? 'Renting…' : 'Rent now'}</button>
        <button type="button" className={BTN} onClick={() => setChosen(null)} disabled={busy}>Cancel</button>
      </div>
    </div>}
  </>
}

// The machine's preparation from the cloud profile, after Ready: what runs now, then what did not come back.
// Exported for tests/lds-cloud-machine-render.test.mjs.
export function Preparation({ prepare, back, busy, onRetry }) {
  const line = prepareLine(prepare), rest = returnLine(back), failed = prepare?.failed || []
  if (!line && !rest && !prepare?.notes?.length) return null
  return <div className="space-y-1 rounded-lg border border-border p-3">
    {line && <p role="status" className="font-medium text-content">{line}</p>}
    {prepare?.state === 'running' && prepare.active?.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-content-muted">
      {prepare.active.map(step => <li key={`${step.kind}:${step.key}`}>{stepLine(step, installActionLabel)}</li>)}
    </ul>}
    {prepare?.state === 'running' && prepare.opens === false && <p className="text-content-muted">Wait a moment before you open
      it: LDS restarts there with your work and plugins. The rest is then installed while you work.</p>}
    {rest && <p className="text-content-muted">{rest}</p>}
    {(prepare?.notes || []).map(note => <p key={note} className="text-amber-500">{note}</p>)}
    {failed.length > 0 && <ul className="list-disc space-y-0.5 pl-5 text-content-muted">
      {failed.map(item => <li key={`${item.kind}:${item.key}`}>{stepLine(item, installActionLabel)}: {item.message}</li>)}
    </ul>}
    {failed.some(item => item.kind === 'work') && <p className="text-content-muted">Your earlier work stays saved on this computer.
      LDS saves what you make on this machine beside it, and lists both below.</p>}
    {failed.length > 0 && prepare.state === 'done' && <button type="button" className={BTN} onClick={onRetry} disabled={busy}>
      Try again</button>}
  </div>
}

// Where the machine's work stands on this computer: saved, saving, or why it was not.
function SavedWork({ sync, saved }) {
  const backup = sync?.backup
  if (backup?.state === 'running') {
    return <p role="status" className="text-xs text-content-muted">Saving your work to this computer{percent(backup.done, backup.total)}…</p>
  }
  if (backup?.state === 'failed') return <p role="alert" className="text-xs text-amber-500">{backup.message}</p>
  const at = Math.max(saved?.at || 0, backup?.at || 0)       // beside the earlier work, it is not the one `saved` shows
  if (!at) return null
  return <p className="text-xs text-content-muted">Your work was saved on this computer
    {` ${formatDuration(Date.now() / 1000 - at)} ago`}. LDS saves it again every half hour and before Destroy.</p>
}

function Machine({ machine, sync, saved, credit, onChanged }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState('')   // the open question: 'stop' or 'destroy'
  const info = phaseInfo(machine.phase, machine.used)
  const since = machine.rented_at ? Date.now() / 1000 - machine.rented_at : null
  const report = sync?.report
  const job = leaveJob(sync)
  const leaving = isLeaving(job)
  const act = async (path, body = {}) => {
    setBusy(true)
    try { await postJson(`${BASE}/machine/${path}`, body); await onChanged() } catch (e) { toast.error(e.message) } finally {
      setBusy(false); setAsking('')
    }
  }
  const open = async (where = {}) => {
    setBusy(true)
    try {
      const { url } = await postJson(`${BASE}/machine/open`, where)
      window.open(url, '_blank', 'noopener,noreferrer')
    } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  // The question opens at once, then says what the machine is doing now: its last report can be a minute old.
  const ask = (action) => { setAsking(action); onChanged(true) }
  const stop = (body) => act('stop', body)
  const destroy = (body) => act('destroy', { confirm: true, ...body })
  // Only a machine that runs LDS has work to interrupt: the others stop at once.
  const working = machine.phase === 'ready' || machine.phase === 'restarting'
  const early = sync?.prepare?.state === 'running' && sync.prepare.opens === false
  const known = Boolean(machine.id) && machine.phase !== 'unreachable'
  const canStop = known && ['starting', 'installing', 'restarting', 'ready', 'waiting'].includes(machine.phase)
  const canStart = machine.phase === 'stopped' || (machine.phase === 'failed' && machine.used)
  return <>
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <strong className="text-content">{info.title}{info.busy ? '…' : ''}</strong>
      <span className="text-content-muted">{[machine.gpu, machine.where, machinePrice(machine),
        since ? `rented ${formatDuration(since)} ago` : ''].filter(Boolean).join(' · ')}</span>
    </div>
    <p className="text-content-muted">{info.text}{machine.message ? ` (${machine.message})` : ''}</p>
    <RentalNotes machine={machine} credit={credit} />
    <InstallTrouble machine={machine} report={report} busy={busy} onPortal={() => open({ portal: true })} />
    {working && <Preparation prepare={sync?.prepare} back={sync?.return} busy={busy} onRetry={() => act('prepare')} />}
    <div className="flex flex-wrap gap-2">
      {machine.phase === 'ready' && <button type="button" className={early ? BTN : PRIMARY} onClick={() => open()} disabled={busy}>Open LDS Cloud</button>}
      {machine.phase === 'ready' && <button type="button" className={BTN} onClick={() => open({ direct: true })} disabled={busy}>Direct address</button>}
      {canStop && <button type="button" className={BTN} onClick={() => (working ? ask('stop') : stop())}
        disabled={busy || leaving}>{working ? 'Stop…' : 'Stop'}</button>}
      {canStart && <button type="button" className={PRIMARY} onClick={() => act('start')} disabled={busy || leaving}>Start again</button>}
      {known && <button type="button" className={DANGER} onClick={() => ask('destroy')} disabled={busy || leaving}>Destroy…</button>}
      {!known && <VastLink path="/instances/" className={BTN}>Open the vast.ai console</VastLink>}
    </div>
    {machine.phase === 'ready' && <p className="text-xs text-content-muted">Open LDS Cloud uses the machine's secure link. For a file
      over 90 MB (a full backup, a dataset or plugin archive, a video), use Direct address: the first time, your browser warns
      about the machine's own certificate (Advanced, then Continue). Both links sign you in; do not share them.</p>}
    {!job && <SavedWork sync={sync} saved={saved} />}
    {asking === 'stop' && canStop && !leaving && <StopDialog machine={machine} report={report} busy={busy} onStop={stop}
      onCancel={() => setAsking('')} />}
    {asking === 'destroy' && known && !leaving && <DestroyDialog machine={machine} report={report} saved={saved} busy={busy}
      onDestroy={destroy} onStart={() => act('start')} onCancel={() => setAsking('')} />}
    {job && (leaving || !asking) && <LeaveProgress job={job} backup={sync?.backup} busy={busy} onKeep={() => act('keep')}
      onRetry={() => (job.action === 'stop' ? stop({ save: true }) : destroy())}
      onSkipSave={() => (job.action === 'stop' ? stop() : destroy({ skip_save: true }))} />}
  </>
}

// "Your cloud profile": what LDS puts back on the next machine, kept on this computer.
function CloudProfile({ profile, onChanged }) {
  const toast = useToast()
  const [link, setLink] = useState('')
  const [busy, setBusy] = useState(false)
  const items = profile?.items || []
  const totals = profile?.totals
  const change = async (path, body, after) => {
    setBusy(true)
    try { await postJson(`${BASE}/profile/${path}`, body); after?.(); await onChanged() } catch (e) { toast.error(e.message) } finally {
      setBusy(false)
    }
  }
  const add = (event) => {
    event.preventDefault()
    if (link.trim()) change('models', { link: link.trim() }, () => setLink(''))
  }
  return <section className="rounded-xl border border-border bg-surface p-5">
    <h2 className="text-base font-semibold text-content">Your cloud profile</h2>
    <div className="mt-3 space-y-3 text-sm text-content">
      <p className="text-content-muted">What LDS puts back on your next machine by itself, once it is ready. LDS adds what you
        install on a machine (Setup models, plugins, models added by a Civitai link) and saves your work here.</p>
      {items.length === 0 ? <p className="text-content-muted">Nothing yet.</p> : <ul className="space-y-2">
        {items.map(item => <li key={`${item.kind}:${item.key}`}
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3">
          <span className="min-w-0">
            <span className="block font-medium">{profileLabel(item, installActionLabel)}</span>
            <span className="block text-xs text-content-muted">{profileDetail(item)}</span>
          </span>
          {item.removable && <button type="button" className={BTN} disabled={busy}
            onClick={() => change('remove', { kind: item.kind, key: item.key })}>Remove</button>}
        </li>)}
      </ul>}
      {totals?.count > 0 && <p className="text-content-muted">{totals.count} {totals.count === 1 ? 'item' : 'items'}
        {totals.bytes ? ` · ${formatBytes(totals.bytes)} to download` : ''} · about {formatDuration(totals.seconds)} to put
        back. The offer prices count these downloads.</p>}
      <form onSubmit={add} className="flex flex-wrap items-end gap-2">
        <label className="min-w-0 flex-1 font-medium">Add a model by its Civitai link
          <input type="text" inputMode="url" autoComplete="off" placeholder="https://civitai.com/models/…" value={link}
            onChange={e => setLink(e.target.value)} className={INPUT_CLASS} />
        </label>
        <button type="submit" className={BTN} disabled={busy || !link.trim()}>{busy ? 'Reading Civitai…' : 'Add'}</button>
      </form>
    </div>
  </section>
}

export default function LdsCloudPage() {
  const [status, setStatus] = useState(null)
  const [progress, setProgress] = useState(null)   // what moves, read more often than the rest of the status
  const [error, setError] = useState(null)   // {message}: a new object each time, so each failure plans the next try
  const [introSeen, setIntroSeen] = useState(() => remembered(STORE.intro))
  const [accountSeen, setAccountSeen] = useState(() => remembered(STORE.account))
  const timer = useRef(null)
  const load = useCallback(async (fresh) => {
    const path = `${BASE}/status${fresh === true ? '?fresh=1' : ''}`
    try { setStatus(await apiFetch(path, { background: true })); setProgress(null); setError(null) } catch (e) {
      setError({ message: e.message })
    }
  }, [])
  const look = useCallback(async () => {
    try {
      const { sync, waiting } = await apiFetch(`${BASE}/work/progress`, { background: true })
      setProgress({ ...sync, waiting })
    } catch { setProgress(last => ({ ...last })) }   // this LDS restarts: a new object plans the next look
  }, [])
  const onMove = useCallback(async () => { await look(); load() }, [look, load])
  const sync = useMemo(() => ({ ...status?.sync, waiting: status?.waiting || [], ...progress }), [status, progress])
  const moving = isMoving(sync, status?.machine)
  const moved = useRef(false)
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (moved.current && !moving) load()           // it ended: the saved work and the profile changed
    moved.current = moving
    if (!moving) return undefined
    const next = setTimeout(look, MOVING_POLL_MS)
    return () => clearTimeout(next)
  }, [moving, sync, look, load])
  useEffect(() => {
    if (!error && !status?.machine) return undefined
    timer.current = setTimeout(load, error ? FAST_POLL_MS : pollDelay(status.machine, status.sync))
    return () => clearTimeout(timer.current)
  }, [status, error, load])
  const step = currentStep({ introSeen, accountSeen, status })
  const connected = Boolean(status?.key && status?.account?.connected)
  const saved = (status?.profile?.items || []).find(item => item.kind === 'backup')
  // A div, not a main: the app shell already holds the page in its <main>.
  return <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
    <header>
      <h1 className="text-2xl font-semibold text-content">☁ LDS Cloud</h1>
      <p className="mt-2 max-w-2xl text-sm text-content-muted">No NVIDIA GPU? Run the whole studio on a rented GPU and use it from
        your browser. LDS rents the machine, installs itself on it and opens it for you.</p>
    </header>
    {error && <p role="alert" className="text-sm text-amber-500">{error.message}</p>}
    {status?.machine?.phase === 'gone' && <p role="status" className="text-sm text-content-muted">
      {phaseInfo('gone').title}: {phaseInfo('gone').text}</p>}
    {!status?.machine && status?.previous?.patreon?.message && <p role="status" className="text-sm text-amber-500">
      {status.previous.patreon.message}</p>}
    {status === null && !error && <p className="text-sm text-content-muted">Loading…</p>}
    {status !== null && <>
      <Step number={1} title="What you get" step={step} done={step > 1}>
        <Intro onNext={() => { remember(STORE.intro); setIntroSeen(true) }} />
      </Step>
      <Step number={2} title="Your vast.ai account" step={step} done={step > 2}>
        <Account onNext={() => { remember(STORE.account); setAccountSeen(true) }} />
      </Step>
      <Step number={3} title="Connect LDS to your account" step={step} done={connected}>
        <Connect status={status} onSaved={load} />
      </Step>
      <Step number={4} title="Choose your machine" step={step} done={step > 4}>
        <Offers status={status} onRented={load} />
      </Step>
      <Step number={5} title="Your machine" step={step} done={status.machine?.phase === 'ready'}>
        {status.machine && status.problem && status.problem !== status.account?.reason && <p role="alert" className="text-amber-500">
          {status.problem}</p>}
        {status.machine && status.needs_key && <Connect status={status} onSaved={load} />}
        {status.machine && <Machine machine={status.machine} sync={sync} saved={saved} credit={status.account?.credit}
          onChanged={load} />}
      </Step>
      {(connected || status.profile?.items?.length > 0) && <>
        <Exchange sync={sync} saved={saved} ready={status.machine?.phase === 'ready'} onMove={onMove} />
        <CloudProfile profile={status.profile} onChanged={load} />
      </>}
    </>}
  </div>
}
