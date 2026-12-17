import { action } from '@lds/plugin-sdk/help'
import { CHAPTER, GUIDE } from './guide.js'

const STUDIO = '/studio?lane=moback'
const CLIP = 'video.clip.action'
const actions = [{ id: 'moback', panel: () => import('./ClipAction.jsx') }]
const slots = {
  'studio.tab': [{ id: 'moback', label: 'MoBack', icon: 'clapperboard', panel: () => import('./Studio.jsx') }],
  'setup.card': [{ id: 'moback', panel: () => import('./Setup.jsx') }],
  'setup.step': [{ id: 'moback', rows: caps => [{
    label: 'MoBack', what: 'Replace video backgrounds and match the lighting locally',
    ok: caps?.moback?.ok === true,
  }] }],
}

// The clip host can register after us, disappear or change edition while the Studio tab stays available.
Object.defineProperty(slots, CLIP, { get() {
  const hosted = globalThis.window?.lds?.plugins?.()?.some(plugin => plugin?.hosts?.includes(CLIP))
  return hosted ? actions : undefined
} })

export default {
  id: 'moback', nav: [], routes: [], hosts: [], paritySkip: [], slots,
  guide: GUIDE,
  help: [
    action('moback.edit', 'Change the background of a video',
      ['video', 'moback', 'relight', 'background', 'keyframes', 'reference'], STUDIO, CHAPTER, 'edit'),
    action('moback.setup', 'Prepare MoBack-Turbo',
      ['moback', 'comfyui', 'fp8', 'bf16', 'vram', 'install'], STUDIO, CHAPTER, 'setup'),
  ],
}
