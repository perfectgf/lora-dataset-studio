import { fmtSize } from '../../components/setup/fmtSize.js'

// What removing a plugin may also delete: the model files its preparation
// downloaded into ComfyUI that no other installed plugin and no Setup action
// uses (GET /api/plugins/<id>/downloads). On a rented machine's fixed disk they
// are the space a removal is meant to give back.

/** The question asked after the removal is confirmed, or null when there is nothing to delete. */
export function downloadsQuestion(name, report) {
  const files = Array.isArray(report?.files) ? report.files : []
  if (!files.length) return null
  const lines = [
    `Also delete the ${files.length} model file${files.length > 1 ? 's' : ''} (${fmtSize(report.bytes || 0)}) `
      + `that preparing ${name} downloaded? No other installed plugin and no Setup action uses `
      + `${files.length > 1 ? 'them' : 'it'}. Preparing ${name} again downloads ${files.length > 1 ? 'them' : 'it'} again.`,
    '',
    ...files.map((file) => `• ${file.path} (${fmtSize(file.bytes || 0)})`),
  ]
  const kept = Array.isArray(report.kept) ? report.kept : []
  if (kept.length) {
    lines.push('', 'Kept, because something else uses them:',
      ...kept.map((file) => `• ${file.path} (${(file.used_by || []).join(', ')})`))
  }
  const unchecked = Array.isArray(report.unchecked) ? report.unchecked : []
  if (unchecked.length) {
    lines.push('', `Not checked, because ${unchecked.length > 1 ? 'they are' : 'it is'} not running: `
      + `${unchecked.join(', ')}. If one of them uses a file above, it downloads it again when prepared.`)
  }
  return lines.join('\n')
}

/** The toast after a removal that deleted files, or null. */
export function downloadsResult(result) {
  if (!result) return null
  const deleted = Array.isArray(result.deleted) ? result.deleted : []
  const failed = Array.isArray(result.failed) ? result.failed : []
  if (!deleted.length && !failed.length) return null
  const text = [
    deleted.length ? `Deleted ${deleted.length} model file${deleted.length > 1 ? 's' : ''} (${fmtSize(result.bytes || 0)}).` : '',
    failed.length ? `Could not delete ${failed.map((file) => file.path).join(', ')}: another program, ComfyUI for instance, may be using ${failed.length > 1 ? 'them' : 'it'}.` : '',
  ].filter(Boolean).join(' ')
  return { text, failed: failed.length > 0 }
}
