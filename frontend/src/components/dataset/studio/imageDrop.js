// Extension spelled out: `node --test` imports this module directly.
import { fetchWithCsrfRetry } from '../../../api/fetchClient.js';

export const STUDIO_IMAGE_TYPE = 'application/x-lds-image';
const IMAGE_TYPE = /^image\/(png|jpe?g|webp)$/i;

export function isImageTransfer(transfer) {
  return Array.from(transfer?.types || []).some(type =>
    type === 'Files' || type === STUDIO_IMAGE_TYPE || type === 'text/uri-list');
}

export async function droppedImages(transfer, { maxFiles = 16, maxBytes = 25 * 1024 ** 2 } = {}) {
  // Read the drag store synchronously: browsers protect it once the drop handler returns.
  const files = Array.from(transfer.files || []);
  const source = transfer.getData(STUDIO_IMAGE_TYPE) || transfer.getData('text/uri-list');
  if (!files.length && source) {
    const links = source.split(/\r?\n/).filter(line => line.trim() && !line.startsWith('#'));
    if (links.length !== 1) throw new Error('Drop one LDS image at a time.');
    const url = new URL(links[0], window.location.href);
    if (url.origin !== window.location.origin || url.username || url.password
      || !/^\/api\/(?:dataset\/\d+\/(?:img|thumb)\/[^/]+|studio\/pictures\/[a-f0-9]{64})$/.test(url.pathname)) {
      throw new Error('Drop an image file or an image from this LDS instance.');
    }
    url.pathname = url.pathname.replace('/thumb/', '/img/');
    url.search = ''; url.hash = '';
    // The shared client's raw-Response entry: this GET needs the blob and its size header.
    const response = await fetchWithCsrfRetry(url.href, { credentials: 'same-origin', redirect: 'error' });
    if (!response.ok) throw new Error('This image is unavailable. Try importing the saved file.');
    if (Number(response.headers.get('content-length')) > maxBytes) throw new Error('This image is too large to import.');
    const blob = await response.blob();
    files.push(new File([blob], decodeURIComponent(url.pathname.split('/').pop()), { type: blob.type }));
  }
  if (!files.length) throw new Error('Drop a PNG, JPEG or WebP image.');
  if (files.length > maxFiles) throw new Error(`Drop ${maxFiles === 1 ? 'one image' : `up to ${maxFiles} images`} at a time.`);
  for (const file of files) {
    if (!IMAGE_TYPE.test(file.type)) throw new Error('Choose PNG, JPEG or WebP images.');
    if (file.size > maxBytes) throw new Error(`Images must be smaller than ${maxBytes / 1024 ** 2} MB.`);
  }
  return files;
}
