import test from 'node:test'
import assert from 'node:assert/strict'
import {
  currentStep, datasetDetail, formatBytes, formatDollars, formatDuration, isMoving, leaveJob, loraDetail, machinePrice, offerLine, phaseInfo,
  pollDelay, prepareLine, priceCap, profileDetail, profileLabel, rentalEnd, returnLine, stepLine, waitingLine, FAST_POLL_MS, SLOW_POLL_MS,
} from './ldsCloud.js'

test('the walkthrough goes from the introduction to the machine, skipping what is already done', () => {
  assert.equal(currentStep({}), 1)
  assert.equal(currentStep({ introSeen: true, status: { key: false } }), 2)
  assert.equal(currentStep({ introSeen: true, accountSeen: true, status: { key: false } }), 3)
  assert.equal(currentStep({ introSeen: true, status: { key: true, account: { connected: false } } }), 3)
  // A key already saved for cloud training: straight to the machines.
  assert.equal(currentStep({ status: { key: true, account: { connected: true } } }), 4)
  assert.equal(currentStep({ status: { key: true, account: { connected: true }, machine: { phase: 'installing' } } }), 5)
  assert.equal(currentStep({ status: { key: true, account: { connected: true }, machine: { phase: 'gone' } } }), 4)
})

test('prices, durations and offers read the way the page says them', () => {
  assert.equal(formatDollars(0.508), '$0.51')
  assert.equal(formatDollars(12.345), '$12.35')
  assert.equal(formatDollars(0.004), 'under $0.01')
  assert.equal(formatDollars(null), '')
  assert.equal(formatDuration(40), 'under a minute')
  assert.equal(formatDuration(720), '12 min')
  assert.equal(formatDuration(4320), '1 h 12')
  assert.equal(offerLine({ gpu: 'RTX 4090', where: 'Washington, US', per_hour: 0.508, estimate: 1.1 }, 2),
    'RTX 4090 · Washington, US · $0.51 per hour · about $1.10 for 2 hours with the first downloads')
  assert.equal(offerLine({ gpu: 'RTX 4090', per_hour: 0.53, disk_gb: 210, estimate: 1.2 }, 2),
    'RTX 4090 · $0.53 per hour with a 210 GB disk · about $1.20 for 2 hours with the first downloads')
  assert.equal(priceCap(0.518, 0.05), 0.544)
})

test('the page polls fast only while the machine is busy', () => {
  assert.equal(pollDelay({ phase: 'installing' }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'ready' }), SLOW_POLL_MS)
  assert.equal(phaseInfo('unknown').title, phaseInfo('starting').title)
})

test('the page polls fast while LDS prepares the machine or saves it before Destroy', () => {
  assert.equal(pollDelay({ phase: 'ready' }, { prepare: { state: 'running' } }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'ready' }, { return: { state: 'running' } }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'ready' }, { destroy: { state: 'saving' } }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'ready' }, { prepare: { state: 'done' }, destroy: { state: 'save_failed' } }), SLOW_POLL_MS)
})

test('a machine that holds work is never sent to Destroy by its state', () => {
  assert.match(phaseInfo('failed').text, /Destroy it/)
  assert.doesNotMatch(phaseInfo('failed', true).text, /Destroy/)
  for (const phase of ['waiting', 'unreachable']) assert.doesNotMatch(phaseInfo(phase).text, /Destroy/)
  assert.equal(pollDelay({ phase: 'unreachable' }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'waiting' }), SLOW_POLL_MS)          // its GPU can stay rented for days
})

test('the Stop or Destroy under way is shown before one that did not end', () => {
  assert.equal(leaveJob(null), null)
  assert.equal(leaveJob({ stop: { state: 'done' }, destroy: null }), null)
  assert.equal(leaveJob({ stop: { state: 'saving' }, destroy: { state: 'save_failed' } }).action, 'stop')
  assert.deepEqual(leaveJob({ stop: { state: 'failed', message: 'no' } }), { state: 'failed', message: 'no', action: 'stop' })
  assert.equal(pollDelay({ phase: 'ready' }, { stop: { state: 'saving' } }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'ready' }, { stop: { state: 'save_failed' } }), SLOW_POLL_MS)
})

test('the end of the rental calls for a warning two days before', () => {
  const now = 1_800_000_000
  assert.equal(rentalEnd(null), null)
  assert.equal(rentalEnd(now + 30 * 86400, now).soon, false)
  const { soon, over, left } = rentalEnd(now + 5 * 3600, now)
  assert.deepEqual({ soon, over, left }, { soon: true, over: false, left: '5 h' })
  assert.equal(rentalEnd(now - 1, now).over, true)
})

