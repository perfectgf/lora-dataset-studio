// Pure helpers of LDS Cloud (pages/LdsCloudPage.jsx): plain JS so node --test imports them.

export const BASE = '/api/lds-cloud'   // the core routes; /key saves the vast.ai key as VAST_API_KEY
// The disclosure under "Create my vast.ai account" stays off. Turning it on also lists this page in
// vastReferral.test.js SIGNUP_SURFACES. The docs' one mention is the referral sentence on its own
// line in docs/guide/vast.md.
export const SIGNUP_DISCLOSURE = false
export const LOW_CREDIT = 2            // dollars: below this, renting would stop almost at once
export const FAST_POLL_MS = 10_000     // while the machine starts and installs LDS
export const SLOW_POLL_MS = 60_000
export const MOVING_POLL_MS = 1_500    // while files move between the machine and this computer: read here only
export const STUCK_SECONDS = 25 * 60   // an installation takes about 5 minutes: past this, it needs the person
const RENTAL_SOON = 48 * 3600          // seconds before the end of the rental that call for a warning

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
  restarting: { title: 'LDS is starting again', text: 'After a start, an update or a new plugin, LDS takes a minute or two to answer again. Your files are on the machine.', busy: true },
  stopping: { title: 'Stopping', text: 'vast.ai is stopping the machine.', busy: true },
  stopped: { title: 'Stopped', text: 'The machine keeps your files and costs only its disk. Start it again when you need it: if its GPU was rented to someone else, it starts once that GPU is free.', busy: false },
  waiting: { title: 'Waiting for its GPU', text: 'Someone else rents its GPU, or its host is offline. Your files are still on the machine, and it starts by itself once it can. Stop cancels the wait.', busy: false },
  failed: { title: 'The machine did not start', text: 'vast.ai could not start it. Destroy it, then rent another one.', busy: false },
  unreachable: { title: 'No news from the machine', text: 'LDS could not read its state from vast.ai. The rental goes on meanwhile, and stays billed.', busy: true },
  gone: { title: 'The machine no longer exists', text: 'It was destroyed from the vast.ai console, or vast.ai removed it: the rental ended or the credit ran out. Rent another one when you need it.', busy: false },
}
// A machine that already ran LDS holds the person's work: nothing here sends them to Destroy.
const FAILED_WITH_WORK = { ...PHASES.failed,
  text: 'vast.ai reports an error. Your files are still on the machine: start it again in a few minutes, or look at it in the vast.ai console.' }

export function phaseInfo(phase, used = false) {
  if (phase === 'failed' && used) return FAILED_WITH_WORK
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

// What the rented machine costs now: by the hour while it runs, its disk by the day once it is stopped.
export function machinePrice(machine) {
  if (['stopping', 'stopped', 'waiting'].includes(machine?.phase) && machine.stopped_per_day) {
    return `${formatDollars(machine.stopped_per_day)} a day while stopped`
  }
  return machine?.per_hour ? `${formatDollars(machine.per_hour)} per hour` : ''
}

// Said once, when the chosen machine was gone and LDS rented the next one like it.
export function anotherMachineLine(machine) {
  const where = machine?.where ? ` in ${machine.where}` : ''
  const price = machine?.per_hour ? ` at ${formatDollars(machine.per_hour)} per hour` : ''
  return `Someone else took that machine first. LDS rented another ${machine?.gpu || 'one'}${where}${price}.`
}

// The date the host set for the end of the rental. Past it the machine does not start again, and
// vast.ai can delete it with its files. null when vast.ai gives none.
export function rentalEnd(endsAt, now = Date.now() / 1000) {
  if (typeof endsAt !== 'number' || !Number.isFinite(endsAt)) return null
  return { date: new Date(endsAt * 1000).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' }),
    left: formatDuration(endsAt - now), soon: endsAt - now < RENTAL_SOON, over: endsAt <= now }
}

// One line per offer: what it is, where, its disk, what a first session costs, until when it is offered.
export function offerLine(offer, hours = 2) {
  if (!offer) return ''
  const where = offer.where ? ` · ${offer.where}` : ''
  const disk = offer.disk_gb ? ` with a ${offer.disk_gb} GB disk` : ''
  const end = rentalEnd(offer.ends_at)
  return `${offer.gpu}${where} · ${formatDollars(offer.per_hour)} per hour${disk} · about ${formatDollars(offer.estimate)} for ${hours} hours with the first downloads${end ? ` · available until ${end.date}` : ''}`
}

// The most LDS rents the chosen machine for, when its price moved since the list (vast.PRICE_SLACK).
export function priceCap(perHour, slack = 0.05) {
  return Math.round(perHour * (1 + slack) * 1000) / 1000
}

// Whether this Stop or Destroy is still under way.
export function isLeaving(job) {
  return ['saving', 'stopping', 'destroying'].includes(job?.state)
}

// The Stop or Destroy of this machine that is under way or did not end, with its name: LDS runs one at a time.
export function leaveJob(sync) {
  const jobs = ['destroy', 'stop'].filter(action => sync?.[action]?.state && sync[action].state !== 'done')
  const action = jobs.find(name => isLeaving(sync[name])) || jobs[0]
  return action ? { ...sync[action], action } : null
}

// Fast while the machine starts, while LDS prepares it from the cloud profile, brings the saved work back, or saves
// it before Stop or Destroy.
export function pollDelay(machine, sync = null) {
  if ([sync?.prepare, sync?.return].some(job => job?.state === 'running') || isLeaving(leaveJob(sync))) return FAST_POLL_MS
  return machine && phaseInfo(machine.phase).busy ? FAST_POLL_MS : SLOW_POLL_MS
}

// Whether files move between the machine and this computer right now, or are about to.
export function isMoving(sync, machine = null) {
  if (['prepare', 'return', 'datasets', 'bring', 'backup'].some(name => sync?.[name]?.state === 'running')) return true
  return machine?.phase === 'ready' && sync?.datasets?.state !== 'paused' && (sync?.waiting || []).some(item => !item.error)
}

// 1 234 567 890 -> "1.2 GB", 56 075 028 -> "56 MB", null -> "".
export function formatBytes(value) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return ''
  if (value >= 1e9) return `${(value / 1e9).toFixed(1)} GB`
  if (value >= 1e6) return `${Math.round(value / 1e6)} MB`
  return `${Math.max(1, Math.round(value / 1e3))} kB`
}

