// On a machine LDS Cloud rented, while the person's saved work still comes from their computer. Nothing anywhere else.
import { useEffect, useState } from 'react'
import { apiFetch } from '../../api/fetchClient'
import { useCapabilities } from '../../context/CapabilitiesContext'
import { formatBytes } from '../../utils/ldsCloud'

const POLL_MS = 10_000

// Exported for tests/lds-cloud-machine-render.test.mjs.
export function ArrivingNotice({ state, bytes }) {
  if (state !== 'coming' && !bytes) return null
  return <div className="mx-auto max-w-5xl px-4 pt-3">
    <p role="status" className="rounded-lg border border-border bg-surface px-3 py-2 text-sm text-content-muted">
      {state === 'coming'
        ? <><strong className="text-content">Your saved work is on its way from your computer.</strong> This page opens it by itself.
          Wait before you change anything here.</>
        : <><strong className="text-content">{formatBytes(bytes)} of your saved files are still coming from your computer.</strong> The
          images, videos and training saves that are missing here appear once they arrive. You can already work.</>}
    </p>
  </div>
}

export default function Arriving() {
  const { caps } = useCapabilities()
  const [work, setWork] = useState({ state: '', bytes: 0 })
  const here = Boolean(caps?.cloud_machine)
  useEffect(() => {
    if (!here) return undefined
    let timer = null, over = false, coming = false
    const look = async () => {
      let found = null
      try { found = await apiFetch('/api/cloud-machine/work/arriving', { background: true }) } catch { /* LDS restarts: look again */ }
      if (over) return
      if (found) {
        if (coming && found.state === 'placed') return window.location.reload()    // their own datasets are here now
        coming = found.state === 'coming'
        setWork(found)
      }
      if (!found || found.state === 'coming' || found.bytes) timer = setTimeout(look, POLL_MS)
    }
    look()
    return () => { over = true; clearTimeout(timer) }
  }, [here])
  return here ? <ArrivingNotice {...work} /> : null
}
