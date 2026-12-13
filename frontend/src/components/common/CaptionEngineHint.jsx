import InstallRunner from '../setup/InstallRunner'

const TONE = { ok: 'text-emerald-400', info: 'text-content-subtle', warn: 'text-amber-300/90' }
const ICON = { ok: '✓', info: '•', warn: '⚠' }

/**
 * One line under a Caption button: what the click will do with the local vision
 * engine — ready, started first, its model downloaded first (with its size), or
 * not installed (with the one-click install). Same words on the Dataset and the
 * Bank; `readiness` comes from utils/captionReadiness.js.
 */
export default function CaptionEngineHint({ readiness, onInstalled }) {
  if (!readiness) return null
  const external = (readiness.href || '').startsWith('http')
  return (
    <div className="flex flex-col gap-1">
      <p className={`m-0 text-[0.6875rem] ${TONE[readiness.tone] || TONE.info}`}>
        <span aria-hidden="true">{ICON[readiness.tone] || ICON.info}</span>{' '}{readiness.text}
        {readiness.href && (
          <>{' '}<a href={readiness.href} target={external ? '_blank' : undefined}
            rel={external ? 'noreferrer' : undefined} className="underline hover:text-amber-200">
            {readiness.linkLabel}
          </a></>
        )}
      </p>
      {readiness.state === 'install' && (
        <InstallRunner action="ollama_runtime" buttonLabel="Install Ollama from LDS" onDone={onInstalled} />
      )}
    </div>
  )
}
