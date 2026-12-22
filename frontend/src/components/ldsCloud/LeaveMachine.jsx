// Stop and Destroy on the LDS Cloud page: what each interrupts, saves and erases, then how it went.
// LDS saves the machine's work on this computer first, which only a machine that answers allows.
import { formatDollars, formatDuration, isLeaving, percent } from '../../utils/ldsCloud'
import { BTN, DANGER, PRIMARY } from './styles'

const BOX = 'space-y-2 rounded-lg border p-3 '
const WARNING = BOX + 'border-red-500/50'

// `report` is what the machine last said of itself (sync.report): its own words, counts only. A machine
// with an earlier LDS says nothing.
function InProgress({ report, action }) {
  if (!report?.known) return <p>{action} interrupts any training or generation in progress on the machine.</p>
  if (!report.running.length) return null
  return <p className="text-amber-500">In progress on the machine: {report.running.join(', ')}. {action} interrupts it.</p>
}

// `whole`: that machine hands over everything the person made there. One with an earlier LDS does not.
function NotSaved({ report }) {
  if (report?.whole) {
    return report.not_saved.length > 0 && <p className="text-amber-500">Not saved, and erased with the machine:{' '}
      {report.not_saved.join(', ')}. Download what you want to keep first.</p>
  }
  return <>
    {report?.known
      ? report.not_saved.length > 0 && <p className="text-amber-500">Not saved, and erased with the machine:{' '}
        {report.not_saved.join(', ')}. Download what you want to keep first.</p>
      : <p>Image banks and videos are not saved: download what you want to keep first.</p>}
    <p className="text-content-muted">Also erased: the intermediate saves of a training that you did not import, and what
      plugins keep on the machine.</p>
  </>
}

export function StopDialog({ machine, report, busy, onStop, onCancel }) {
  const ready = machine.phase === 'ready'
  const price = formatDollars(machine.stopped_per_day)
  return <div role="alertdialog" aria-label="Confirm the stop" className={BOX + 'border-primary/50 bg-primary/5'}>
    <p>Stop keeps your files on the machine and costs only its disk{price && `, ${price} a day for this one`}. Its GPU can be
      rented to someone else meanwhile, and you would wait for it to start again.{ready
        ? ' Save your work on this computer first to have it in any case.'
        : ' LDS is not answering on the machine, so its work cannot be saved on this computer first.'}</p>
    {ready && machine.destroy_pays_after > 0 && <p>For a break longer than about {formatDuration(machine.destroy_pays_after * 3600)},
      Destroy costs less: LDS saves your work on this computer, then puts it back on your next machine.</p>}
    <InProgress report={report} action="Stop" />
    <div className="flex flex-wrap gap-2">
      {ready && <button type="button" className={PRIMARY} onClick={() => onStop({ save: true })} disabled={busy}>Save and stop</button>}
      <button type="button" className={BTN} onClick={() => onStop()} disabled={busy}>Stop now</button>
      <button type="button" className={BTN} onClick={onCancel} disabled={busy}>Cancel</button>
    </div>
  </div>
}

export function DestroyDialog({ machine, report, saved, busy, onDestroy, onStart, onCancel }) {
  const ready = machine.phase === 'ready'
  const canStart = machine.used && ['stopped', 'failed'].includes(machine.phase)
  const lastSave = saved?.at && saved.machine === machine.id ? formatDuration(Date.now() / 1000 - saved.at) : ''
  return <div role="alertdialog" aria-label="Confirm the destruction" className={WARNING}>
    <p>Destroy erases the machine and ends every charge.{ready && <> LDS first saves your work on this computer ({report?.whole
      ? 'settings without API keys, datasets, image banks, videos, training runs with their saves, LoRAs, pictures and plugin data'
      : 'settings without API keys, datasets, training runs, LoRAs trained by LDS and Test Studio pictures'}) {report?.aside
      ? 'beside your earlier work, which your next machine starts from.' : 'and puts it back on your next machine.'}</>}</p>
    {ready && <><InProgress report={report} action="Destroy" /><NotSaved report={report} /></>}
    {!ready && !machine.used && <p>LDS was never ready on it, so there is nothing to save.</p>}
    {!ready && machine.used && <p className="text-amber-500">LDS is not answering on the machine, so its work cannot be saved
      first. {lastSave ? `The last save on this computer was ${lastSave} ago.` : 'Nothing from this machine is saved on this computer.'}
      {['starting', 'installing', 'restarting'].includes(machine.phase) && ' Wait until it is ready to save it first.'}</p>}
    <div className="flex flex-wrap gap-2">
      {canStart && <button type="button" className={BTN} onClick={onStart} disabled={busy}>Start it to save first</button>}
      <button type="button" className={DANGER} disabled={busy}
        onClick={() => onDestroy(ready ? {} : { skip_save: true })}>
        {ready ? 'Save and destroy' : machine.used ? 'Destroy without saving' : 'Destroy'}</button>
      <button type="button" className={BTN} onClick={onCancel} disabled={busy}>Cancel</button>
    </div>
  </div>
}

// The Stop or Destroy under way, or why it did not end: it runs in LDS, whatever the page does.
export function LeaveProgress({ job, backup, busy, onRetry, onSkipSave, onKeep }) {
  const stop = job.action === 'stop'
  if (isLeaving(job)) {
    return <p role="status" className="text-content-muted">{job.state === 'saving'
      ? <>Saving your work to this computer{backup?.state === 'running' && percent(backup.done, backup.total)}… The machine
        is {stop ? 'stopped' : 'destroyed'} right after. Keep LDS open: if you
        close it, it finishes this the next time it runs, and the machine stays billed until then.</>
      : stop ? 'Stopping the machine…' : 'Destroying the machine…'}</p>
  }
  const unsaved = job.state === 'save_failed'
  return <div role="alertdialog" aria-label={stop ? 'The machine was not stopped' : 'The machine was not destroyed'} className={WARNING}>
    <p className="text-amber-500">{job.message}</p>
    <div className="flex flex-wrap gap-2">
      {unsaved && <button type="button" className={BTN} onClick={onRetry} disabled={busy}>Try again</button>}
      {unsaved && <button type="button" className={stop ? BTN : DANGER} onClick={onSkipSave} disabled={busy}>
        {stop ? 'Stop without saving' : 'Destroy without saving'}</button>}
      <button type="button" className={BTN} onClick={onKeep} disabled={busy}>{stop ? 'Keep it running' : 'Keep the machine'}</button>
    </div>
  </div>
}
