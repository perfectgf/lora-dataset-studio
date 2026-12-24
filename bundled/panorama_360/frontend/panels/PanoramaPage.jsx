import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { progressLabel } from '@lds/plugin-sdk/ui'
import { cancelPanorama, createPanorama, fileUrl, gifUrl, isRunning, makeGif, readPanorama, readPanoramas, readStatus,
  removePanorama, thumbUrl, viewUrl } from '../lib/api.js'
import { photoFile } from '../lib/gallery.js'
import Composer, { MAX_PHOTOS } from './Composer.jsx'
import Viewer from './Viewer.jsx'

const POLL = 1500
const PER_PAGE = 24
const nameOf = panorama => panorama.prompt || (panorama.photos > 1 ? `${panorama.photos} photos` : 'one photo')
// ComfyUI hands the card its first steps all at once: a rate under a second is not one yet.
const stepsOf = progress => progressLabel(progress?.seconds_per_step < 1 ? { value: progress.value, total: progress.total } : progress)
const save = url => {
  const link = document.createElement('a')
  link.href = url
  link.download = ''
  link.click()
}
const stateOf = panorama => panorama.status === 'queued' ? 'Waiting for the GPU…'
  : panorama.status === 'running' ? `Generating… ${stepsOf(panorama.progress) || ''}`
    : panorama.status === 'cancelled' ? 'Cancelled' : 'Failed'

