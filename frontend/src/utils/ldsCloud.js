// Pure helpers of LDS Cloud (pages/LdsCloudPage.jsx): plain JS so node --test imports them.

export const BASE = '/api/lds-cloud'   // the core routes; /key saves the vast.ai key as VAST_API_KEY
// LDS Cloud's referral mention, the maintainer's pending decision. The app's one mention is the
// disclosure under "Create my vast.ai account", shown only when this is on (then also list the page
// in vastReferral.test.js SIGNUP_SURFACES). The docs' one mention is the referral sentence on its
// own line in docs/guide/vast.md: keep it with the mention, delete it without.
export const SIGNUP_DISCLOSURE = false
export const LOW_CREDIT = 2            // dollars: below this, renting would stop almost at once
export const FAST_POLL_MS = 10_000     // while the machine starts and installs LDS
export const SLOW_POLL_MS = 60_000

// The walkthrough: 1 what you get, 2 your vast.ai account, 3 connect LDS, 4 choose a machine, 5 your machine.
export function currentStep({ introSeen = false, accountSeen = false, status = null } = {}) {
  const machine = status?.machine
  if (machine && machine.phase !== 'gone') return 5
  if (status?.key && status?.account?.connected) return 4
  if (!introSeen) return 1
  if (status?.key || accountSeen) return 3
  return 2
}

export const PHASES = {
  starting: { title: 'Starting the machine', text: 'vast.ai is preparing the machine and downloading its system. This takes a few minutes.', busy: true },
  installing: { title: 'Installing LDS', text: 'LDS is installing itself on the machine. About 5 minutes the first time.', busy: true },
  ready: { title: 'Ready', text: 'LDS is running on your rented GPU.', busy: false },
  stopping: { title: 'Stopping', text: 'vast.ai is stopping the machine.', busy: true },
  stopped: { title: 'Stopped', text: 'The machine keeps your files and costs only its disk. Start it again when you need it.', busy: false },
  failed: { title: 'The machine did not start', text: 'vast.ai could not start it. Destroy it, then rent another one.', busy: false },
  gone: { title: 'The machine no longer exists', text: 'It was destroyed from the vast.ai console. Rent another one when you need it.', busy: false },
}

export function phaseInfo(phase) {
  return PHASES[phase] || PHASES.starting
}

// 0.508 -> "$0.51", 12.345 -> "$12.35", null -> "".
export function formatDollars(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return ''
  if (value > 0 && value < 0.01) return 'under $0.01'
  return `$${value.toFixed(2)}`
}

// 4 320 s -> "1 h 12", 720 s -> "12 min", 40 s -> "under a minute".
export function formatDuration(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0))
  if (s < 60) return 'under a minute'
  const minutes = Math.floor(s / 60)
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `${hours} h ${String(rest).padStart(2, '0')}` : `${hours} h`
}

// One line per offer: what it is, where, and what a first session costs.
export function offerLine(offer, hours = 2) {
  if (!offer) return ''
  const where = offer.where ? ` · ${offer.where}` : ''
  return `${offer.gpu}${where} · ${formatDollars(offer.per_hour)} per hour · about ${formatDollars(offer.estimate)} for ${hours} hours with the first downloads`
}

export function pollDelay(machine) {
  return machine && phaseInfo(machine.phase).busy ? FAST_POLL_MS : SLOW_POLL_MS
}
