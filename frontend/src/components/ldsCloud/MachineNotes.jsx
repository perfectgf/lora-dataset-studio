// What can cost the person money or files on their rented machine: credit running out, the rental
// ending, an installation that is stuck or incomplete.
import VastLink from '../common/VastLink'
import { LOW_CREDIT, STUCK_SECONDS, formatDollars, formatDuration, rentalEnd } from '../../utils/ldsCloud'
import { BTN, LINK } from './styles'

export function RentalNotes({ machine, credit }) {
  const known = typeof credit === 'number'
  const running = ['starting', 'installing', 'restarting', 'ready'].includes(machine.phase)
  const end = rentalEnd(machine.ends_at)
  const facts = [
    known && credit > 0 ? `${formatDollars(credit)} of vast.ai credit left${running && machine.per_hour
      ? `, about ${formatDuration((credit / machine.per_hour) * 3600)} at this price` : ''}` : '',
    end && !end.soon ? `rental ends ${end.date}` : '',
  ].filter(Boolean)
  return <>
    {facts.length > 0 && <p className="text-xs text-content-muted">{facts.join(' · ')}</p>}
    {known && credit < LOW_CREDIT && <p role="alert" className="text-amber-500">
      {credit > 0 ? 'Your vast.ai credit is low.' : 'You have no vast.ai credit left.'} At zero, vast.ai stops the machine, then
      destroys it with your files unless a card is saved there. <VastLink path="/billing/" className={LINK}>Add credit</VastLink></p>}
    {end?.soon && <p role="alert" className="text-amber-500">{end.over
      ? 'This rental has ended: once stopped, the machine does not start again, and vast.ai can erase it with your files.'
      : `This rental ends in ${end.left}. After that the machine does not start again, and vast.ai can erase it with your files.`}</p>}
  </>
}

export function InstallTrouble({ machine, report, busy, onPortal }) {
  const silent = machine.silent_since ? Date.now() / 1000 - machine.silent_since : 0
  if (['starting', 'installing', 'restarting'].includes(machine.phase) && silent > STUCK_SECONDS) {
    return <div role="alert" className="space-y-2 rounded-lg border border-border p-3">
      <p className="text-amber-500">This is taking much longer than usual ({formatDuration(silent)}). {machine.used
        ? 'Stop the machine, then start it again: LDS repairs its installation at each start.'
        : 'Destroy it and rent another one, or stop it and start it again: LDS repairs its installation at each start.'}</p>
      {machine.phase !== 'starting' && <>
        <p className="text-content-muted">The machine's portal shows what LDS was doing: open its Logs, then lds-provision. The
          first time, your browser warns about the machine's own certificate (Advanced, then Continue).</p>
        <button type="button" className={BTN} onClick={onPortal} disabled={busy}>Open the machine's portal</button>
      </>}
    </div>
  }
  if (machine.phase !== 'ready' || !report?.problems?.length) return null
  return <p role="alert" className="text-amber-500">The installation is not complete: {report.problems.join('; ')}. LDS tries
    again each time the machine starts.</p>
}
