/* What clicking Caption will do with the local vision engine, said BEFORE the
 * click, the same way on the Dataset and the Bank.
 *
 * Read from the capabilities snapshot the app already holds (CapabilitiesContext):
 * no request of its own, nothing that loads a model or wakes the graphics card.
 * The states are the ones the click can meet:
 *   ready     the engine answers with its model (or JoyCaption covers the pass)
 *   start     installed but stopped: LDS starts it on the click
 *   load      LM Studio runs: LDS loads its vision model on the click
 *   download  Ollama runs without its vision model: the click downloads it
 *             (size shown when known), then captions without another click
 *   install   Ollama is absent and LDS can install it in one click
 *   missing   nothing LDS can do from here: the official way, or Setup
 *
 * Plain .js (no JSX) so `node --test` can hold every branch.
 */
import { fmtSize } from '../components/setup/fmtSize.js'

export const OLLAMA_OFFICIAL_DOWNLOAD = 'https://ollama.com/download'
const SETUP_LLM = '#/setup?step=ollama'

function isLoopback(url) {
  try {
    const host = new URL(url || 'http://127.0.0.1:11434').hostname
    return host === 'localhost' || host === '[::1]' || host === '::1' || host.startsWith('127.')
  } catch {
    return false
  }
}

/** {state, tone, text, model?, bytes?, href?, linkLabel?} or null (nothing to say). */
export function captionEngineReadiness(caps, { backend = '' } = {}) {
  if (!caps || typeof caps !== 'object') return null
  const captioners = caps.captioners || {}
  const engine = String(backend || captioners.backend || 'auto').toLowerCase()
  if (engine === 'none') return null
  if (engine === 'joycaption' || (engine === 'auto' && captioners.joycaption)) {
    return captioners.joycaption ? { state: 'ready', tone: 'ok', text: 'JoyCaption is ready' } : null
  }
  if ((caps.local_llm || {}).provider === 'lmstudio') {
    const l = caps.lmstudio || {}
    if (l.reachable && l.model_ready) return { state: 'ready', tone: 'ok', text: 'LM Studio is ready' }
    if (l.reachable) {
      return { state: 'load', tone: 'info', text: 'LM Studio runs: its vision model is loaded on the first caption' }
    }
    if (l.installed) return { state: 'start', tone: 'info', text: 'LM Studio is stopped: LDS starts it on the first caption' }
    return { state: 'missing', tone: 'warn', text: 'LM Studio is not answering', href: SETUP_LLM, linkLabel: 'Open Setup' }
  }
  const o = caps.ollama || {}
  if (o.reachable && o.vision_model_ready) return { state: 'ready', tone: 'ok', text: 'Ollama is ready' }
  if (o.reachable) {
    const model = o.vision_model || ''
    if (!model) {
      return { state: 'missing', tone: 'warn', text: 'No Ollama vision model is chosen',
        href: SETUP_LLM, linkLabel: 'Open Setup' }
    }
    const bytes = Number(o.vision_model_bytes) || 0
    return { state: 'download', tone: 'info', model, bytes,
      text: `The first caption downloads the vision model ${model}${bytes ? ` (${fmtSize(bytes)})` : ''}, then captions` }
  }
  if (o.installed) return { state: 'start', tone: 'info', text: 'Ollama is stopped: LDS starts it on the first caption' }
  if (!isLoopback(o.url)) {
    return { state: 'missing', tone: 'warn', text: 'Ollama is not answering at its configured address',
      href: SETUP_LLM, linkLabel: 'Open Setup' }
  }
  if (o.runtime_installable) return { state: 'install', tone: 'warn', text: 'Ollama is not installed' }
  return { state: 'missing', tone: 'warn', text: 'Ollama is not installed',
    href: OLLAMA_OFFICIAL_DOWNLOAD, linkLabel: 'Download Ollama (official)' }
}
