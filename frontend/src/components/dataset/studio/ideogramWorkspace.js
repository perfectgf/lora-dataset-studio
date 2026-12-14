// The Ideogram 4.6 workspace's choices as saved in the browser, read back with the
// official 4.6 profile as defaults (ComfyUI's Ideogram 4.6 templates): magic prompt on,
// 12 Euler steps, mu 1.25, std 2.25, alpha 0.25, references kept at their size, and a
// snapback pass at threshold 15, blur 8, feather 60 with shade match. A painted mask
// inpaints by default: only that area is regenerated, from scratch at force 1.
// Edit image changes its picture by default; Extend starts by growing the picture to
// 16:9 around its center (measured: a zoom out on every side repeated the subject in
// the new space), Reframe centers the picture, Remix runs at 0.6.
export const IDEOGRAM_DEFAULTS = Object.freeze({
  mode: 't2i', magic_prompt: true, mp_seed: null, temperature: 0.7, top_k: 20, top_p: 0.8,
  max_length: 8192, steps: 12, mu: 1.25, std: 2.25, alpha: 0.25, sampler: 'euler',
  reference_resolution: 'keep', reference_megapixels: 1.0,
  snapback: true, change_threshold: 15, blur: 8, feather: 60, shade_match: true,
  inpaint: true, denoise: 1.0,
  operation: 'edit', extend_by: 'format', extend_format: '16:9', anchor: 'center', remix_strength: 0.6,
});
// Saved with the workspace once it starts Extend on a format: a workspace saved before
// switches once, unless its margins were set by hand; the user's later choice stays.
const EXTEND_START = 'format';

export const IDEOGRAM_OPERATIONS = ['edit', 'extend', 'reframe', 'remix'];
export const IDEOGRAM_ANCHORS = ['top-left', 'top', 'top-right', 'left', 'center', 'right',
  'bottom-left', 'bottom', 'bottom-right'];
export const EXTEND_SIDES = ['extend_top', 'extend_bottom', 'extend_left', 'extend_right'];
// The model's own side limit (Ideogram4Scheduler and the latent).
export const IDEOGRAM_MAX_SIDE = 8192;

// Ranges of the ComfyUI nodes' own inputs (Ideogram46MagicPrompt, Ideogram4Scheduler,
// ReferenceMultiLatent, Ideogram46Snapback). The server's /api/studio/ideogram/options
// sends the same table; this copy only keeps a stored value usable before it answers.
export const IDEOGRAM_LIMITS = Object.freeze({
  max_images: 50, steps: [1, 200], mu: [-10, 10], std: [0.1, 5], alpha: [0, 2],
  temperature: [0, 2], top_k: [0, 1000], top_p: [0, 1], max_length: [1, 32768],
  change_threshold: [0, 255], blur: [0, 64], feather: [0, 512], reference_megapixels: [0.01, 16],
  denoise: [0.01, 1], remix_strength: [0.01, 1],
  extend_top: [0, 8192], extend_bottom: [0, 8192], extend_left: [0, 8192], extend_right: [0, 8192],
});

const INTEGER_KEYS = new Set(['steps', 'top_k', 'max_length', ...EXTEND_SIDES]);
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
const imageList = (value) => (Array.isArray(value)
  ? value.map(imageRef).filter(Boolean).slice(0, IDEOGRAM_LIMITS.max_images) : []);

/** [w, h] of a 'W:H' format, or null. */
export function formatRatio(format) {
  const match = /^(\d{1,3}):(\d{1,3})$/.exec(String(format || ''));
  return match && Number(match[1]) > 0 && Number(match[2]) > 0 ? [Number(match[1]), Number(match[2])] : null;
}

const anchored = (free, anchor, start, end) => (anchor.includes(start) ? 0
  : anchor.includes(end) ? free : Math.floor(free / 2));

/** The four margins that grow a `width`×`height` picture to `format` (one direction only),
 * the picture sitting at `anchor`. All zero when it already has that shape. */
export function extendMarginsForFormat(width, height, format, anchor = 'center') {
  const ratio = formatRatio(format);
  const none = { extend_top: 0, extend_bottom: 0, extend_left: 0, extend_right: 0 };
  if (!ratio || !(width > 0) || !(height > 0)) return none;
  const target = ratio[0] / ratio[1];
  const wide = Math.round(height * target) - width;
  const tall = Math.round(width / target) - height;
  if (wide > 0) {
    const left = anchored(wide, anchor, 'left', 'right');
    return { ...none, extend_left: left, extend_right: wide - left };
  }
  if (tall > 0) {
    const top = anchored(tall, anchor, 'top', 'bottom');
    return { ...none, extend_top: top, extend_bottom: tall - top };
  }
  return none;
}

/** The zoom-out margins Extend starts with: a quarter of the picture on every side. */
export function defaultExtendMargins(width, height) {
  const side = (value) => Math.max(16, Math.round(value / 4 / 16) * 16);
  return { extend_top: side(height), extend_bottom: side(height), extend_left: side(width), extend_right: side(width) };
}

/** How Extend grows a saved workspace's picture. One saved before Extend started on a
 * format moves to it, unless the user set its margins: no margins, or the zoom out
 * the Studio filled in for its picture, were never set by hand. */
function readExtendBy(state, margins) {
  const extendBy = state.extend_by === 'margins' ? 'margins' : 'format';
  if (extendBy === 'format' || state.extend_start === EXTEND_START) return extendBy;
  const source = Array.isArray(state.references) ? state.references[0] : null;
  const auto = source?.width > 0 && source?.height > 0 ? defaultExtendMargins(source.width, source.height) : null;
  const untouched = EXTEND_SIDES.every((side) => !margins[side])
    || (auto && EXTEND_SIDES.every((side) => margins[side] === auto[side]));
  return untouched ? 'format' : 'margins';
}

