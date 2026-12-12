import { test } from 'node:test'
import assert from 'node:assert/strict'
import { localLlmRefusal, refusalFromResponse } from './localLlmRefusal.js'

test('the Dataset 409 and the Bank snapshot give the same note and link', () => {
  const body = { ok: false, error: 'Ollama is not installed.', code: 'local_llm_unavailable', cause: 'missing' }
  const fromDataset = localLlmRefusal(refusalFromResponse(body))
  const fromBank = localLlmRefusal({ code: 'local_llm_unavailable', cause: 'missing', message: 'Ollama is not installed.' })
  assert.deepEqual(fromDataset, fromBank)
  assert.equal(fromDataset.href, '#/setup?step=ollama')
})

test('an engine that runs but failed points at the model choice, not at Setup', () => {
  for (const cause of ['failed', 'timeout']) {
    const note = localLlmRefusal({ code: 'local_llm_unavailable', cause, message: 'no answer' })
    assert.equal(note.href, '#/settings/local-tools')
  }
})

test('any other refusal shows nothing here', () => {
  assert.equal(refusalFromResponse({ ok: false, error: 'GPU busy' }), null)
  assert.equal(localLlmRefusal({ code: 'ollama_fence_blocked', message: 'x' }), null)
  assert.equal(localLlmRefusal({ code: 'local_llm_unavailable', cause: 'missing', message: '' }), null)
  assert.equal(localLlmRefusal(null), null)
})
