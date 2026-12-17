import { useEffect, useRef, useState } from 'react'
import { GHOST, NOTE, SOFT } from './controls.jsx'

const VIDEO = 'block max-h-[50vh] min-h-44 w-full bg-black object-contain'

export default function Player({ job, url, original }) {
  const output = useRef(null)
  const before = useRef(null)
  const [compare, toggle] = useState(false)
  const [unavailable, setUnavailable] = useState(false)
  const enabled = !!original && compare && !unavailable

  useEffect(() => {
    if (!enabled) return
    const master = output.current
    const source = before.current
    const offset = job.start / job.fps
    let disposed = false
    const sync = () => {
      if (!source.readyState) return
      const time = offset + Math.min(master.currentTime, (job.count - 1) / job.fps)
      if (master.paused || master.seeking || Math.abs(source.currentTime - time) > 1.5 / job.fps) {
        source.currentTime = time
      }
      source.playbackRate = master.playbackRate
    }
    const pause = () => { source.pause(); sync() }
    const follow = () => {
      sync()
      if (master.paused || master.ended || master.seeking || !source.readyState) return
      source.play().catch(error => {
        if (!disposed && error.name !== 'AbortError') setUnavailable(true)
      })
    }
    const events = { playing: follow, pause, waiting: pause, seeking: pause, seeked: follow,
      ended: pause, ratechange: sync, timeupdate: sync }
    for (const [type, fn] of Object.entries(events)) master.addEventListener(type, fn)
    source.addEventListener('loadedmetadata', follow)
    follow()
    return () => {
      disposed = true
      for (const [type, fn] of Object.entries(events)) master.removeEventListener(type, fn)
      source.removeEventListener('loadedmetadata', follow)
      source.pause()
    }
  }, [enabled, original, job.start, job.count, job.fps])

  return <>
    <div className={enabled ? 'grid gap-px bg-black sm:grid-cols-2' : 'bg-black'}>
      {enabled && <figure className="relative flex min-w-0 items-center">
        <video ref={before} aria-label="Original section" className={VIDEO} src={original} muted playsInline
          preload="auto" onError={() => setUnavailable(true)} />
        <figcaption className="absolute left-2 top-2 rounded bg-black/70 px-2 py-1 text-xs text-white">Source</figcaption>
      </figure>}
      <figure className="relative flex min-w-0 items-center">
        <video ref={output} controls playsInline preload="metadata" className={VIDEO} aria-label="MoBack video" src={url} />
        {enabled && <figcaption className="pointer-events-none absolute left-2 top-2 rounded bg-black/70 px-2 py-1 text-xs text-white">MoBack</figcaption>}
      </figure>
    </div>
    {original && <div className="flex flex-wrap items-center gap-2 px-4 pt-3">
      {!unavailable && <button type="button" className={enabled ? SOFT : GHOST} aria-pressed={enabled}
        onClick={() => toggle(!enabled)}>Compare with source</button>}
      {enabled && <span className={NOTE}>Use the MoBack player to control both videos.</span>}
      {unavailable && <span className={NOTE}>The original video is unavailable for comparison.</span>}
    </div>}
  </>
}
