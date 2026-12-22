// What can run, as the page and Setup say it. Pure.
export const MODELS = [
  { action: 'panorama_360_model', slot: 'model', label: 'Iris-360 Fast, makes the panorama (9.19 GB)' },
  { action: 'panorama_360_text_encoder', slot: 'text_encoder', label: 'Qwen3 8B, reads your description, shared with Klein (8.66 GB)' },
  { action: 'panorama_360_vae', slot: 'vae', label: 'FLUX.2 VAE, shared with Klein (336 MB)' },
]

export function setupRows(caps) {
  return [{ label: '360° panorama',
    what: 'Turn a description or photos into a place you can look around in, in your ComfyUI',
    ok: caps?.panorama_360?.ok === true, topic: 'panorama-360-setup' }]
}

export function modelRows(caps) {
  const ready = caps?.panorama_360?.models || {}
  const folder = !!caps?.comfyui?.dir_valid
  return MODELS.map(({ action, slot, label }) => ({
    action, label, present: ready[slot] === true, available: folder,
    hint: folder ? '' : 'Choose the ComfyUI folder in Local tools first.',
  }))
}

/** What ComfyUI itself lacks, whatever the models: a sentence, or nothing. */
export function comfyTrouble(status) {
  if (!status) return ''
  if (!status.reachable) return 'ComfyUI does not answer. Start it, then check again.'
  if (status.old_comfyui) return `Update ComfyUI with its normal updater and restart it when idle. It is version ${status.old_comfyui}, and Iris-360 needs 0.27 or newer.`
  if (status.missing_nodes.length) return `Update ComfyUI with its normal updater and restart it when idle. Missing native nodes: ${status.missing_nodes.join(', ')}.`
  return ''
}

/** The model slots that still have to be installed. */
export const missingSlots = status => MODELS.map(model => model.slot)
  .filter(slot => status && status.models[slot].state !== 'ready')
