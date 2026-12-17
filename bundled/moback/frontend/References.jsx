import { useEffect, useRef, useState } from 'react'
import { apiFetch } from '@lds/plugin-sdk'
import { datasetThumbUrl } from '@lds/plugin-sdk/canvas'
import { API, suggestedFrame } from './model.js'
import { ErrorNote, FIELD, GHOST, Icon, LABEL, LINK, NOTE, readBlob, SOFT, useObjectUrl } from './controls.jsx'

function Gallery({ onChoose, close }) {
  const [images, setImages] = useState([])
  const [before, setBefore] = useState(null)
  const [more, setMore] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useRef(null)

  useEffect(() => {
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    const query = new URLSearchParams({ limit: 24 })
    if (before) query.set('before_id', before)
    apiFetch(`/api/gallery/images?${query}`, { signal: controller.signal, background: true }).then(page => {
      if (controller.signal.aborted) return
      const valid = (page.images || []).filter(item => item.url?.startsWith('/api/'))
      setImages(current => [...current, ...valid.filter(image => !current.some(row => row.id === image.id))])
      setMore(page.has_more && page.images.length ? page.next_before_id || page.images.at(-1).id : null)
      setBusy(false)
    }).catch(problem => {
      if (!controller.signal.aborted) { setError(problem.message); setBusy(false) }
    })
    return () => controller.abort()
  }, [before])

  const choose = async item => {
    const { signal } = active.current
    setBusy(true)
    try {
      const file = await readBlob(item.url, 'Could not load this picture.', signal)
      if (!signal.aborted) onChoose(file)
    } catch (problem) {
      if (!signal.aborted) { setError(problem.message); setBusy(false) }
    }
  }

  return <section aria-label="Gallery" className="space-y-2 rounded-lg border border-border p-2">
    <div className="flex items-center justify-between gap-2">
      <strong className="text-sm">Choose from Gallery</strong>
      <button type="button" className={GHOST} onClick={close}>Close</button>
    </div>
    <div className="grid max-h-60 grid-cols-4 gap-1 overflow-y-auto">
      {images.map(item => <button key={item.id} type="button" disabled={busy} onClick={() => choose(item)}
        className="aspect-square overflow-hidden rounded-md border border-border hover:border-primary" aria-label={`Choose picture ${item.id}`}>
        <img src={datasetThumbUrl(item.url, 256)} alt="" className="h-full w-full object-cover" loading="lazy" />
      </button>)}
    </div>
    {busy && <p className={NOTE}>Loading…</p>}
    {!images.length && !busy && !error && <p className={NOTE}>No gallery pictures yet.</p>}
    {more && <button type="button" className={GHOST} disabled={busy} onClick={() => setBefore(more)}>Load more</button>}
    <ErrorNote>{error}</ErrorNote>
  </section>
}

function Reference({ index, item, source, edit, currentFrame, change, drop }) {
  const url = useObjectUrl(item.file)
  const valid = Number.isInteger(item.frame) && item.frame >= 0 && item.frame < source.frames
  const picker = useRef(null)
  const [gallery, showGallery] = useState(false)
  const add = file => {
    if (file) change({ file })
    showGallery(false)
  }
  return <div className="space-y-2 rounded-lg border border-border bg-app/60 p-2">
    <div className="flex items-center gap-2">
      <button type="button" className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-md border border-dashed border-border-strong bg-surface-raised text-primary hover:border-primary"
        onClick={() => picker.current?.click()} aria-label={`Choose picture ${index + 1}`}>
        {url ? <img src={url} alt="" className="h-full w-full object-contain" /> : <Icon name="upload" size={20} />}
      </button>
      <input ref={picker} className="hidden" type="file" accept="image/png,image/jpeg,image/webp" aria-label={`Upload picture ${index + 1}`}
        onChange={event => { add(event.target.files[0]); event.target.value = '' }} />
      <div className="min-w-0 flex-1">
        <label className={LABEL}>Picture {index + 1} · frame
          <input type="number" value={item.frame} min={edit.start} max={edit.start + edit.count - 1} className={FIELD + ' mt-1'}
            onChange={event => change({ frame: event.target.value === '' ? '' : Number(event.target.value) })} />
        </label>
      </div>
      <button type="button" className={GHOST} onClick={drop} aria-label={`Remove picture ${index + 1}`}><Icon name="close" /></button>
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className={GHOST} onClick={() => picker.current?.click()}>{item.file ? 'Replace' : 'Upload'}</button>
      <button type="button" className={GHOST} onClick={() => showGallery(!gallery)}>Gallery</button>
      <button type="button" className={GHOST} disabled={currentFrame < edit.start || currentFrame >= edit.start + edit.count}
        title="Set the anchor to the current source frame" onClick={() => change({ frame: currentFrame })}>Use #{currentFrame}</button>
      {edit.mode === 'keyframe' && valid &&
        <a href={`${API}/sources/${source.token}/frame/${item.frame}`} download className={LINK + ' flex min-h-10 items-center'}>
          Download frame #{item.frame}
        </a>}
    </div>
    {gallery && <Gallery onChoose={add} close={() => showGallery(false)} />}
  </div>
}

export default function References({ source, edit, set, currentFrame }) {
  const { refs, start, count } = edit
  const next = suggestedFrame(start, count, refs.map(item => item.frame))
  const replace = (index, patch) => set({ refs: refs.map((item, i) => i === index ? { ...item, ...patch } : item) })
  return <div className="space-y-2">
    <p className={NOTE}>{edit.mode === 'background'
      ? 'Choose up to three backgrounds. Each is centre-cropped to fill the video frame.'
      : 'Download a frame, edit its background and load the full picture with the subject in place.'}</p>
    {!source ? <p className={NOTE}>Choose a video to set your reference frames.</p> : <>
      {refs.map((item, index) => <Reference key={item.id} index={index} item={item} source={source} edit={edit}
        currentFrame={currentFrame} change={patch => replace(index, patch)}
        drop={() => set({ refs: refs.filter((_, i) => i !== index) })} />)}
      {refs.length < 3 && next != null && <button type="button" className={SOFT}
        onClick={() => set({ refs: [...refs, { id: Date.now(), frame: next, file: null }] })}>
        + Add {edit.mode === 'keyframe' ? 'keyframe' : 'background'}
      </button>}
    </>}
  </div>
}