export default function PanoramaPage() {
  const [status, setStatus] = useState(null)
  const [panoramas, setPanoramas] = useState([])
  const [selected, setSelected] = useState(null)
  const [photos, setPhotos] = useState([])
  const [page, setPage] = useState(0)
  const [busy, setBusy] = useState(false)
  const [stopping, setStopping] = useState('')
  const [turning, setTurning] = useState('')
  const [error, setError] = useState('')
  const sent = useLocation().state?.photo   // the Gallery picture its button was pressed on
  const current = panoramas.find(item => item.id === selected) || null
  const pages = Math.max(1, Math.ceil(panoramas.length / PER_PAGE))
  const active = panoramas.filter(isRunning).map(item => item.id).join(',')

  const refresh = useCallback(() => readStatus().then(setStatus)
    .catch(problem => setError(problem.message || 'The models could not be checked.')), [])
  const replace = useCallback(next => setPanoramas(list => list.map(item => item.id === next.id ? next : item)), [])
  useEffect(() => {
    let alive = true
    refresh()
    readPanoramas().then(list => { if (alive) { setPanoramas(list); setSelected(list[0]?.id || null) } })
      .catch(problem => { if (alive) setError(problem.message || 'Your panoramas could not be loaded.') })
    return () => { alive = false }
  }, [refresh])
  useEffect(() => {
    if (!sent) return undefined
    let alive = true
    photoFile(sent).then(file => { if (alive) setPhotos([file]) })
      .catch(() => { if (alive) setError('This Gallery picture could not be opened.') })
    return () => { alive = false }
  }, [sent])
  useEffect(() => { if (page > pages - 1) setPage(pages - 1) }, [page, pages])
  useEffect(() => {
    if (!active) return undefined
    let alive = true
    let timer = 0
    const look = async () => {
      for (const id of active.split(',')) {
        try {
          const next = await readPanorama({ id }, { background: true })
          if (alive) replace(next)
        } catch { /* LDS did not answer: the next look asks again */ }
      }
      if (alive) timer = setTimeout(look, POLL)
    }
    timer = setTimeout(look, POLL)
    return () => { alive = false; clearTimeout(timer) }
  }, [active, replace])

  const add = files => {
    const pictures = files.filter(file => file.type.startsWith('image/'))
    if (!pictures.length) return
    setError(photos.length + pictures.length > MAX_PHOTOS ? `Up to ${MAX_PHOTOS} photos: the first ones were kept.` : '')
    setPhotos([...photos, ...pictures].slice(0, MAX_PHOTOS))
  }
  const generate = async request => {
    setError('')
    setBusy(true)
    try {
      const next = await createPanorama({ ...request, photos })
      setPanoramas(list => [next, ...list])
      setSelected(next.id)
      setPage(0)
    } catch (problem) {
      setError(problem.message || 'The panorama could not be started.')
      refresh()
    } finally { setBusy(false) }
  }
  const attempt = (work, fallback) => work.catch(problem => setError(problem.message || fallback))
  const cancel = item => {
    setStopping(item.id)   // the card ends the step it is on first: a few seconds
    attempt(cancelPanorama(item).then(replace), 'This panorama could not be cancelled.').finally(() => setStopping(''))
  }
  const saveGif = item => {
    setTurning(item.id)
    attempt(makeGif(item).then(() => save(gifUrl(item))), 'The GIF could not be made.').finally(() => setTurning(''))
  }
  const remove = item => attempt(removePanorama(item).then(() => {
    const left = panoramas.filter(other => other.id !== item.id)
    setPanoramas(left)
    if (selected === item.id) setSelected(left[0]?.id || null)
  }), 'This panorama could not be removed.')

  return <div className="mx-auto w-full max-w-7xl space-y-4 sm:p-4" onDragOver={event => event.preventDefault()}
    onDrop={event => { event.preventDefault(); add([...event.dataTransfer.files]) }}>
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="m-0 text-xl font-semibold text-content">360° Panorama</h1>
        <p className="mt-1 text-sm text-content-muted">Describe a place, add photos of it, or both, then look around in it. Everything runs on your own computer.</p>
      </div>
      <Link to="/plugins/panorama_360/settings" className="inline-flex min-h-10 items-center rounded-lg border border-border px-3 py-2 text-sm text-content hover:border-border-strong">Models</Link>
    </header>
    <Composer status={status} photos={photos} onPhotos={setPhotos} onAdd={add} onGenerate={generate} onRefresh={refresh}
      busy={busy ? 'Sending…' : stopping ? 'Cancelling…' : ''} error={error} />
    {current && <section aria-label="Panorama" className="space-y-2">
      <div className="aspect-video overflow-hidden rounded-xl border border-border bg-black/30">
        {current.status === 'done' ? <Viewer src={viewUrl(current)} label={nameOf(current)} />
          : <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center text-sm text-content-muted">
            <p role="status" className="m-0 text-base font-semibold text-content">{stopping === current.id ? 'Cancelling…' : stateOf(current)}</p>
            {current.error && <p className="m-0 max-w-prose break-words">{current.error}</p>}
            {isRunning(current) && stopping !== current.id && <button type="button" onClick={() => cancel(current)}
              className="min-h-10 rounded-lg border border-border px-4 text-content hover:border-border-strong">Cancel</button>}
          </div>}
      </div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="m-0 min-w-0 flex-1 basis-64 break-words text-sm text-content-muted">
          {current.prompt && <span className="line-clamp-3" title={current.prompt}>{current.prompt}</span>}
          <span className="text-xs text-content-subtle">Seed {current.seed}{current.photos > 0 && ` · ${current.photos} photo${current.photos > 1 ? 's' : ''}`}</span>
        </p>
        {current.status === 'done' && <div className="flex flex-wrap gap-2">
          <button type="button" disabled={!!turning} onClick={() => saveGif(current)} title="One full turn, in a loop"
            className="min-h-10 rounded-lg border border-border px-4 py-2 text-sm text-content hover:border-border-strong disabled:opacity-50">
            {turning === current.id ? 'Making the GIF…' : 'Download GIF'}</button>
          <a href={fileUrl(current)} download
            className="inline-flex min-h-10 items-center rounded-lg border border-border px-4 py-2 text-sm text-content no-underline hover:border-border-strong">Download</a>
        </div>}
      </div>
    </section>}
    {panoramas.length > 0 && <section aria-label="Your panoramas" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="m-0 text-sm font-semibold text-content">Your panoramas ({panoramas.length})</h2>
        {pages > 1 && <nav aria-label="Pages of panoramas" className="flex items-center gap-2 text-sm text-content-muted">
          <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)} className="min-h-10 rounded-lg border border-border px-3 disabled:opacity-40">Previous</button>
          <span>Page {page + 1} of {pages}</span>
          <button type="button" disabled={page >= pages - 1} onClick={() => setPage(page + 1)} className="min-h-10 rounded-lg border border-border px-3 disabled:opacity-40">Next</button>
        </nav>}
      </div>
      <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-2 p-0">
        {panoramas.slice(page * PER_PAGE, (page + 1) * PER_PAGE).map(item => <li key={item.id} className="relative">
          <button type="button" onClick={() => setSelected(item.id)} aria-pressed={selected === item.id} title={nameOf(item)}
            className={`block w-full overflow-hidden rounded-lg border-2 ${selected === item.id ? 'border-primary' : 'border-transparent hover:border-border-strong'}`}>
            {item.status === 'done' ? <img src={thumbUrl(item)} alt={nameOf(item)} loading="lazy" className="block aspect-[2/1] w-full bg-black/30 object-cover" />
              : <span className="flex aspect-[2/1] w-full items-center justify-center bg-black/30 p-2 text-xs text-content-muted">{stateOf(item)}</span>}
          </button>
          {!isRunning(item) && <button type="button" onClick={() => remove(item)} aria-label={`Remove ${nameOf(item)}`} title="Remove from this page. It goes to the LDS trash."
            className="absolute right-1 top-1 size-8 rounded-full bg-black/70 text-white hover:bg-red-600">×</button>}
        </li>)}
      </ul>
    </section>}
  </div>
}
