/** Interactive pre-training preflight. Keeps the aggregate warning message but
 * drills into WHICH captions leak identity (editable in place, saves on blur)
 * and WHICH kept images are near-duplicates (reject one per pair) — so the
 * offenders get fixed right at the confirm, not hunted down in the grid after.
 * Replaces the old blocking window.confirm: onResolve(true) = start anyway,
 * onResolve(false) = cancel. */
import { useEffect, useState } from 'react';
import NearDuplicatePairs from './NearDuplicatePairs';

export default function PreflightModal({ report, datasetId, ds, onResolve }) {
  const { warnings = [], leak_images: leaks = [], dup_pairs: dups = [],
          lane = 'local' } = report || {};
  // A cloud run is about to spend money on a rented pod: say so, and say that the
  // list is about the DATASET (the machine-specific rows — GPU memory, torch build
  // — are dropped server-side for this lane; they describe a GPU that won't run it).
  const inCloud = lane === 'cloud';
  const [saving, setSaving] = useState(null);
  const imgUrl = (fn) => `/api/dataset/${datasetId}/img/${encodeURIComponent(fn)}`;

  // Escape cancels, like dismissing a native confirm.
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onResolve(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onResolve]);

  return (
    <div role="dialog" aria-modal="true"
      aria-label={inCloud ? 'Before training in the cloud' : 'Before training'}
      /* z-[9992], one notch above the 9990 modals: ▶ Continue now stays OPEN
         while its request is in flight, and this report is the question raised
         on top of it. At the same layer the continue dialog won (it portals to
         document.body, so it comes last in the DOM) and this modal — whose
         promise the launch is awaiting — was invisible. */
      className="fixed inset-0 z-[9992] bg-black/80 flex items-center justify-center p-3"
      onClick={(e) => { if (e.target === e.currentTarget) onResolve(false); }}>
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl border border-amber-400/40 bg-app p-4 flex flex-col gap-3">
        <div className="flex items-start gap-2">
          <span className="text-amber-300 font-semibold text-sm">
            <span aria-hidden>⚠️</span> Before training{inCloud ? ' in the cloud' : ''}
          </span>
          <button type="button" onClick={() => onResolve(false)}
            className="ml-auto text-content-subtle hover:text-content shrink-0" aria-label="Cancel">✕</button>
        </div>
        {inCloud && (
          <p className="m-0 text-content-subtle text-[0.75rem]">
            This run is billed per hour on a rented GPU — these are dataset issues that
            would ship with it. Checks about this computer&apos;s GPU are skipped: it
            won&apos;t run the job.
          </p>
        )}

        {/* Summary — the aggregate message, kept verbatim. */}
        {warnings.length > 0 && (
          <ul className="m-0 pl-4 flex flex-col gap-1 text-content-muted text-[0.8125rem] list-disc">
            {warnings.map((w, i) => <li key={i}>{w}</li>)}
          </ul>
        )}

        {/* WHICH captions leak — edit in place (saves when you click away). */}
        {leaks.length > 0 && (
          <div className="rounded-lg border border-amber-400/30 bg-amber-500/5 p-2.5 flex flex-col gap-2">
            <span className="text-amber-300 text-[0.8125rem] font-semibold">
              Captions describing the identity ({leaks.length}) — remove the face / hair words
            </span>
            {leaks.map((li) => (
              <div key={li.id} className="flex gap-2 items-start">
                <img src={imgUrl(li.filename)} alt={`image ${li.id}`} loading="lazy"
                  className="w-14 h-14 rounded object-cover shrink-0 bg-black" />
                <textarea defaultValue={li.caption} rows={2}
                  aria-label={`Caption of image ${li.id}`}
                  onBlur={(e) => { if (e.target.value !== li.caption) ds.setCaption(li.id, e.target.value); }}
                  className="flex-1 bg-app/60 border border-amber-400/30 rounded px-2 py-1 text-[0.6875rem] text-content resize-y" />
              </div>
            ))}
          </div>
        )}

        {/* WHICH pairs are near-duplicate — reject one of each. */}
        {dups.length > 0 && (
          <NearDuplicatePairs pairs={dups} datasetId={datasetId} onStatus={ds.setStatus}
            saving={saving} setSaving={setSaving} />
        )}

        <div className="flex items-center gap-2 pt-1">
          <button type="button" onClick={() => onResolve(false)}
            className="px-3 py-1.5 rounded-lg bg-surface text-content text-sm">Cancel</button>
          <button type="button" onClick={() => onResolve(true)} disabled={saving !== null}
            className="ml-auto px-3 py-1.5 rounded-lg bg-gradient-primary text-gray-950 text-sm font-semibold disabled:opacity-50">
            Start anyway
          </button>
        </div>
      </div>
    </div>
  );
}
