export const API = '/api/plugins/moback'
export const MODES = { text: 'Text', background: 'Background', keyframe: 'Keyframes' }
export const FINISHED = new Set(['done', 'failed', 'cancelled'])
export const WORK = { queued: 'Queued', running: 'Rendering', stalled: 'Check the LDS queue',
  finishing: 'Saving video', cancel_requested: 'Cancelling', done: 'Ready', failed: 'Failed', cancelled: 'Cancelled' }
export const MEMORY = { auto: 'Auto', low_vram: 'Low VRAM', ultra_low_vram: 'Ultra low VRAM',
  offload_dit: 'Offload DiT', resident: 'Resident' }
export const SCENES = {
  'Blue hour': 'Replace the background with a rooftop overlooking the city at blue hour. Cool sky light outlines the subject, with soft amber highlights from the windows. Keep the original framing and movement.',
  'Daylight': 'Place the subject in a sunlit garden. Warm light comes through the leaves from the left, with soft shadows on the ground. Keep the subject and camera movement consistent.',
  'Soft studio': 'Replace the background with a seamless warm grey studio wall. Light the subject with a large softbox from camera right and a subtle rim light. Preserve the subject and motion.',
}

export function clipSize(source, side) {
  const scale = side ? Math.min(1, side / Math.max(source.width, source.height)) : 1
  return [source.width, source.height].map(n => Math.max(2, 2 * Math.round(n * scale / 2)))
}

export function suggestedFrame(start, count, used) {
  if (!Number.isSafeInteger(start) || !Number.isSafeInteger(count) || start < 0 || count < 1) return null
  const end = start + count - 1
  for (const n of [start, end, Math.floor((start + end) / 2)]) {
    if (!used.includes(n)) return n
  }
  for (let i = 1; i < count && i <= used.length; i++) if (!used.includes(start + i)) return start + i
  return null
}

export function issue(edit, source, limit) {
  if (!source) return 'Choose a video to start.'
  const { start, count, seed, side, mode, refs } = edit
  if (!Number.isInteger(start) || start < 0 || start >= source.frames) return 'Check the first frame.'
  const max = Math.min(limit, source.frames - start)
  if (!Number.isInteger(count) || count < 1 || count > max) return `Select 1–${max} frames.`
  if (!Number.isInteger(seed) || seed < 0 || seed > 4294967295) return 'Choose a seed from 0 to 4,294,967,295.'
  const [w, h] = clipSize(source, side)
  if (Math.min(w, h) < 16 || Math.max(w, h) > 4096 || w * h * count > 320000000) {
    return 'Choose a smaller output size or a shorter section.'
  }
  if (mode !== 'text') {
    if (!refs.length || refs.some(ref => !ref.file)) return 'Add a reference picture.'
    if (new Set(refs.map(ref => ref.frame)).size !== refs.length) return 'Choose a different frame for each picture.'
    if (refs.some(ref => !Number.isInteger(ref.frame) || ref.frame < start || ref.frame >= start + count)) {
      return `Place each reference within frames ${start}–${start + count - 1}.`
    }
  }
  if (!edit.prompt.trim()) return 'Describe the background and light.'
  return ''
}

export function formOf(edit, source) {
  const { refs, ...settings } = edit
  const images = edit.mode === 'text' ? [] : refs
  const form = new FormData()
  form.set('edit', JSON.stringify({ ...settings, token: source.token, anchors: images.map(item => item.frame) }))
  for (const item of images) form.append('ref', item.file, 'reference')
  return form
}

export function derivedForm(job, file) {
  const form = new FormData()
  form.set('file', file, `moback-${job.clip_id}.mp4`)
  form.set('tool', 'moback')
  form.set('label', 'MoBack')
  form.set('detail', `${MODES[job.mode]} · frames ${job.start}–${job.start + job.count - 1} · ${job.width}×${job.height}`)
  // The host limits lineage to 4 KiB after JSON escaping. Full prompts stay in MoBack.
  const { id, mode, start, count, anchors, precision, seed, width, height, audio, memory } = job
  form.set('params', JSON.stringify({ id, mode, start, count, anchors, precision, seed, width, height, audio, memory }))
  return form
}
