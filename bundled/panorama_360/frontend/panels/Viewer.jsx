import { useCallback, useEffect, useRef, useState } from 'react'
import { START, createSphere, drag, press, zoom } from '../lib/sphere.js'

const spread = points => Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y)

/** Look around in one finished panorama. Without WebGL 2 the flat picture is shown instead. */
export default function Viewer({ src, label }) {
  const frame = useRef(null)
  const canvas = useRef(null)
  const sphere = useRef(null)
  const look = useRef(START)
  const fingers = useRef(new Map())
  const pending = useRef(0)
  const [state, setState] = useState('loading')
  const [full, setFull] = useState(false)

  const draw = useCallback(() => {
    if (pending.current) return
    pending.current = requestAnimationFrame(() => { pending.current = 0; sphere.current?.draw(look.current) })
  }, [])
  const see = useCallback(next => { if (next) { look.current = next; draw() } }, [draw])

  useEffect(() => {
    const surface = canvas.current
    let image = null
    let alive = true
    const start = () => {
      sphere.current = createSphere(surface)
      if (!sphere.current) { setState('flat'); return }
      if (image) { sphere.current.show(image); draw() }
    }
    start()
    look.current = START
    setState(now => now === 'flat' ? now : 'loading')
    const loading = new Image()
    loading.onload = () => {
      if (!alive) return
      image = loading
      if (!sphere.current) return
      sphere.current.show(image)
      setState('ready')
      draw()
    }
    loading.onerror = () => { if (alive) setState('failed') }
    loading.src = src
    const fit = new ResizeObserver(() => {
      const sharp = Math.min(window.devicePixelRatio || 1, 2)
      surface.width = Math.max(1, Math.round(surface.clientWidth * sharp))
      surface.height = Math.max(1, Math.round(surface.clientHeight * sharp))
      draw()
    })
    fit.observe(surface)
    // React listens to the wheel passively; the page must not scroll while the view zooms.
    const wheel = event => { event.preventDefault(); see(zoom(look.current, Math.exp(event.deltaY * 0.001))) }
    const lost = event => event.preventDefault()
    surface.addEventListener('wheel', wheel, { passive: false })
    surface.addEventListener('webglcontextlost', lost)
    surface.addEventListener('webglcontextrestored', start)
    return () => {
      alive = false
      fit.disconnect()
      surface.removeEventListener('wheel', wheel)
      surface.removeEventListener('webglcontextlost', lost)
      surface.removeEventListener('webglcontextrestored', start)
      cancelAnimationFrame(pending.current)
      pending.current = 0
      sphere.current?.dispose()
      sphere.current = null
    }
  }, [src, draw, see])

  useEffect(() => {
    const changed = () => setFull(document.fullscreenElement === frame.current)
    document.addEventListener('fullscreenchange', changed)
    return () => document.removeEventListener('fullscreenchange', changed)
  }, [])

  const down = event => {
    event.currentTarget.setPointerCapture(event.pointerId)
    fingers.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
  }
  const move = event => {
    const before = fingers.current.get(event.pointerId)
    if (!before) return
    const now = { x: event.clientX, y: event.clientY }
    if (fingers.current.size === 2) {
      const apart = spread([...fingers.current.values()])
      fingers.current.set(event.pointerId, now)
      see(zoom(look.current, apart / Math.max(1, spread([...fingers.current.values()]))))
      return
    }
    fingers.current.set(event.pointerId, now)
    see(drag(look.current, now.x - before.x, now.y - before.y, event.currentTarget.clientHeight))
  }
  const up = event => fingers.current.delete(event.pointerId)
  const key = event => {
    const next = event.ctrlKey || event.metaKey || event.altKey ? null : press(look.current, event.key)
    if (next) { event.preventDefault(); see(next) }
  }
  const fullscreen = () => {
    if (full) document.exitFullscreen()
    else frame.current.requestFullscreen().catch(() => { /* refused by the browser: the view stays in the page */ })
  }

  return <div ref={frame} className="relative h-full w-full overflow-hidden bg-black">
    <canvas ref={canvas} tabIndex={0} aria-label={`360° view of ${label}. Drag or use the arrow keys to look around, plus and minus to zoom.`}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key}
      className={`block h-full w-full cursor-grab touch-none active:cursor-grabbing ${state === 'flat' ? 'hidden' : ''}`} />
    {state === 'flat' && <img src={src} alt={label} className="block h-full w-full object-contain" />}
    {state === 'loading' && <p role="status" className="pointer-events-none absolute inset-0 m-0 flex items-center justify-center text-sm text-white/80">Loading…</p>}
    {state === 'failed' && <p role="alert" className="absolute inset-0 m-0 flex items-center justify-center p-4 text-center text-sm text-white/80">This panorama could not be loaded.</p>}
    {state === 'ready' && <p className="pointer-events-none absolute bottom-2 left-2 m-0 rounded bg-black/60 px-2 py-1 text-xs text-white/90">Drag to look around, scroll or pinch to zoom</p>}
    {state === 'ready' && document.fullscreenEnabled && <button type="button" onClick={fullscreen}
      className="absolute right-2 top-2 min-h-10 rounded-lg bg-black/60 px-3 text-sm text-white hover:bg-black/80">{full ? 'Exit full screen' : 'Full screen'}</button>}
  </div>
}
