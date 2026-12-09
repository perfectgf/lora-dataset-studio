import test from 'node:test'
import assert from 'node:assert/strict'
import { asksWhereLdsRuns, CLOUD_PATH, RUN_PLACES } from './setupJourney.js'

test('Setup asks where LDS runs first, except on a machine LDS Cloud rented', () => {
  assert.equal(asksWhereLdsRuns({}), true)
  assert.equal(asksWhereLdsRuns({ caps: { cloud_machine: false } }), true)
  assert.equal(asksWhereLdsRuns({ caps: { cloud_machine: true } }), false)
  assert.equal(asksWhereLdsRuns({ answered: true }), false)
  assert.equal(asksWhereLdsRuns({ journey: { goal: 'dataset' } }), false)
})

test('the two places are this computer and the cloud, which opens LDS Cloud', () => {
  assert.deepEqual(RUN_PLACES.map(place => place.id), ['here', 'cloud'])
  assert.equal(CLOUD_PATH, '/lds-cloud')
})
