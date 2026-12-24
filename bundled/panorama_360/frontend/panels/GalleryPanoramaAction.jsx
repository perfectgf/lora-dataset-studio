import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router'
import { useFocusTrap } from '@lds/plugin-sdk/ui'
import { isPanorama, photoOf } from '../lib/gallery.js'
import Viewer from './Viewer.jsx'

const BUTTON = 'min-h-10 lg:min-h-0 inline-flex items-center gap-2 rounded-lg border border-indigo-400/50 bg-indigo-500/20 px-3 py-1.5 '
  + 'text-[0.75rem] font-semibold text-indigo-100 hover:bg-indigo-500/30 disabled:cursor-not-allowed disabled:opacity-45'

/**
 * The verb under a Gallery picture. A picture becomes the first photo of a new panorama, on the
 * plugin's page; a panorama opens here, over the Gallery, to look around in.
 */
export default function GalleryPanoramaAction({ img, hasRow = false, disabled = false, onLayer }) {
  const [open, setOpen] = useState(false)
  const dialog = useRef(null)
  const navigate = useNavigate()
  useFocusTrap(dialog, open)
  useEffect(() => { setOpen(false) }, [img?.id])
  useEffect(() => {
    onLayer?.(open)
    return () => onLayer?.(false)
  }, [open, onLayer])
  useEffect(() => {
    if (!open) return undefined
    const onKey = event => { if (event.key === 'Escape') { event.stopPropagation(); setOpen(false) } }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open])
  if (!hasRow || !img?.url) return null
  const made = isPanorama(img)
  const press = event => {
    event.stopPropagation()
    if (made) setOpen(true)
    else navigate('/panorama-360', { state: { photo: photoOf(img) } })
  }
  return <>
    <button type="button" data-testid="lightbox-panorama-360" disabled={disabled} onClick={press} className={BUTTON}
      title={made ? 'Look around in this panorama' : 'Make a 360° panorama around this picture'}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="size-3.5 shrink-0" aria-hidden>
        <circle cx="12" cy="12" r="10" /><ellipse cx="12" cy="12" rx="4" ry="10" /><path d="M2 12h20" /></svg>
      {made ? 'Look around' : '360° Panorama'}
    </button>
    {open && createPortal(<div ref={dialog} role="dialog" aria-modal="true" aria-label="360° Panorama"
      onClick={event => event.stopPropagation()} onKeyDown={event => { if (event.key !== 'Tab') event.stopPropagation() }}
      className="fixed inset-0 z-[9998] flex flex-col bg-app">
      <div className="flex items-center gap-3 p-2">
        <h1 className="m-0 min-w-0 truncate pl-2 text-base font-semibold text-content">360° Panorama</h1>
        <button type="button" onClick={() => setOpen(false)} aria-label="Close"
          className="ml-auto size-10 shrink-0 rounded-full bg-white/10 text-lg text-white hover:bg-white/20">×</button>
      </div>
      <div className="min-h-0 flex-1"><Viewer src={img.url} label={img.prompt || 'this panorama'} /></div>
    </div>, document.body)}
  </>
}
