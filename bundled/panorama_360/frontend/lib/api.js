import { apiFetch, del, postForm, postJson } from '@lds/plugin-sdk'

const API = '/api/panorama-360'
export const isRunning = panorama => ['queued', 'running'].includes(panorama?.status)

const at = panorama => `${API}/panoramas/${panorama.id}`
export const viewUrl = panorama => `${at(panorama)}/view`
export const thumbUrl = panorama => `${at(panorama)}/thumb`
export const fileUrl = panorama => `${at(panorama)}/file`
export const gifUrl = panorama => `${at(panorama)}/gif`

export const readStatus = () => apiFetch(`${API}/status`)
export const readPanoramas = () => apiFetch(`${API}/panoramas`).then(data => data.panoramas || [])
export const readPanorama = (panorama, options) => apiFetch(at(panorama), options).then(data => data.panorama)
export const cancelPanorama = panorama => postJson(`${at(panorama)}/cancel`, {}).then(data => data.panorama)
export const removePanorama = panorama => del(at(panorama))
/** Draws the GIF the first time it is asked for: a few seconds. It is then a file like the others. */
export const makeGif = panorama => postJson(gifUrl(panorama), {})

export function createPanorama({ prompt, photos, people, seed }) {
  const form = new FormData()
  form.append('prompt', prompt)
  form.append('people', people ? '1' : '0')
  form.append('seed', seed)
  photos.forEach(file => form.append('photos', file, file.name || 'photo'))
  return postForm(`${API}/panoramas`, form).then(data => data.panorama)
}

export const startInstall = actions => postJson('/api/plugins/panorama_360/preparation', { actions })
export const installStatus = actions => apiFetch(
  `/api/setup/install-all/status?${new URLSearchParams({ actions: actions.join(',') })}`, { background: true })
