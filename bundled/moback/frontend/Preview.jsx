import { useEffect, useRef } from 'react'
import { CARD, FIELD, GHOST, Icon, LABEL, NOTE, SOFT } from './controls.jsx'
import { clipSize } from './model.js'

const seconds = (frames, fps) => (frames / fps).toFixed(2) + ' s'
const numeric = event => event.target.value === '' ? '' : Number(event.target.value)

export default function Preview({ url, clip, source, loading, edit, limit, current, onFrame, select, set, disabled }) {
  const input = useRef(null)
  const video = useRef(null)
  const { start, count } = edit
  const stop = start + count
  const maximum = source && Number.isInteger(start) && start >= 0 ? Math.max(0, Math.min(limit, source.frames - start)) : 0
  useEffect(() => { onFrame(0) }, [url, onFrame])

  const seek = frame => {
    if (!video.current || !source || !Number.isInteger(frame) || frame < 0 || frame >= source.frames) return
    video.current.pause()
    video.current.currentTime = (frame + 0.1) / source.fps
    onFrame(frame)
  }
  const first = value => {
    set({ start: value, count: value === '' || value >= source.frames ? count : Math.min(count, source.frames - value) })
    seek(value)
  }
  const time = () => {
    if (!source || !video.current) return
    const frame = Math.min(source.frames - 1, Math.floor(video.current.currentTime * source.fps + 0.001))
    onFrame(frame)
  }

  return <section className={CARD + ' overflow-hidden'}>
    <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
      <div className="flex items-center gap-2 text-sm font-semibold"><Icon name="film" />{clip ? `Clip #${clip.id}` : 'Source video'}</div>
      {source && <span className="font-mono text-xs text-content-muted">{source.width} × {source.height} · {+source.fps.toFixed(2)} fps · {source.frames} frames</span>}
      {!clip && url && <button type="button" className={GHOST} disabled={disabled} onClick={() => input.current?.click()}>Change MP4</button>}
    </header>
    {!clip && <input ref={input} type="file" accept="video/mp4,.mp4" disabled={disabled} aria-label="Source MP4" className="hidden"
      onChange={event => { if (event.target.files[0]) select(event.target.files[0]); event.target.value = '' }} />}
    {url ? <div className="flex min-h-44 items-center justify-center bg-black">
      <video ref={video} key={url} src={url} controls playsInline preload="metadata" onTimeUpdate={time} onSeeked={time}
        className="max-h-[48vh] min-h-44 w-full object-contain" aria-label="Source video preview" />
    </div> : <div className="px-3 pb-3">
      <button type="button" className="flex min-h-56 w-full flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border-strong bg-app/60 px-4 py-10 text-center transition-colors hover:border-primary hover:bg-primary/5 sm:min-h-72"
        disabled={disabled} onClick={() => input.current?.click()} onDragOver={event => event.preventDefault()}
        onDrop={event => { event.preventDefault(); if (!disabled && event.dataTransfer.files[0]) select(event.dataTransfer.files[0]) }}>
        <span className="mb-1 rounded-xl border border-primary/30 bg-primary/10 p-3 text-primary"><Icon name="upload" size={26} /></span>
        <span className="text-sm font-semibold">Choose an MP4 or drop it here</span>
        <span className={NOTE}>One continuous shot works best · up to 1 GiB</span>
      </button>
    </div>}
    {loading && <p role="status" className={NOTE + ' p-4'}>Reading the source video…</p>}
    {source && <fieldset className="min-w-0 space-y-3 p-4" disabled={disabled}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={LABEL}>Selected section</span>
        <button type="button" disabled={disabled} className={GHOST} onClick={() => first(current)}>Start at frame {current}</button>
      </div>
      <div className="space-y-1">
        <div className="relative h-2 overflow-hidden rounded-full bg-surface-raised ring-1 ring-border">
          <div className="absolute inset-y-0 bg-primary/70" style={{ left: `${start / source.frames * 100}%`, width: `${count / source.frames * 100}%` }} />
          <div className="absolute inset-y-0 w-0.5 bg-white" style={{ left: `${current / source.frames * 100}%` }} />
        </div>
        <input aria-label="Scrub source frames" type="range" min="0" max={source.frames - 1} step="1" value={current}
          className="h-6 w-full cursor-pointer accent-primary" onChange={event => seek(Number(event.target.value))} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className={LABEL}>First frame
          <input type="number" min="0" max={source.frames - 1} value={start}
            onChange={event => first(numeric(event))} className={FIELD + ' mt-1'} />
        </label>
        <label className={LABEL}>Length in frames
          <input type="number" min="1" max={maximum} value={count} className={FIELD + ' mt-1'}
            onChange={event => set({ count: numeric(event) })} />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {[25, 49, 81].filter(n => n < maximum).map(n =>
          <button type="button" key={n} className={count === n ? SOFT : GHOST} onClick={() => set({ count: n })}>{n}</button>)}
        <button type="button" disabled={maximum < 1} className={count === maximum ? SOFT : GHOST}
          onClick={() => set({ count: maximum })}>{maximum === source.frames ? 'Whole clip' : 'Max'} · {maximum}</button>
        {source.audio && <label className="ml-auto flex min-h-10 items-center gap-2 text-xs">
          <input type="checkbox" className="h-4 w-4 accent-primary" checked={edit.audio} onChange={event => set({ audio: event.target.checked })} />
          Keep sound
        </label>}
      </div>
      {Number.isInteger(count) && count > 0 && count <= maximum && <p className={NOTE}>
        Output · {clipSize(source, edit.side).join(' × ')} · {seconds(count, source.fps)} · frames {start}–{stop - 1}
        {count < source.frames && ' only'}
      </p>}
    </fieldset>}
  </section>
}
