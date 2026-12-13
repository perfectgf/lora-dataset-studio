import InstallRunner from '../setup/InstallRunner'
import { fmtSize } from '../setup/fmtSize'

/**
 * The vision model a caption pass needs, downloading before the pass starts —
 * with Setup's own pull (InstallRunner `ollama_model`): what is downloaded, its
 * size, its progress, and Stop. The pass starts by itself when it is done
 * (`onDone`); Stop or Close leaves everything as it was (`onClose`). Same panel
 * on the Dataset and the Bank.
 */
export default function CaptionModelDownload({ model, bytes, onDone, onClose }) {
  return (
    <div role="status"
      className="space-y-2 rounded-lg border border-amber-400/40 bg-amber-500/10 px-3 py-2 text-sm text-content">
      <div className="flex items-start gap-2">
        <p className="m-0 min-w-0 flex-1">
          Downloading the vision model <span className="break-all font-mono">{model}</span>
          {bytes ? ` (${fmtSize(bytes)})` : ''} — captioning starts by itself when it is done.
        </p>
        <button type="button" onClick={onClose}
          className="shrink-0 text-xs text-content-muted underline hover:text-content">
          Close
        </button>
      </div>
      <InstallRunner action="ollama_model" autoStart buttonLabel="Download the vision model"
        busyLabel="Downloading…" cancelLabel="Stop download"
        successMessage="Vision model downloaded — captioning starts now."
        onDone={onDone} onCancelled={onClose} />
    </div>
  )
}
