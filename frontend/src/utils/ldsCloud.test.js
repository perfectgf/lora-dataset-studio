import test from 'node:test'
import assert from 'node:assert/strict'
import {
  currentStep, formatDollars, formatDuration, offerLine, phaseInfo, pollDelay, FAST_POLL_MS, SLOW_POLL_MS,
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
})

test('the page polls fast only while the machine is busy', () => {
  assert.equal(pollDelay({ phase: 'installing' }), FAST_POLL_MS)
  assert.equal(pollDelay({ phase: 'ready' }), SLOW_POLL_MS)
  assert.equal(phaseInfo('unknown').title, phaseInfo('starting').title)
})