// What an item of the cloud profile is called: a Setup action by the name Setup gives it, never by its id alone.
export function profileLabel(item, setupLabel = (action) => action) {
  if (item.kind !== 'setup') return item.label || item.key
  const action = item.action || item.key
  const named = setupLabel(action)
  return named && named !== action ? named : item.label || action
}

// The line under each item of "Your cloud profile": what it is, its size, its time.
export function profileDetail(item, now = Date.now() / 1000) {
  const kind = { setup: 'Setup', plugins: item.members ? 'Members plugin' : 'Plugin',
    models: item.model_kind === 'checkpoint' ? 'Checkpoint' : 'LoRA' }[item.kind]
  const size = formatBytes(item.bytes)
  const saved = item.kind === 'backup' && item.at ? `saved ${formatDuration(now - item.at)} ago` : ''
  const time = !item.seconds ? '' : item.seconds < 60 ? 'under a minute' : `about ${formatDuration(item.seconds)}`
  return [kind, item.detail, size, saved, time].filter(Boolean).join(' · ')
}

export function percent(done, total) {
  return total ? ` (${Math.min(100, Math.floor(((done || 0) * 100) / total))}%)` : ''
}

// One of the steps that run now, or that failed: "Installing Krea 2 VAE", "Bringing your work back (40%)".
export function stepLine(step, setupLabel = (action) => action) {
  const named = step.kind === 'setup' ? setupLabel(step.key) : step.key
  return (step.kind === 'setup' && named !== step.key ? `Installing ${named}` : step.label) + percent(step.done, step.total)
}

// "Preparing your machine: 7 of 12 done", or its outcome.
export function prepareLine(prepare) {
  if (!prepare) return ''
  if (prepare.state === 'running') return `Preparing your machine${prepare.total ? `: ${prepare.done} of ${prepare.total} done` : ''}`
  if (prepare.state === 'paused') return prepare.message || ''
  if (prepare.state === 'done' && prepare.total) {
    const failed = prepare.failed?.length || 0
    return failed ? `Your machine is prepared: ${prepare.total - failed} of ${prepare.total} items put back.`
      : `Your machine is prepared: ${prepare.total} ${prepare.total === 1 ? 'item' : 'items'} put back.`
  }
  return ''
}

// The larger saved files, which go on coming back while the person already works on the machine.
export function returnLine(back) {
  if (back?.state === 'running') {
    return `Your larger files are still coming back${back.total ? `: ${formatBytes(back.done)} of ${formatBytes(back.total)}` : ''}. You can already work.`
  }
  if (back?.state === 'paused' || back?.state === 'failed') return back.message || ''
  if (back?.state !== 'done') return ''
  const lost = back.lost || 0
  return lost ? `Your saved files are back, except ${lost} that this computer could not read.` : 'All your saved files are back.'
}

export const plural = (number, noun) => `${number} ${noun}${number === 1 ? '' : 's'}`

// The line under a dataset or a LoRA of the saved work, or under a dataset of this computer.
export function datasetDetail(item, now = Date.now() / 1000) {
  return [plural(item.images || 0, 'image'), item.bytes ? formatBytes(item.bytes) : '', item.runs ? plural(item.runs, 'training run') : '',
    item.loras ? plural(item.loras, 'LoRA') : '', item.sent_at ? `sent ${formatDuration(now - item.sent_at)} ago` : '',
    item.here ? `you have it here as "${item.here}"` : ''].filter(Boolean).join(' · ')
}

export function loraDetail(item) {
  return [formatBytes(item.bytes), item.root === 'output' ? 'last save of a training that was not put in ComfyUI there' : '',
    item.here ? 'in your ComfyUI' : ''].filter(Boolean).join(' · ')
}

// A dataset on its way to the machine: `job` is the transfer that runs (sync.datasets).
export function waitingLine(item, job, ready) {
  if (item.error) return item.error
  if (job?.state === 'running' && job.id === item.id) return `sending to the machine${percent(job.done, job.total)}`
  return job?.state === 'paused' && ready ? job.message : ready ? 'goes next' : 'goes to your machine as soon as it is ready'
}
