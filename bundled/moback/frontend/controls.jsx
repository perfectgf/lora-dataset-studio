import { useEffect, useState } from 'react'

export const BUTTON = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-45 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary'
export const GHOST = BUTTON + ' border-border bg-surface hover:border-border-strong hover:bg-surface-raised text-content'
export const PRIMARY = BUTTON + ' border-primary/60 bg-primary text-gray-950 hover:bg-primary-dark'
export const SOFT = BUTTON + ' border-primary/40 bg-primary/10 text-primary hover:bg-primary/20'
export const FIELD = 'block min-h-10 w-full min-w-0 rounded-lg border border-border-strong bg-app px-2.5 py-2 text-sm text-content outline-none focus:border-primary disabled:opacity-60'
export const CARD = 'min-w-0 rounded-xl border border-border bg-surface'
export const LABEL = 'block text-xs font-semibold text-content-muted'
export const NOTE = 'text-xs leading-relaxed text-content-muted'
export const LINK = 'text-xs font-medium text-primary underline underline-offset-2'

const paths = {
  scene: 'M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 17l5-5 4 4 3-3 6 6M16 7v4M14 9h4',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  close: 'M6 6l12 12M18 6 6 18',
  download: 'M12 3v13m-5-5 5 5 5-5M4 17v3h16v-3',
  film: 'M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM7 3v18M17 3v18M3 9h4M3 15h4M17 9h4M17 15h4',
  check: 'M4 12l5 5L20 6',
  dice: 'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM8 8h.1M12 12h.1M16 16h.1',
}

export function Icon({ name, size = 16 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" focusable="false" aria-hidden="true">
    <path d={paths[name]} />
  </svg>
}

export function ErrorNote({ children }) {
  return children ? <p role="alert" className="break-words rounded-lg border border-rose-400/30 bg-rose-400/10 p-2 text-xs leading-relaxed text-rose-300">{children}</p> : null
}

export function Options({ label, value, options, onChange, disabled }) {
  return <div role="group" aria-label={label} className="flex items-stretch gap-1 rounded-lg border border-border bg-app p-1">
    {Object.entries(options).map(([id, name]) =>
      <button key={id} type="button" aria-pressed={id === value} disabled={disabled} onClick={() => onChange(id)}
        className={`min-h-10 min-w-0 flex-auto rounded-md px-1.5 text-xs font-semibold disabled:opacity-60 ${value === id
          ? 'bg-surface-raised text-content shadow-sm ring-1 ring-border-strong' : 'text-content-muted hover:text-content'}`}>{name}</button>)}
  </div>
}

export function useObjectUrl(file) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    if (!file) { setUrl(''); return }
    const here = URL.createObjectURL(file)
    setUrl(here)
    return () => URL.revokeObjectURL(here)
  }, [file])
  return url
}

export async function readBlob(url, message, signal) {
  const target = new URL(url, window.location.href)
  if (target.origin !== window.location.origin) throw new Error(message)
  const response = await fetch(target.href, { credentials: 'same-origin', cache: 'no-store', signal })
  if (!response.ok) throw new Error(message)
  return response.blob()
}
