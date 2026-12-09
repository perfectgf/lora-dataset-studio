// ☁ LDS Cloud: from this LDS, a guided way to run the whole studio on a rented vast.ai GPU.
// Five steps: what you get, your vast.ai account, connect LDS, choose a machine, your machine.
import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch, postJson } from '../api/fetchClient'
import { useToast } from '../components/common/Toast'
import VastLink from '../components/common/VastLink'
import VastReferralDisclosure from '../components/common/VastReferralDisclosure'
import { INPUT_CLASS } from '../components/settings/primitives'
import { VAST_REFERRAL_ID, vastSignupUrl } from '../utils/vastReferral'
import {
  BASE, LOW_CREDIT, SIGNUP_DISCLOSURE, currentStep, formatDollars, formatDuration, offerLine, phaseInfo, pollDelay,
} from '../utils/ldsCloud'

const BTN = 'min-h-10 inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm font-medium hover:bg-surface-raised disabled:opacity-50'
const PRIMARY = 'min-h-10 inline-flex items-center gap-2 rounded-md border border-primary bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground no-underline hover:bg-primary/90 disabled:opacity-50'
const DANGER = 'min-h-10 inline-flex items-center gap-2 rounded-md border border-red-500/60 px-3 py-2 text-sm font-medium text-red-400 hover:bg-red-500/10 disabled:opacity-50'
const LINK = 'text-primary underline'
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
    className={'rounded-xl border p-5 ' + (current ? 'border-primary/50 bg-surface' : 'border-border bg-surface/40')}>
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
      <li>The whole studio on an RTX 4090 or 5090: datasets, captions, the LDS Studio and LoRA training, in your browser.</li>
      <li>About $0.45 to $0.55 per hour while the machine runs, plus its first downloads. You pay vast.ai directly, from prepaid credit (from $5, by card or crypto).</li>
      <li>Your work lives on the machine. <strong>Stop</strong> keeps everything and costs only the disk (about $1 a day). <strong>Destroy</strong> erases it: back up first.</li>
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
    try { await postJson(`${BASE}/rent`, { offer_id: chosen.id, confirm: true }); await onRented() } catch (e) {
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
        the {chosen.gpu} and its disk, until you stop or destroy the machine here.</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={PRIMARY} onClick={rent} disabled={busy}>{busy ? 'Renting…' : 'Rent now'}</button>
        <button type="button" className={BTN} onClick={() => setChosen(null)} disabled={busy}>Cancel</button>
      </div>
    </div>}
  </>
}

function Machine({ machine, onChanged }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const info = phaseInfo(machine.phase)
  const since = machine.rented_at ? Date.now() / 1000 - machine.rented_at : null
  const act = async (path, body = {}) => {
    setBusy(true)
    try { await postJson(`${BASE}/machine/${path}`, body); await onChanged() } catch (e) { toast.error(e.message) } finally {
      setBusy(false); setConfirming(false)
    }
  }
  const open = async () => {
    setBusy(true)
    try {
      const { url } = await postJson(`${BASE}/machine/open`, {})
      window.open(url, '_blank', 'noopener,noreferrer')
    } catch (e) { toast.error(e.message) } finally { setBusy(false) }
  }
  const running = ['starting', 'installing', 'ready'].includes(machine.phase)
  return <>
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <strong className="text-content">{info.title}{info.busy ? '…' : ''}</strong>
      <span className="text-content-muted">{[machine.gpu, machine.where, machine.per_hour ? `${formatDollars(machine.per_hour)} per hour` : '',
        since ? `rented ${formatDuration(since)} ago` : ''].filter(Boolean).join(' · ')}</span>
    </div>
    <p className="text-content-muted">{info.text}{machine.message ? ` (${machine.message})` : ''}</p>
    <div className="flex flex-wrap gap-2">
      {machine.phase === 'ready' && <button type="button" className={PRIMARY} onClick={open} disabled={busy}>Open LDS Cloud</button>}
      {running && <button type="button" className={BTN} onClick={() => act('stop')} disabled={busy}>Stop</button>}
      {machine.phase === 'stopped' && <button type="button" className={PRIMARY} onClick={() => act('start')} disabled={busy}>Start again</button>}
      <button type="button" className={DANGER} onClick={() => setConfirming(true)} disabled={busy}>Destroy…</button>
    </div>
    {machine.phase === 'ready' && <p className="text-xs text-content-muted">The first time, your browser warns about the machine's own
      certificate: choose Advanced, then Continue. The link signs you in; do not share it.</p>}
    {confirming && <div role="alertdialog" aria-label="Confirm the destruction" className="space-y-2 rounded-lg border border-red-500/50 p-3">
      <p>Destroy erases everything on the machine and ends every charge. Keep your work first: in LDS Cloud, open
        <strong> Datasets → Back up everything</strong> and download the archive.</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={DANGER} onClick={() => act('destroy', { confirm: true })} disabled={busy}>Destroy now</button>
        <button type="button" className={BTN} onClick={() => setConfirming(false)} disabled={busy}>Cancel</button>
      </div>
    </div>}
  </>
}

export default function LdsCloudPage() {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [introSeen, setIntroSeen] = useState(() => remembered(STORE.intro))
  const [accountSeen, setAccountSeen] = useState(() => remembered(STORE.account))
  const timer = useRef(null)
  const load = useCallback(async () => {
    try { setStatus(await apiFetch(`${BASE}/status`, { background: true })); setError('') } catch (e) { setError(e.message) }
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!status?.machine) return undefined
    timer.current = setTimeout(load, pollDelay(status.machine))
    return () => clearTimeout(timer.current)
  }, [status, load])
  const step = currentStep({ introSeen, accountSeen, status })
  const connected = Boolean(status?.key && status?.account?.connected)
  // A div, not a main: the app shell already holds the page in its <main>.
  return <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
    <header>
      <h1 className="text-2xl font-semibold text-content">☁ LDS Cloud</h1>
      <p className="mt-2 max-w-2xl text-sm text-content-muted">No NVIDIA GPU? Run the whole studio on a rented GPU and use it from
        your browser. LDS rents the machine, installs itself on it and opens it for you.</p>
    </header>
    {error && <p role="alert" className="text-sm text-amber-500">{error}</p>}
    {status?.machine?.phase === 'gone' && <p role="status" className="text-sm text-content-muted">
      {phaseInfo('gone').title}: {phaseInfo('gone').text}</p>}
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
        {status.machine && <Machine machine={status.machine} onChanged={load} />}
      </Step>
    </>}
  </div>
}
