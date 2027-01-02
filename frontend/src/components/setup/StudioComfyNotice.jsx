import { useCapabilities } from '../../context/CapabilitiesContext'

// The server checks the saved installation folder before writing a model. A
// reachable remote API does not prove that the local folder is usable, and a
// stopped server does not prevent downloads into an already validated folder.
export function useStudioComfyCheck(hasDownloads) {
  const { caps, known, refresh } = useCapabilities()
  const comfy = known ? caps.comfyui : null
  const needsFolder = hasDownloads && comfy?.dir_valid === false
  const offline = comfy?.reachable === false
  return {
    needsFolder, offline, comfy,
    recheck: () => (needsFolder || offline) ? refresh(true) : null,
  }
}

export default function StudioComfyNotice({ needsFolder, offline, comfy }) {
  if (!needsFolder && !offline) return null
  return (
    <div role="status" className="space-y-1 break-words rounded-lg border border-amber-400/40 bg-amber-400/5 p-3 text-xs text-content">
      {offline && <p>{comfy.hint || 'ComfyUI did not answer. Check the API address and start ComfyUI before generating.'}</p>}
      {needsFolder && <p>
        {comfy.reachable && 'ComfyUI is connected. '}
        To download models locally, select the ComfyUI folder containing <code>main.py</code> and <code>models/</code> in Setup and save it.
        For a remote server without a shared folder, install the files on that server.
      </p>}
      <a href="#/setup?step=comfyui" className="inline-flex min-h-10 items-center text-primary underline">
        Open ComfyUI setup
      </a>
    </div>
  )
}
