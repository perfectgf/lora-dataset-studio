/**
 * What the LDS Cloud page offers before Stop and Destroy, and what it warns about: a wrong button here
 * erases someone's work or leaves a machine billed.
 */
import assert from 'node:assert/strict'
import test from 'node:test'

import { render } from './support/mountJsx.mjs'

const { StopDialog, DestroyDialog, LeaveProgress } = await import('../src/components/ldsCloud/LeaveMachine.jsx')
const { InstallTrouble, RentalNotes } = await import('../src/components/ldsCloud/MachineNotes.jsx')
const { Preparation } = await import('../src/pages/LdsCloudPage.jsx')
const { ArrivingNotice } = await import('../src/components/ldsCloud/Arriving.jsx')

const buttons = (html) => [...html.matchAll(/<button[^>]*>([^<]*)<\/button>/g)].map((m) => m[1])
const now = () => Date.now() / 1000
const QUIET = { known: true, running: [], not_saved: [], problems: [] }

test('Stop saves first only while LDS answers on the machine', () => {
  const ready = render(StopDialog, { machine: { phase: 'ready' }, report: QUIET })
  assert.deepEqual(buttons(ready), ['Save and stop', 'Stop now', 'Cancel'])
  assert.doesNotMatch(ready, /interrupts/)
  assert.deepEqual(buttons(render(StopDialog, { machine: { phase: 'installing' } })), ['Stop now', 'Cancel'])
})

test('Stop gives the price of this machine, and points to Destroy only while LDS can save the work first', () => {
  const machine = { phase: 'ready', stopped_per_day: 2, destroy_pays_after: 7 }
  const ready = render(StopDialog, { machine, report: QUIET })
  assert.match(ready, /costs only its disk, \$2\.00 a day for this one\. /)
  assert.match(ready, /For a break longer than about 7 h, Destroy costs less/)
  assert.doesNotMatch(render(StopDialog, { machine: { ...machine, phase: 'installing' } }), /Destroy/)
  assert.match(render(StopDialog, { machine: { phase: 'ready' }, report: QUIET }), /costs only its disk\. /)
})

test('Stop and Destroy say what they interrupt, also on a machine whose LDS does not tell', () => {
  const machine = { id: '1', phase: 'ready', used: true }
  for (const Dialog of [StopDialog, DestroyDialog]) {
    assert.match(render(Dialog, { machine, report: { ...QUIET, running: ['a LoRA training'] } }),
      /In progress on the machine: a LoRA training\./)
    assert.match(render(Dialog, { machine, report: null }), /interrupts any training or generation/)
  }
})

test('Destroy names what the save leaves out', () => {
  const machine = { id: '1', phase: 'ready', used: true }
  const html = render(DestroyDialog, { machine, report: { ...QUIET, not_saved: ['1 image bank'] } })
  assert.deepEqual(buttons(html), ['Save and destroy', 'Cancel'])
  assert.match(html, /erased with the machine: 1 image bank\./)
  assert.match(render(DestroyDialog, { machine, report: null }), /Image banks and videos are not saved/)
})

test('a machine that hands over everything loses only what it names', () => {
  const machine = { id: '1', phase: 'ready', used: true }, whole = { ...QUIET, whole: true }
  const html = render(DestroyDialog, { machine, report: whole })
  assert.match(html, /image banks, videos/)
  assert.doesNotMatch(html, /Not saved|Also erased/)
  assert.match(render(DestroyDialog, { machine, report: { ...whole, not_saved: ['1 model merged there or added by hand'] } }),
    /erased with the machine: 1 model merged there/)
})

test('a machine the earlier work could not reach is saved beside it, and the page says which one comes back', () => {
  const machine = { id: '1', phase: 'ready', used: true }, whole = { ...QUIET, whole: true }
  assert.match(render(DestroyDialog, { machine, report: whole }), /puts it back on your next machine/)
  const html = render(DestroyDialog, { machine, report: { ...whole, aside: true } })
  assert.match(html, /beside your earlier work, which your next machine starts from/)
  assert.doesNotMatch(html, /puts it back/)
  const failed = [{ id: 'work:1', kind: 'work', key: '1', label: 'Bringing your work back', message: 'The disk is too small.' }]
  assert.match(render(Preparation, { prepare: { state: 'done', total: 2, failed } }), /Your earlier work stays saved on this computer/)
})

