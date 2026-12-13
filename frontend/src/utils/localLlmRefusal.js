/* A caption pass refused because the local vision engine (Ollama or LM Studio)
 * cannot answer: not installed, not running and not startable, its vision model
 * not downloaded, or an error / no answer in time (backend
 * operation_errors.LocalLlmUnavailable, `code: 'local_llm_unavailable'`).
 *
 * The Dataset gets it in the 409 body ({error, code, cause, fix}), the Bank in
 * its finished job snapshot (`activity.refusal` = {code, cause, fix, message}).
 * Both show the same note: the server's sentence, then ONE way out:
 *   - `fix: 'install_ollama'`: the one-click install (a button, not a link);
 *   - Ollama absent where LDS cannot install it: the official download;
 *   - an engine that runs but failed or timed out: Settings > Local tools,
 *     where the model is chosen;
 *   - anything else missing: Setup's local-LLM step (start, download, both
 *     providers).
 * `fix: 'pull_model'` is answered before the note: the workspace downloads the
 * model and runs the pass again (CaptionModelDownload).
 *
 * Plain .js (no JSX) so `node --test` can hold it.
 */
import { OLLAMA_OFFICIAL_DOWNLOAD } from './captionReadiness.js'

export const LOCAL_LLM_REFUSAL_CODE = 'local_llm_unavailable'

const SETUP = { href: '#/setup?step=ollama', label: 'Open Setup' }
const LOCAL_TOOLS = { href: '#/settings/local-tools', label: 'Open Settings ▸ Local tools' }
const OFFICIAL = { href: OLLAMA_OFFICIAL_DOWNLOAD, label: 'Download Ollama (official)' }

/** {message, cause, fix, install, href, label} for a refusal, or null when it is not
 *  one. `refusal` is {code, cause, fix?, message?}; `message` overrides its message.
 *  `caps` (optional) tells whether an absent Ollama can be installed from LDS. */
export function localLlmRefusal(refusal, message, caps = null) {
  if (!refusal || typeof refusal !== 'object' || refusal.code !== LOCAL_LLM_REFUSAL_CODE) return null
  const text = String(message ?? refusal.message ?? '').trim()
  if (!text) return null
  const cause = String(refusal.cause || '')
  const fix = refusal.fix === 'install_ollama' || refusal.fix === 'pull_model' ? refusal.fix : ''
  if (fix === 'install_ollama') return { message: text, cause, fix, install: true, href: '', label: '' }
  const ollama = !caps || (caps.local_llm || {}).provider !== 'lmstudio'
  const link = (cause === 'failed' || cause === 'timeout') ? LOCAL_TOOLS
    : (cause === 'missing' && ollama && caps && !(caps.ollama || {}).runtime_installable) ? OFFICIAL
      : SETUP
  return { message: text, cause, fix, install: false, href: link.href, label: link.label }
}

/** The Dataset's 409 body as the refusal the note reads, or null. */
export function refusalFromResponse(body) {
  if (!body || body.code !== LOCAL_LLM_REFUSAL_CODE) return null
  return { code: body.code, cause: body.cause || '', fix: body.fix || '', message: body.error || '' }
}
