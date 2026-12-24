// The page's pure parts: where the eye points, what still has to be installed, and the descriptor's contract.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { START, aim, drag, press, zoom } from '../frontend/lib/sphere.js'
import { isPanorama, photoOf } from '../frontend/lib/gallery.js'
import { comfyTrouble, missingSlots, modelRows, setupRows } from '../frontend/lib/readiness.js'
import descriptor from '../frontend/index.js'

const manifest = JSON.parse(readFileSync(new URL('../plugin.json', import.meta.url), 'utf8'))

test('the place follows the hand, all the way around but never over the top', () => {
  assert.ok(drag(START, -100, 0, 500).yaw > 0, 'a drag to the left shows what is on the right')
  assert.ok(drag(START, 0, 100, 500).pitch > 0, 'a drag down shows what is above')
  assert.equal(drag(START, 0, 500, 500).pitch, START.fov)
  assert.equal(aim(START, 190, 0).yaw, -170)
  assert.equal(aim(START, -540, 0).yaw, -180)
  assert.equal(aim(START, 0, 120).pitch, 90)
})

test('the view zooms within limits and every key leads somewhere', () => {
  assert.equal(zoom(START, 100).fov, 100)
  assert.equal(zoom(START, 0.001).fov, 25)
  assert.ok(press(START, 'ArrowRight').yaw > 0 && press(START, 'ArrowUp').pitch > 0 && press(START, '+').fov < START.fov)
  assert.equal(press(START, 'a'), null)
})

test('only what is missing is asked for', () => {
  const models = { model: { state: 'missing' }, text_encoder: { state: 'ready' }, vae: { state: 'damaged' } }
  assert.deepEqual(missingSlots({ models }), ['model', 'vae'])
  assert.deepEqual(missingSlots(null), [])
  assert.match(comfyTrouble({ reachable: true, missing_nodes: ['ManualSigmas'] }), /ManualSigmas/)
  assert.match(comfyTrouble({ reachable: true, missing_nodes: [], old_comfyui: '0.26.2' }), /0\.26\.2.*0\.27/)
  assert.equal(comfyTrouble({ reachable: true, missing_nodes: [] }), '')
  const rows = modelRows({ comfyui: { dir_valid: true }, panorama_360: { models: { vae: true } } })
  assert.deepEqual(rows.map(row => row.present), [false, false, true])
  assert.equal(setupRows({ panorama_360: { ok: true } })[0].ok, true)
})

test('a Gallery picture starts a panorama, and one of our panoramas opens', () => {
  const made = { url: `/api/dataset/4/img/panorama_360_${'0a'.repeat(16)}.png` }
  assert.equal(isPanorama(made), true)
  for (const img of [null, {}, { url: '/api/dataset/4/img/lake.png' }, { url: '/api/dataset/4/img/panorama_360_lake.png' }]) {
    assert.equal(isPanorama(img), false)
  }
  assert.deepEqual(photoOf({ id: 9, url: '/api/dataset/4/img/lake.png' }), { url: '/api/dataset/4/img/lake.png', name: 'lake.png' })
})

test('the descriptor and the manifest name the same things', () => {
  assert.equal(descriptor.id, manifest.id)
  assert.deepEqual(descriptor.help.map(topic => topic.id).sort(), [...manifest.owns.help_topics].sort())
  assert.deepEqual((descriptor.whatsNew ?? []).map(entry => entry.id), manifest.owns.whats_new_ids)
  assert.deepEqual(modelRows({}).map(row => row.action).sort(), [...manifest.owns.install_actions].sort())
  assert.deepEqual(descriptor.guide.sections.map(section => `${section.chapter}#${section.anchor}`), manifest.guide_ownership.sections)
  assert.equal(manifest.experience.entrypoints[0].path, descriptor.routes[0].path)
})
