/* A caption pass refused because the local vision engine (Ollama or LM Studio)
 * cannot answer: not installed, not running and not startable, its vision model
 * not downloaded, or an error / no answer in time (backend
 * operation_errors.LocalLlmUnavailable, `code: 'local_llm_unavailable'`).
 *
 * The Dataset gets it in the 409 body ({error, code, cause}), the Bank in its
 * finished job snapshot (`activity.refusal` = {code, cause, message}). Both show
 * the same note: the server's sentence, then ONE link to where it is fixed.
 * Setup's local-LLM step installs, starts and downloads for both providers;
 * an engine that runs but failed or timed out is a model choice, made in
 * Settings ▸ Local tools.
 *
 * Plain .js (no JSX) so `node --test` can hold it.
 */

export const LOCAL_LLM_REFUSAL_CODE = 'local_llm_unavailable'

const SETUP = { href: '#/setup?step=ollama', label: 'Open Setup' }
const LOCAL_TOOLS = { href: '#/settings/local-tools', label: 'Open Settings ▸ Local tools' }

/** {message, cause, href, label} for a refusal, or null when it is not one.
 *  `refusal` is {code, cause, message?}; `message` overrides refusal.message. */
export function localLlmRefusal(refusal, message) {
  if (!refusal || typeof refusal !== 'object' || refusal.code !== LOCAL_LLM_REFUSAL_CODE) return null
  const text = String(message ?? refusal.message ?? '').trim()
  if (!text) return null
  const cause = String(refusal.cause || '')
  const link = (cause === 'failed' || cause === 'timeout') ? LOCAL_TOOLS : SETUP
  return { message: text, cause, href: link.href, label: link.label }
}

/** The Dataset's 409 body as the refusal the note reads, or null. */
export function refusalFromResponse(body) {
  if (!body || body.code !== LOCAL_LLM_REFUSAL_CODE) return null
  return { code: body.code, cause: body.cause || '', message: body.error || '' }
}