test('the preparation shows what runs, when to open LDS there, and offers what failed again', () => {
  const active = [{ kind: 'work', key: 'a', label: 'Bringing your work back', done: 1, total: 2 },
    { kind: 'setup', key: 'masks', label: 'Installing masks' }]
  const running = render(Preparation, { prepare: { state: 'running', done: 1, total: 6, active, opens: false } })
  assert.match(running, /1 of 6 done.*Bringing your work back \(50%\).*Installing Person masks.*Wait a moment/)
  const failed = [{ kind: 'setup', key: 'masks', label: 'Installing masks', message: 'No space left.' }]
  const later = render(Preparation, { prepare: { state: 'running', done: 3, total: 6, active: [], opens: true, failed },
    back: { state: 'running' } })
  assert.match(later, /still coming back/)
  assert.doesNotMatch(later, /Wait a moment/)
  assert.deepEqual(buttons(later), [])
  assert.deepEqual(buttons(render(Preparation, { prepare: { state: 'done', total: 6, failed } })), ['Try again'])
  assert.equal(render(Preparation, { prepare: null, back: null }), '')
})

test('the machine itself says what is still on its way, and nothing once it is there', () => {
  assert.match(render(ArrivingNotice, { state: 'coming', bytes: 0 }), /on its way.*Wait before you change anything/)
  assert.match(render(ArrivingNotice, { state: 'placed', bytes: 1.2e9 }), /1\.2 GB of your saved files are still coming/)
  assert.equal(render(ArrivingNotice, { state: 'placed', bytes: 0 }), '')
  assert.equal(render(ArrivingNotice, { state: '', bytes: 0 }), '')
})

test('a stopped machine is offered a start before its work is destroyed, with the age of the last save', () => {
  const machine = { id: '1', phase: 'stopped', used: true }
  const saved = render(DestroyDialog, { machine, saved: { machine: '1', at: now() - 7200 } })
  assert.deepEqual(buttons(saved), ['Start it to save first', 'Destroy without saving', 'Cancel'])
  assert.match(saved, /The last save on this computer was 2 h ago\./)
  assert.match(render(DestroyDialog, { machine, saved: { machine: 'another', at: now() } }), /Nothing from this machine is saved/)
  const unused = render(DestroyDialog, { machine: { ...machine, used: false } })
  assert.deepEqual(buttons(unused), ['Destroy', 'Cancel'])
  assert.match(unused, /nothing to save/)
})

test('a Stop or Destroy that did not end always leaves a way out', () => {
  assert.deepEqual(buttons(render(LeaveProgress, { job: { action: 'stop', state: 'saving' } })), [])
  assert.deepEqual(buttons(render(LeaveProgress, { job: { action: 'stop', state: 'save_failed', message: 'no' } })),
    ['Try again', 'Stop without saving', 'Keep it running'])
  assert.deepEqual(buttons(render(LeaveProgress, { job: { action: 'destroy', state: 'save_failed', message: 'no' } })),
    ['Try again', 'Destroy without saving', 'Keep the machine'])
  const failed = render(LeaveProgress, { job: { action: 'destroy', state: 'failed', message: 'Still billed.' } })
  assert.deepEqual(buttons(failed), ['Keep the machine'])
  assert.match(failed, /Still billed\./)
})

test('low credit and the end of the rental raise a warning, and only then', () => {
  const machine = { phase: 'ready', per_hour: 0.5, ends_at: now() + 30 * 86400 }
  const fine = render(RentalNotes, { machine, credit: 10 })
  assert.match(fine, /\$10\.00 of vast\.ai credit left, about 20 h at this price · rental ends /)
  assert.doesNotMatch(fine, /role="alert"/)
  assert.match(render(RentalNotes, { machine, credit: 1 }), /Your vast\.ai credit is low\./)
  assert.match(render(RentalNotes, { machine, credit: 0 }), /You have no vast\.ai credit left\./)
  assert.match(render(RentalNotes, { machine: { ...machine, ends_at: now() + 5.5 * 3600 }, credit: 10 }), /This rental ends in 5 h/)
  assert.match(render(RentalNotes, { machine: { ...machine, ends_at: now() - 60 }, credit: 10 }), /This rental has ended/)
  assert.equal(render(RentalNotes, { machine: { phase: 'ready' }, credit: null }), '')
})

test('an installation that is stuck or incomplete says what to do', () => {
  const stuck = { phase: 'installing', silent_since: now() - 3 * 3600 }
  const first = render(InstallTrouble, { machine: stuck })
  assert.match(first, /Destroy it and rent another one/)
  assert.deepEqual(buttons(first), ['Open the machine&#x27;s portal'])
  assert.doesNotMatch(render(InstallTrouble, { machine: { ...stuck, used: true } }), /Destroy/)
  assert.equal(render(InstallTrouble, { machine: { ...stuck, silent_since: now() - 60 } }), '')
  assert.equal(render(InstallTrouble, { machine: { phase: 'ready' }, report: QUIET }), '')
  assert.match(render(InstallTrouble, { machine: { phase: 'ready' }, report: { ...QUIET, problems: ['Ollama is missing'] } }),
    /The installation is not complete: Ollama is missing\./)
})
