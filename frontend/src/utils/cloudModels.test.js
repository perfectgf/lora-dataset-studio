import test from 'node:test'
import assert from 'node:assert/strict'
import { isActive, jobLine, jobTitle, looksLikeCivitaiLink } from './cloudModels.js'

test('only Civitai model pages and download links are offered to the machine', () => {
  assert.equal(looksLikeCivitaiLink('https://civitai.com/models/264290/abstract?modelVersionId=1558543'), true)
  assert.equal(looksLikeCivitaiLink('civitai.red/models/1'), true)
  assert.equal(looksLikeCivitaiLink(' https://civitai.com/api/download/models/1558543?type=Model '), true)
  assert.equal(looksLikeCivitaiLink('https://civitai.com/images/1'), false)
  assert.equal(looksLikeCivitaiLink('https://huggingface.co/models/1'), false)
})

test('each download says where it stands', () => {
  assert.equal(jobLine({ state: 'waiting', message: 'Waiting for LDS on your computer: …' }), 'Waiting for LDS on your computer: …')
  assert.equal(jobLine({ state: 'downloading', progress: { done: 25, total: 100_000_000 } }), 'Downloading 0% of 100 MB')
  assert.equal(jobLine({ state: 'downloading', progress: { done: 50_000_000, total: 100_000_000 } }), 'Downloading 50% of 100 MB')
  assert.equal(jobLine({ state: 'downloading', progress: null }), 'Downloading…')
  assert.equal(jobLine({ state: 'done', dest: 'loras/sdxl/style.safetensors' }), 'Added to ComfyUI: loras/sdxl/style.safetensors')
  assert.equal(jobLine({ state: 'failed', message: 'Retry it.' }), 'Retry it.')
  assert.equal(jobTitle({ name: 'Style', version: 'v1', link: 'l' }), 'Style · v1')
  assert.equal(jobTitle({ name: '', link: 'https://civitai.com/models/1' }), 'https://civitai.com/models/1')
  assert.equal(isActive({ state: 'checking' }) && !isActive({ state: 'done' }), true)
})
