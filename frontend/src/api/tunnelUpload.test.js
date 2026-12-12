import test from 'node:test'
import assert from 'node:assert/strict'
import { onTunnel, tunnelUploadRefusal, TUNNEL_MAX_UPLOAD_BYTES, TUNNEL_UPLOAD_MESSAGE } from './fetchClient.js'

const TUNNEL = 'lds-abc.trycloudflare.com'

function form(bytes) {
  const fd = new FormData()
  fd.append('file', new Blob([new Uint8Array(bytes)]), 'backup.zip')
  return fd
}

test('an upload too big for the secure link is stopped before it is sent, with the way out', () => {
  assert.equal(onTunnel(TUNNEL), true)
  assert.equal(onTunnel('203.0.113.7'), false)
  assert.equal(tunnelUploadRefusal(form(TUNNEL_MAX_UPLOAD_BYTES + 1), TUNNEL), TUNNEL_UPLOAD_MESSAGE)
  assert.equal(tunnelUploadRefusal(form(1024), TUNNEL), '')
  assert.equal(tunnelUploadRefusal(form(TUNNEL_MAX_UPLOAD_BYTES + 1), '203.0.113.7'), '')   // the direct address
  assert.equal(tunnelUploadRefusal(JSON.stringify({ a: 1 }), TUNNEL), '')
  assert.match(TUNNEL_UPLOAD_MESSAGE, /Direct address/)
})
