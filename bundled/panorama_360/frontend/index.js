// 🌐 360° Panorama — the plugin's frontend descriptor. Plain JS: node tests
// import it, and every screen is a lazy import.
import { GUIDE } from './guide.js'
import { HELP } from './help.js'
import { modelRows, setupRows } from './lib/readiness.js'

export default {
  id: 'panorama_360',
  nav: [{ to: '/panorama-360', label: '🌐 360° Panorama' }],
  routes: [{ path: '/panorama-360', page: () => import('./panels/PanoramaPage.jsx') }],
  slots: {
    // A picture becomes the first photo of a panorama; a panorama opens to look around in.
    'lightbox.action': [{ id: 'panorama-360', panels: { gallery: () => import('./panels/GalleryPanoramaAction.jsx') } }],
    'setup.step': [{ id: 'panorama-360', rows: setupRows, catalog: modelRows }],
  },
  hosts: [],
  paritySkip: [
    { slot: 'lightbox.action', surface: 'dataset',
      reason: 'A dataset holds what a LoRA learns from. A panorama is a finished picture of a place, and its home is the Gallery.' },
    { slot: 'lightbox.action', surface: 'bank',
      reason: 'The Bank sorts photos before they join a dataset. A photo on disk is added on the panorama page itself.' },
  ],
  guide: GUIDE,
  help: HELP,
  whatsNew: [{ id: '2026-12-24-panorama-360-gallery-gif', date: '2026-12-24', title: 'Find your 360° panoramas in the Gallery, and save one as a GIF',
    blurb: 'With an up-to-date LDS, each finished panorama is now in the Gallery; those you already made join it after the next start. '
      + 'Under a Gallery picture, 360° Panorama makes it the first photo of a new one. On the panorama page, Download GIF saves one full turn, in a loop.',
    to: '/panorama-360' }],
}
