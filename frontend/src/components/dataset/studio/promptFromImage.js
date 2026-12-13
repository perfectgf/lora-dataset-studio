// Drop an image on the Studio prompt: ask the server (/api/studio/image-prompt) for the prompt
// that made it. It answers from LDS's own records, ComfyUI, A1111/Forge or a plain prompt chunk,
// all read on this machine. Extension spelled out: `node --test` imports this module directly.
import { postForm, postJson } from '../../../api/fetchClient.js';

// A Studio picture dragged from this page carries its own URL (the tile's thumbnail or image).
const LDS_IMAGE_PATH = /^\/api\/dataset\/(\d+)\/(?:img|thumb)\/([^/]+)$/;

export const PROMPT_SOURCE_NOTES = {
  lds: 'Prompt of this LDS image.',
  comfyui: 'Prompt read from the ComfyUI metadata.',
  a1111: 'Prompt read from the A1111 / Forge metadata.',
  text: 'Prompt read from the image metadata.',
};

/** True when a drag may carry a picture: files from disk, or a dragged image or link. */
export function carriesImage(transfer) {
  const types = Array.from(transfer?.types || []);
  return types.includes('Files') || types.includes('text/uri-list');
}

/** `{ datasetId, filename }` for an image URL of this LDS instance, otherwise null. */
export function ldsImageRef(uriList, origin = globalThis.location?.origin) {
  const link = String(uriList || '').split(/\r?\n/).map((line) => line.trim())
    .find((line) => line && !line.startsWith('#'));
  if (!link || !origin) return null;
  try {
    const url = new URL(link, origin);
    const match = url.origin === origin && LDS_IMAGE_PATH.exec(url.pathname);
    return match ? { datasetId: Number(match[1]), filename: decodeURIComponent(match[2]) } : null;
  } catch {
    return null;
  }
}

/** What the drop carries. Read it during the drop event: browsers lock the data afterwards. */
export function readImageDrop(transfer) {
  const ref = ldsImageRef(transfer?.getData?.('text/uri-list'));
  const file = Array.from(transfer?.files || [])[0] || null;
  return { ref, file };
}

/** `{ prompt, source }` of the dropped picture; prompt is null when it carries none. */
export async function fetchImagePrompt({ ref, file }) {
  if (ref) {
    return postJson('/api/studio/image-prompt', { dataset_id: ref.datasetId, filename: ref.filename });
  }
  if (file) {
    const form = new FormData();
    form.append('image', file);
    return postForm('/api/studio/image-prompt', form);
  }
  throw new Error('Drop an image file, or a picture from this LDS page.');
}
