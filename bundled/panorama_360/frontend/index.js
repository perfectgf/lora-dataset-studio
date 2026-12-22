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
    'setup.step': [{ id: 'panorama-360', rows: setupRows, catalog: modelRows }],
  },
  hosts: [],
  paritySkip: [],
  guide: GUIDE,
  help: HELP,
}
