import assert from 'node:assert/strict'
import test from 'node:test'
import { downloadsQuestion, downloadsResult } from './pluginDownloads.js'

test('a removal offers only the files no one else uses, and names what it keeps', () => {
  assert.equal(downloadsQuestion('Remove background', { files: [], kept: [] }), null)
  const question = downloadsQuestion('Remove background', {
    files: [{ path: 'models/background_removal/birefnet.safetensors', bytes: 444_000_000 }],
    bytes: 444_000_000,
    kept: [{ path: 'models/sams/sam3.safetensors', used_by: ['Camera angles'] }],
    unchecked: ['Video lane'],
  })
  assert.match(question, /^Also delete the 1 model file \(444 MB\) that preparing Remove background downloaded\?/)
  assert.match(question, /• models\/background_removal\/birefnet\.safetensors \(444 MB\)/)
  assert.match(question, /Kept, because something else uses them:\n• models\/sams\/sam3\.safetensors \(Camera angles\)/)
  assert.match(question, /Not checked, because it is not running: Video lane\./)
})

test('the result toast reports deleted bytes and files it could not delete', () => {
  assert.equal(downloadsResult(null), null)
  assert.deepEqual(downloadsResult({ deleted: ['models/a.safetensors', 'models/b.safetensors'], failed: [], bytes: 3_070_000_000 }),
    { text: 'Deleted 2 model files (3.07 GB).', failed: false })
  assert.equal(downloadsResult({ deleted: [], failed: [{ path: 'models/a.safetensors' }], bytes: 0 }).failed, true)
})
