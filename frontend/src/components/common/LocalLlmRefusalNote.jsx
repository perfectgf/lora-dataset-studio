import { localLlmRefusal } from '../../utils/localLlmRefusal.js'
import InstallRunner from '../setup/InstallRunner'

/**
 * Why a caption pass could not use the local vision engine, and the one way out:
 * the one-click Ollama install when LDS can do it, else the place that fixes it.
 * Said the same way on the Bank and on the Dataset; it stays until the next
 * caption pass starts, so the toast is not the only trace of it.
 */
export default function LocalLlmRefusalNote({ refusal, caps = null, onInstalled }) {
  const note = localLlmRefusal(refusal, undefined, caps)
  if (!note) return null
  const external = note.href.startsWith('http')
  return (
    <div role="alert"
      className="space-y-2 rounded-lg border border-amber-400/40 bg-amber-500/10 px-3 py-2 text-sm text-content">
      <p className="m-0">
        <span aria-hidden>⚠</span>{' '}{note.message}{' '}
        {note.href && (
          <a href={note.href} target={external ? '_blank' : undefined} rel={external ? 'noreferrer' : undefined}
            className="font-semibold text-amber-200 underline hover:text-amber-100">
            {note.label}
          </a>
        )}
      </p>
      {note.install && (
        <InstallRunner action="ollama_runtime" buttonLabel="Install Ollama from LDS" onDone={onInstalled} />
      )}
    </div>
  )
}
