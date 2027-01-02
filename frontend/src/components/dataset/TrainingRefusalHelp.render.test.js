import assert from 'node:assert/strict'
import test from 'node:test'
import { MemoryRouter } from 'react-router'
import { createElement, render } from '../../../tests/support/mountJsx.mjs'

const { default: TrainingRefusalHelp } = await import('./TrainingRefusalHelp.jsx')
const help = (message) => render(() => createElement(MemoryRouter, null,
  createElement(TrainingRefusalHelp, { message })))

test('a refused Krea launch links to the selected base and local login only', () => {
  for (const [variant, code] of [['Raw', 401], ['Turbo', 403]]) {
    const repo = 'krea/Krea-2-' + variant
    const html = help(`Hugging Face refused ${repo} (HTTP ${code}). Open https://invalid.example`)
    assert.ok(html.includes('href="https://huggingface.co/' + repo + '"'))
    assert.match(html, /focus=HF_TOKEN/)
    assert.doesNotMatch(html, /invalid\.example/)
  }
  assert.equal(help('A different error'), '')
  assert.match(help('Anima requires a compatible Diffusers installation.'), /focus=aitoolkit-python/)
})
