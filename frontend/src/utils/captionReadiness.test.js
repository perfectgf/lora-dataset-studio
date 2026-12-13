import { test } from 'node:test'
import assert from 'node:assert/strict'
import { captionEngineReadiness } from './captionReadiness.js'

const ollama = (o, extra = {}) => ({
  local_llm: { provider: 'ollama' }, captioners: { backend: 'auto', joycaption: false },
  ollama: { url: 'http://127.0.0.1:11434', vision_model: 'vendor/vision:8b', ...o }, ...extra })

test('each state the Caption click can meet is said before the click', () => {
  assert.equal(captionEngineReadiness(ollama({ reachable: true, vision_model_ready: true })).state, 'ready')
  assert.equal(captionEngineReadiness(ollama({ installed: true })).state, 'start')
  const download = captionEngineReadiness(ollama({ reachable: true, vision_model_bytes: 6_140_410_718 }))
  assert.equal(download.state, 'download')
  assert.match(download.text, /vendor\/vision:8b \(6\.14 GB\)/)
  assert.equal(captionEngineReadiness(ollama({ runtime_installable: true })).state, 'install')
  const uncovered = captionEngineReadiness(ollama({ runtime_installable: false }))
  assert.equal(uncovered.state, 'missing')
  assert.equal(uncovered.href, 'https://ollama.com/download')
})

test('a remote Ollama is never offered an install, and JoyCaption or LM Studio answer for themselves', () => {
  const remote = captionEngineReadiness(ollama({ url: 'http://ollama:11434', runtime_installable: false }))
  assert.equal(remote.href, '#/setup?step=ollama')
  const joy = ollama({}, { captioners: { backend: 'auto', joycaption: true } })
  assert.equal(captionEngineReadiness(joy).text, 'JoyCaption is ready')
  // A pass forced on Ollama does not lean on JoyCaption.
  assert.equal(captionEngineReadiness(joy, { backend: 'ollama' }).state, 'missing')
  const lms = { local_llm: { provider: 'lmstudio' }, captioners: { backend: 'auto' },
    lmstudio: { installed: true, reachable: false } }
  assert.equal(captionEngineReadiness(lms).state, 'start')
  assert.equal(captionEngineReadiness(null), null)
  assert.equal(captionEngineReadiness(ollama({}), { backend: 'none' }), null)
})
