import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useFocusTrap } from '@lds/plugin-sdk/ui'
import { Icon } from './controls.jsx'
import Studio from './Studio.jsx'

function Dialog({ clip, videoUrl, onChanged, onClose }) {
  const root = useRef(null)
  useFocusTrap(root, true)
  useEffect(() => {
    const escape = event => {
      if (event.key !== 'Escape') return
      event.stopPropagation()
      root.current?.querySelector('[data-moback-close]')?.click()
    }
    window.addEventListener('keydown', escape, true)
    return () => window.removeEventListener('keydown', escape, true)
  }, [])
  return createPortal(<div role="dialog" ref={root} aria-modal="true" aria-label={`MoBack clip #${clip.id}`}
    className="fixed inset-0 z-[9990] overflow-y-auto overscroll-contain bg-black/80 p-2 sm:p-5" data-probe-layer>
    <div className="mx-auto max-w-6xl rounded-2xl border border-border bg-app p-3 shadow-2xl sm:p-5">
      <Studio clip={clip} videoUrl={videoUrl} onChanged={onChanged} onClose={onClose} />
    </div>
  </div>, document.body)
}

export default function ClipAction({ clip, videoUrl, onChanged }) {
  const [open, setOpen] = useState(false)
  if (clip?.status !== 'done' || !videoUrl) return null
  return <>
    <button type="button" data-testid="clip-moback" title="MoBack · Replace the background and relight the subject"
      className="flex min-h-10 items-center justify-center gap-1 rounded-lg border border-border px-2 py-1 text-[0.6875rem] text-content-muted hover:text-content lg:min-h-0"
      onClick={() => setOpen(true)}><Icon name="scene" size={14} />MoBack</button>
    {open && <Dialog key={clip.id} clip={clip} videoUrl={videoUrl} onChanged={onChanged} onClose={() => setOpen(false)} />}
  </>
}
