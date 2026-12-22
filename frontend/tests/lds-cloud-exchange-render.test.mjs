/** LDS Cloud's "Your datasets and LoRAs": what goes to the machine, and what a save gives back to this LDS. */
import assert from 'node:assert/strict'
import test from 'node:test'
import { createElement } from 'react'

import { render } from './support/mountJsx.mjs'

const { default: Exchange, Added, SavedList, WaitingList } = await import('../src/components/ldsCloud/Exchange.jsx')
const { MemoryRouter } = await import('react-router')

const buttons = (html) => [...html.matchAll(/<button[^>]*>([^<]*)<\/button>/g)].map((m) => m[1])
const routed = (Component) => (props) => createElement(MemoryRouter, null, createElement(Component, props))

test('a dataset can wait for a machine, and one that is refused is sent again or removed', () => {
  const sync = { waiting: [{ id: 1, name: 'Alice', error: '' }, { id: 2, name: 'Bob', error: 'The disk is full.' }],
    datasets: { state: 'running', id: 1, done: 1, total: 2 } }
  const html = render(WaitingList, { sync, ready: true })
  assert.match(html, /Alice.*sending to the machine \(50%\).*Bob.*The disk is full\./)
  assert.deepEqual(buttons(html), ['Try again', 'Remove'])                 // the one that goes now cannot be taken back
  assert.equal(render(WaitingList, { sync: { waiting: [] } }), '')
})

test('a saved dataset is added once, then only as a copy, and a LoRA goes to ComfyUI when LDS knows its folder', () => {
  const lora = { root: 'loras', path: 'krea/a b.safetensors', name: 'a b.safetensors', bytes: 5e7 }
  const work = { id: '2026-1', datasets: [{ id: 1, name: 'Alice', images: 2, here: null }, { id: 2, name: 'Bob', images: 1, here: 'Bob' }],
    loras: [{ ...lora, can_add: true }, { ...lora, path: 'c', can_add: true, here: true }, { ...lora, path: 'd', can_add: false }] }
  const html = render(SavedList, { work })
  assert.deepEqual(buttons(html), ['Add to this LDS', 'Add a copy', 'Add to ComfyUI'])
  assert.match(html, /href="\/api\/lds-cloud\/work\/lora\?save=2026-1&amp;root=loras&amp;path=krea%2Fa\+b\.safetensors"/)
  assert.match(render(SavedList, { work, bring: { state: 'running', id: 1 } }), /Adding…/)
  assert.match(render(SavedList, { work: { id: 'x', datasets: [], loras: [], problem: 'LDS could not read this save.' } }), /could not read/)
})

test('an added dataset says its name here, and what did not come with it', () => {
  const html = render(routed(Added), { bring: { state: 'done', added: 'Alice (restored)', loras: 2, skipped: ['b.safetensors: too large'] } })
  assert.match(html, /as &quot;Alice \(restored\)&quot;, with 2 LoRAs in your ComfyUI.*href="\/datasets".*too large/)
  assert.match(render(routed(Added), { bring: { state: 'failed', message: 'No space.' } }), /No space\./)
})

test('the section is there before any machine, and lists a save without one', () => {
  assert.deepEqual(buttons(render(routed(Exchange), { sync: {}, saved: null, ready: false })), ['Choose datasets'])
  assert.deepEqual(buttons(render(routed(Exchange), { sync: {}, saved: { key: 'x', at: 1 }, ready: false })),
    ['Choose datasets', 'Show datasets and LoRAs'])
})
