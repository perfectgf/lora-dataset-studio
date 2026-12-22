import test from 'node:test'
import assert from 'node:assert/strict'
import {
  currentStep, formatBytes, formatDollars, formatDuration, leaveJob, machinePrice, offerLine, phaseInfo, pollDelay, prepareLine,
  priceCap, profileDetail, profileLabel, rentalEnd, FAST_POLL_MS, SLOW_POLL_MS,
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
  assert.equal(prepareLine({ state: 'running', done: 7, total: 12, step: 'setup', key: 'krea_vae', current: 'x',
    progress: { done: 2, total: 5 } }, label), 'Preparing your machine: 7/12 · Installing Krea 2 VAE (40%)')
  assert.equal(prepareLine({ state: 'running', done: 0, total: 3, step: 'restore', current: 'Restoring your saved work' }),
    'Preparing your machine: 0/3 · Restoring your saved work')
  assert.equal(prepareLine({ state: 'done', total: 5, failed: [{}] }), 'Your machine is prepared: 4 of 5 items put back.')
  assert.equal(prepareLine({ state: 'done', total: 1 }), 'Your machine is prepared: 1 item put back.')
  assert.equal(prepareLine({ state: 'done', total: 0, failed: [] }), '')
  assert.equal(prepareLine(null), '')
})