/** The margins a state sends for `source` ({width, height}). */
export function extendMargins(state, source) {
  if (state.extend_by === 'format') {
    return extendMarginsForFormat(source?.width, source?.height, state.extend_format, state.anchor);
  }
  return Object.fromEntries(EXTEND_SIDES.map((side) => [side, state[side] || 0]));
}

/** The box (x, y, w, h) a Reframe gives the picture inside the format's canvas: the whole
 * picture, scaled to fit, at `anchor`; null when it already fills that canvas. */
export function reframeBox(width, height, canvasWidth, canvasHeight, anchor = 'center') {
  if (!(width > 0) || !(height > 0) || !(canvasWidth > 0) || !(canvasHeight > 0)) return null;
  const scale = Math.min(canvasWidth / width, canvasHeight / height);
  const w = Math.min(canvasWidth, Math.max(1, Math.round(width * scale)));
  const h = Math.min(canvasHeight, Math.max(1, Math.round(height * scale)));
  if (w === canvasWidth && h === canvasHeight) return null;
  return [anchored(canvasWidth - w, anchor, 'left', 'right'), anchored(canvasHeight - h, anchor, 'top', 'bottom'), w, h];
}

export function readIdeogramWorkspace(saved) {
  const state = saved && typeof saved === 'object' ? saved : {};
  const number = (key) => ideogramNumber(key, state[key]);
  const flag = (key) => (typeof state[key] === 'boolean' ? state[key] : IDEOGRAM_DEFAULTS[key]);
  const margins = Object.fromEntries(EXTEND_SIDES.map((side) => [side, parseIdeogramNumber(side, state[side]) ?? 0]));
  return {
    mode: state.mode === 'edit' ? 'edit' : 't2i',
    magic_prompt: flag('magic_prompt'),
    mp_seed: ideogramSeed(state.mp_seed),
    temperature: number('temperature'), top_k: number('top_k'), top_p: number('top_p'),
    max_length: number('max_length'),
    steps: number('steps'), mu: number('mu'), std: number('std'), alpha: number('alpha'),
    sampler: typeof state.sampler === 'string' && /^[a-z0-9_]{1,40}$/.test(state.sampler)
      ? state.sampler : IDEOGRAM_DEFAULTS.sampler,
    references: imageList(state.references),
    // Text to image's own pictures: references only (a character, objects, a style).
    text_references: imageList(state.text_references),
    reference_resolution: state.reference_resolution === 'resize' ? 'resize' : 'keep',
    reference_megapixels: number('reference_megapixels'),
    snapback: flag('snapback'),
    change_threshold: number('change_threshold'), blur: number('blur'), feather: number('feather'),
    shade_match: flag('shade_match'),
    mask: imageRef(state.mask),
    inpaint: flag('inpaint'), denoise: number('denoise'),
    operation: IDEOGRAM_OPERATIONS.includes(state.operation) ? state.operation : IDEOGRAM_DEFAULTS.operation,
    extend_by: readExtendBy(state, margins),
    extend_start: EXTEND_START,
    ...margins,
    extend_format: formatRatio(state.extend_format) ? state.extend_format : IDEOGRAM_DEFAULTS.extend_format,
    anchor: IDEOGRAM_ANCHORS.includes(state.anchor) ? state.anchor : IDEOGRAM_DEFAULTS.anchor,
    remix_strength: number('remix_strength'),
  };
}

/** 'extend' or 'reframe' when a run's `ideogram_options` fill new space around the
 * picture, else null. Each opens on an empty prompt: the Studio's prompt was written
 * for another mode, and the magic prompt paints such a leftover in the new space. */
export function ideogramFillOperation(options) {
  return options?.mode === 'edit' && ['extend', 'reframe'].includes(options.operation) ? options.operation : null;
}

/** The run's `ideogram_options`: Text to image sends its reference pictures, Edit its
 * picture first; only a plain edit sends a mask (the area to inpaint, or the Snapback's
 * areas that always keep the edit), only Extend its four margins in pixels. */
export function ideogramPayload(state) {
  const edit = state.mode === 'edit';
  const operation = edit ? state.operation : 'edit';
  const images = edit ? state.references : state.text_references;
  return {
    mode: edit ? 'edit' : 't2i', magic_prompt: !!state.magic_prompt, mp_seed: ideogramSeed(state.mp_seed),
    temperature: state.temperature, top_k: state.top_k, top_p: state.top_p, max_length: state.max_length,
    steps: state.steps, mu: state.mu, std: state.std, alpha: state.alpha, sampler: state.sampler,
    references: (images || []).map(({ id }) => ({ id })),
    reference_resolution: state.reference_resolution, reference_megapixels: state.reference_megapixels,
    snapback: !!state.snapback, change_threshold: state.change_threshold, blur: state.blur,
    feather: state.feather, shade_match: !!state.shade_match,
    inpaint: !!state.inpaint, denoise: state.denoise,
    mask: edit && operation === 'edit' && state.mask && (state.inpaint || state.snapback) ? { id: state.mask.id } : null,
    operation,
    ...(operation === 'extend' ? extendMargins(state, state.references[0])
      : Object.fromEntries(EXTEND_SIDES.map((side) => [side, 0]))),
    anchor: state.anchor, remix_strength: state.remix_strength,
  };
}
