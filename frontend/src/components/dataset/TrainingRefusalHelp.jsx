import HuggingFaceTokenSetup from '../common/HuggingFaceTokenSetup.jsx'
import SettingsLink from '../common/SettingsLink'

// Keep the refusal readable on older clients as well. Only link to a
// known model page, never to a URL supplied by an exception or a run name.
export default function TrainingRefusalHelp({ message }) {
  const text = String(message ?? '')
  if (text.includes('Anima requires a compatible Diffusers installation')) {
    return <SettingsLink section="local-tools" focus="aitoolkit-python" tone="warning">
      Check AI Toolkit Python
    </SettingsLink>
  }
  const repo = text.match(/Hugging Face refused (krea\/Krea-2-(?:Raw|Turbo)) \(HTTP 40[13]\)/)?.[1]
  if (!repo) return null
  return (
    <div className="mt-1.5 break-words rounded-lg border border-amber-400/40 bg-amber-500/10 p-2 text-xs text-amber-100">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <a href={`https://huggingface.co/${repo}`} target="_blank" rel="noreferrer" className="underline">
          Review access to {repo} ↗
        </a>
        <SettingsLink section="local-tools" focus="HF_TOKEN" tone="warning">
          Configure Hugging Face token
        </SettingsLink>
      </div>
      <HuggingFaceTokenSetup />
    </div>
  )
}