test('the cloud profile reads as labels, sizes and times', () => {
  assert.equal(formatBytes(1_234_567_890), '1.2 GB')
  assert.equal(formatBytes(56_075_028), '56 MB')
  assert.equal(formatBytes(null), '')
  const labels = { krea_model: 'Krea 2 base model (Turbo)' }
  assert.equal(profileLabel({ kind: 'setup', key: 'krea_model', action: 'krea_model', label: '' }, a => labels[a] || a),
    'Krea 2 base model (Turbo)')
  assert.equal(profileLabel({ kind: 'setup', key: 'x', action: 'x', label: 'Plugin model' }), 'Plugin model')
  // An older name kept in the profile gives way to the one Setup shows now.
  assert.equal(profileLabel({ kind: 'setup', key: 'krea_model', label: 'krea file' }, a => labels[a] || a), 'Krea 2 base model (Turbo)')
  assert.equal(profileDetail({ kind: 'models', model_kind: 'lora', detail: 'v1 · Pony', bytes: 56_075_028, seconds: 46 }),
    'LoRA · v1 · Pony · 56 MB · under a minute')
  assert.equal(profileDetail({ kind: 'plugins', members: true, bytes: null, seconds: 45 }), 'Members plugin · under a minute')
  assert.equal(profileDetail({ kind: 'setup', bytes: 9e9, seconds: 195 }), 'Setup · 9.0 GB · about 3 min')
  assert.equal(profileDetail({ kind: 'backup', detail: 'Your work', bytes: 2e9, at: 1000, seconds: 545 }, 1000 + 7200),
    'Your work · 2.0 GB · saved 2 h ago · about 9 min')
})

test('a stopped machine shows the price of its disk, not the hourly price of its GPU', () => {
  const machine = { per_hour: 0.497, stopped_per_day: 2 }
  assert.equal(machinePrice({ ...machine, phase: 'ready' }), '$0.50 per hour')
  assert.equal(machinePrice({ ...machine, phase: 'stopped' }), '$2.00 a day while stopped')
  assert.equal(machinePrice({ ...machine, phase: 'waiting' }), '$2.00 a day while stopped')
  assert.equal(machinePrice({ phase: 'unreachable' }), '')
})

test('the preparation says where it is and how it ended', () => {
  const label = (a) => ({ krea_vae: 'Krea 2 VAE' }[a] || a)
  assert.equal(prepareLine({ state: 'running', done: 7, total: 12, active: [] }), 'Preparing your machine: 7 of 12 done')
  assert.equal(prepareLine({ state: 'running', done: 0, total: 0 }), 'Preparing your machine')
  assert.equal(stepLine({ kind: 'setup', key: 'krea_vae', label: 'Installing krea_vae', done: 2, total: 5 }, label), 'Installing Krea 2 VAE (40%)')
  assert.equal(stepLine({ kind: 'setup', key: 'aitoolkit_install', label: 'Installing AI Toolkit' }, label), 'Installing AI Toolkit')
  assert.equal(stepLine({ kind: 'work', key: '20261222-1', label: 'Bringing your work back', done: 0, total: 9 }, label),
    'Bringing your work back (0%)')
  assert.equal(prepareLine({ state: 'done', total: 5, failed: [{}] }), 'Your machine is prepared: 4 of 5 items put back.')
  assert.equal(prepareLine({ state: 'done', total: 1 }), 'Your machine is prepared: 1 item put back.')
  assert.equal(prepareLine({ state: 'done', total: 0, failed: [] }), '')
  assert.equal(prepareLine(null), '')
})

test('the larger files that come back behind the person are followed to their end', () => {
  assert.equal(returnLine({ state: 'running', done: 1.2e9, total: 8e9 }),
    'Your larger files are still coming back: 1.2 GB of 8.0 GB. You can already work.')
  assert.equal(returnLine({ state: 'running' }), 'Your larger files are still coming back. You can already work.')
  assert.equal(returnLine({ state: 'paused', message: 'It stopped.' }), 'It stopped.')
  assert.equal(returnLine({ state: 'done', lost: 0 }), 'All your saved files are back.')
  assert.match(returnLine({ state: 'done', lost: 2 }), /except 2 /)
  assert.equal(returnLine(null), '')
})

test('the page follows closely what moves between the machine and this computer, and only then', () => {
  const ready = { phase: 'ready' }
  for (const name of ['prepare', 'return', 'datasets', 'bring', 'backup']) assert.equal(isMoving({ [name]: { state: 'running' } }), true)
  assert.equal(isMoving({ waiting: [{ id: 1 }] }, ready), true)
  assert.equal(isMoving({ waiting: [{ id: 1 }] }, { phase: 'stopped' }), false)
  assert.equal(isMoving({ waiting: [{ id: 1, error: 'Full.' }] }, ready), false)
  assert.equal(isMoving({ waiting: [{ id: 1 }], datasets: { state: 'paused' } }, ready), false)
  assert.equal(isMoving({ bring: { state: 'done' } }, ready), false)
})

test('a dataset or a LoRA says what it holds, and whether this computer has it', () => {
  assert.equal(datasetDetail({ images: 1, runs: 2, here: 'Alice' }), '1 image · 2 training runs · you have it here as "Alice"')
  assert.equal(datasetDetail({ images: 0, bytes: 0, sent_at: 1000 }, 8200), '0 images · sent 2 h ago')
  assert.equal(datasetDetail({ images: 12, loras: 1, here: null }), '12 images · 1 LoRA')
  assert.equal(loraDetail({ bytes: 56_075_028, root: 'loras', here: true }), '56 MB · in your ComfyUI')
  assert.match(loraDetail({ bytes: 1e9, root: 'output' }), /last save of a training/)
  const item = { id: 3, name: 'Alice', error: '' }
  assert.equal(waitingLine(item, { state: 'running', id: 3, done: 1, total: 4 }, true), 'sending to the machine (25%)')
  assert.equal(waitingLine(item, { state: 'running', id: 2 }, true), 'goes next')
  assert.equal(waitingLine(item, null, false), 'goes to your machine as soon as it is ready')
  assert.equal(waitingLine({ ...item, error: 'Full.' }, null, true), 'Full.')
})
