// The Ideogram 4.6 workspace's choices as saved in the browser, read back with the
// official 4.6 profile as defaults (ComfyUI's Ideogram 4.6 templates): magic prompt on,
// 12 Euler steps, mu 1.25, std 2.25, alpha 0.25, references kept at their size, and a
// snapback pass at threshold 15, blur 8, feather 60 with shade match. A painted mask
// inpaints by default: only that area is regenerated, from scratch at force 1.
export const IDEOGRAM_DEFAULTS = Object.freeze({
  mode: 't2i', magic_prompt: true, mp_seed: null, temperature: 0.7, top_k: 20, top_p: 0.8,
  max_length: 8192, steps: 12, mu: 1.25, std: 2.25, alpha: 0.25, sampler: 'euler',
  reference_resolution: 'keep', reference_megapixels: 1.0,
  snapback: true, change_threshold: 15, blur: 8, feather: 60, shade_match: true,
  inpaint: true, denoise: 1.0,
});

// Ranges of the ComfyUI nodes' own inputs (Ideogram46MagicPrompt, Ideogram4Scheduler,
// ReferenceMultiLatent, Ideogram46Snapback). The server's /api/studio/ideogram/options
// sends the same table; this copy only keeps a stored value usable before it answers.
export const IDEOGRAM_LIMITS = Object.freeze({
  max_images: 50, steps: [1, 200], mu: [-10, 10], std: [0.1, 5], alpha: [0, 2],
  temperature: [0, 2], top_k: [0, 1000], top_p: [0, 1], max_length: [1, 32768],
  change_threshold: [0, 255], blur: [0, 64], feather: [0, 512], reference_megapixels: [0.01, 16],
  denoise: [0.01, 1],
});

const INTEGER_KEYS = new Set(['steps', 'top_k', 'max_length']);
const MAX_SEED = Number.MAX_SAFE_INTEGER;

/** `value` as a number inside `key`'s range, or null when it is not one. */
export function parseIdeogramNumber(key, value, limits = IDEOGRAM_LIMITS) {
  const number = value === null || value === undefined || (typeof value === 'string' && value.trim() === '')
    ? NaN : Number(value);
  const [low, high] = limits?.[key] || IDEOGRAM_LIMITS[key];
  if (!Number.isFinite(number) || number < low || number > high
      || (INTEGER_KEYS.has(key) && !Number.isInteger(number))) return null;
  return number;
}

/** `value` as a number inside `key`'s range, or the official default. */
export function ideogramNumber(key, value, limits = IDEOGRAM_LIMITS) {
  return parseIdeogramNumber(key, value, limits) ?? IDEOGRAM_DEFAULTS[key];
}

/** A magic prompt seed: null follows the image's seed. */
export function ideogramSeed(value) {
  if (value === null || value === undefined || value === '') return null;
  const number = Number(value);
  return Number.isInteger(number) && number >= 0 && number <= MAX_SEED ? number : null;
}

const imageRef = (item) => (item && typeof item === 'object' && typeof item.id === 'string'
  && /^[a-f0-9]{64}$/.test(item.id) ? item : null);

export function readIdeogramWorkspace(saved) {
  const state = saved && typeof saved === 'object' ? saved : {};
  const number = (key) => ideogramNumber(key, state[key]);
  const flag = (key) => (typeof state[key] === 'boolean' ? state[key] : IDEOGRAM_DEFAULTS[key]);
  return {
    mode: state.mode === 'edit' ? 'edit' : 't2i',
    magic_prompt: flag('magic_prompt'),
    mp_seed: ideogramSeed(state.mp_seed),
    temperature: number('temperature'), top_k: number('top_k'), top_p: number('top_p'),
    max_length: number('max_length'),
    steps: number('steps'), mu: number('mu'), std: number('std'), alpha: number('alpha'),
    sampler: typeof state.sampler === 'string' && /^[a-z0-9_]{1,40}$/.test(state.sampler)
      ? state.sampler : IDEOGRAM_DEFAULTS.sampler,
    references: Array.isArray(state.references)
      ? state.references.map(imageRef).filter(Boolean).slice(0, IDEOGRAM_LIMITS.max_images) : [],
    reference_resolution: state.reference_resolution === 'resize' ? 'resize' : 'keep',
    reference_megapixels: number('reference_megapixels'),
    snapback: flag('snapback'),
    change_threshold: number('change_threshold'), blur: number('blur'), feather: number('feather'),
    shade_match: flag('shade_match'),
    mask: imageRef(state.mask),
    inpaint: flag('inpaint'), denoise: number('denoise'),
  };
}

/** The run's `ideogram_options`: Text to image sends no image, and only Edit a mask
 * (the area to inpaint, or the Snapback's areas that always keep the edit). */
export function ideogramPayload(state) {
  const edit = state.mode === 'edit';
  return {
    mode: edit ? 'edit' : 't2i', magic_prompt: !!state.magic_prompt, mp_seed: ideogramSeed(state.mp_seed),
    temperature: state.temperature, top_k: state.top_k, top_p: state.top_p, max_length: state.max_length,
    steps: state.steps, mu: state.mu, std: state.std, alpha: state.alpha, sampler: state.sampler,
    references: edit ? state.references.map(({ id }) => ({ id })) : [],
    reference_resolution: state.reference_resolution, reference_megapixels: state.reference_megapixels,
    snapback: !!state.snapback, change_threshold: state.change_threshold, blur: state.blur,
    feather: state.feather, shade_match: !!state.shade_match,
    inpaint: !!state.inpaint, denoise: state.denoise,
    mask: edit && state.mask && (state.inpaint || state.snapback) ? { id: state.mask.id } : null,
  };
}
