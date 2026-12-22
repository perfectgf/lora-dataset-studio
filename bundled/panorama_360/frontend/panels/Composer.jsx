import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { HelpBadge } from '@lds/plugin-sdk'
import { INPUT_CLASS } from '@lds/plugin-sdk/ui'
import { comfyTrouble, missingSlots } from '../lib/readiness.js'
import ModelInstall from './ModelInstall.jsx'

export const MAX_PHOTOS = 4
const EXAMPLE = 'A quiet alpine lake at dawn. Ahead, a wooden pier over still water. To the right, a dark pine forest. '
  + 'Behind, a stone cabin with lit windows. To the left, snowy peaks. Overhead, a clear pink sky. Underfoot, smooth grey pebbles.'

/** What the panorama is made from. `photos` belongs to the page, so a photo can be dropped anywhere on it; `busy` says why to wait. */
export default function Composer({ status, photos, onPhotos, onAdd, onGenerate, onRefresh, busy, error }) {
  const [prompt, setPrompt] = useState('')
  const [empty, setEmpty] = useState(true)
  const [seed, setSeed] = useState('')
  const input = useRef(null)
  const previews = useMemo(() => photos.map(file => URL.createObjectURL(file)), [photos])
  useEffect(() => () => previews.forEach(url => URL.revokeObjectURL(url)), [previews])
  const slots = missingSlots(status)
  const trouble = status?.configured ? comfyTrouble(status) : ''
  const checking = !status && !error ? 'Checking ComfyUI…' : ''   // it answers late while it loads a model
  const ready = status?.configured && !trouble && !slots.length
  const nothing = !prompt.trim() && !photos.length
  const submit = event => {
    event.preventDefault()
    if (!busy && !nothing) onGenerate({ prompt, people: !empty, seed: seed.trim() })
  }

  return <form onSubmit={submit} className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
    <div className="flex flex-col">
      <div><label htmlFor="panorama-360-prompt" className="text-sm font-semibold text-content">Describe the place</label>
        <HelpBadge topic="panorama-360" className="ml-1" /></div>
      <textarea id="panorama-360-prompt" rows={6} maxLength={1600} value={prompt} placeholder={EXAMPLE}
        onChange={event => setPrompt(event.target.value)} className={`${INPUT_CLASS} flex-1`} />
      <p className="m-0 mt-1 text-xs text-content-subtle">{photos.length
        ? 'Say what the photos do not show, for example what is behind.'
        : 'Say what is ahead, to the right, behind, to the left, overhead and underfoot.'}</p>
    </div>
    <div className="space-y-4">
      <div className="space-y-2">
        <h2 className="m-0 text-sm font-semibold text-content">Photos of it <span className="font-normal text-content-subtle">(optional, up to {MAX_PHOTOS})</span></h2>
        <input ref={input} type="file" multiple accept="image/png,image/jpeg,image/webp,image/bmp,image/avif" className="sr-only" tabIndex={-1}
          aria-label="Add photos" onChange={event => { onAdd([...event.target.files]); event.target.value = '' }} />
        <ul className="m-0 grid list-none grid-cols-4 gap-2 p-0">
          {photos.map((file, index) => <li key={previews[index]} className="relative">
            <img src={previews[index]} alt={file.name} title={file.name} className="block aspect-square w-full rounded-lg bg-black/30 object-cover" />
            <button type="button" onClick={() => onPhotos(photos.filter(other => other !== file))} aria-label={`Remove ${file.name}`}
              className="absolute right-1 top-1 size-8 rounded-full bg-black/70 text-white hover:bg-red-600">×</button>
            {index === 0 ? <p className="m-0 mt-1 text-center text-xs text-content-muted">Ahead</p>
              : <button type="button" onClick={() => onPhotos([file, ...photos.filter(other => other !== file)])} title="Put this photo straight ahead"
                className="mt-1 w-full rounded border border-border px-1 text-xs text-content-muted hover:border-border-strong hover:text-content">Put ahead</button>}
          </li>)}
          {photos.length < MAX_PHOTOS && <li><button type="button" onClick={() => input.current?.click()}
            className="flex aspect-square w-full items-center justify-center rounded-lg border border-dashed border-border-strong text-sm text-content-muted hover:border-primary">Add</button></li>}
        </ul>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex min-h-10 items-center gap-2 text-sm text-content">
          <input type="checkbox" checked={empty} onChange={event => setEmpty(event.target.checked)} />No people</label>
        <label className="flex items-center gap-2 text-sm text-content">Seed
          <input type="text" inputMode="numeric" pattern="[0-9]*" value={seed} placeholder="Random" onChange={event => setSeed(event.target.value)}
            className={`${INPUT_CLASS} !mt-0 !w-32`} /></label>
      </div>
      {status && !status.configured && <p className="m-0 text-sm text-content-muted">
        <Link to="/setup?step=comfyui" className="text-amber-300 underline decoration-amber-300/50">Set up ComfyUI</Link> first: connect the one you have, or let LDS help you install it.</p>}
      {trouble && <div className="space-y-2 text-sm text-amber-200"><p className="m-0 break-words">{trouble}</p>
        <button type="button" onClick={onRefresh} className="min-h-10 rounded-lg border border-border px-3 text-content hover:border-border-strong">Check again</button></div>}
      {error && <p role="alert" className="m-0 break-words rounded-lg border border-red-400/30 bg-red-500/10 p-3 text-sm text-red-200">{error}</p>}
      {(ready || checking) && <button type="submit" disabled={!!checking || !!busy || nothing}
        className="min-h-11 w-full rounded-lg border border-primary/50 bg-primary/10 px-4 py-2 text-sm font-semibold text-primary hover:bg-primary/20 disabled:opacity-50">
        {checking || busy || 'Generate'}</button>}
    </div>
    {status?.configured && slots.length > 0 && <div className="lg:col-span-2">
      <ModelInstall models={status.models} slots={slots} onDone={onRefresh} /></div>}
  </form>
}
