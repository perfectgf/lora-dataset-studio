import { localLlmRefusal } from '../../utils/localLlmRefusal.js'

/**
 * Why a caption pass could not use the local vision engine, and the one place
 * that fixes it. Said the same way on the Bank and on the Dataset; it stays until
 * the next caption pass starts, so the toast is not the only trace of it.
 */
export default function LocalLlmRefusalNote({ refusal }) {
  const note = localLlmRefusal(refusal)
  if (!note) return null
  return (
    <p role="alert"
      className="m-0 rounded-lg border border-amber-400/40 bg-amber-500/10 px-3 py-2 text-sm text-content">
      <span aria-hidden>⚠</span>{' '}{note.message}{' '}
      <a href={note.href} className="font-semibold text-amber-200 underline hover:text-amber-100">
        {note.label}
      </a>
    </p>
  )
}
