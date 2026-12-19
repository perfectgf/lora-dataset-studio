import { useState } from 'react';
import { datasetThumbUrl } from '../../utils/datasetThumbUrl';

/** One rejection settles every pair containing that image, only after it saves. */
export default function NearDuplicatePairs({ pairs, datasetId, onStatus, images, locked = false, saving, setSaving }) {
  const [rejected, setRejected] = useState(new Set());
  const [failed, setFailed] = useState(null);
  const live = images && new Map(images.map((image) => [image.id, image]));

  const reject = async (id) => {
    setSaving(id);
    setFailed(null);
    try {
      if (await onStatus(id, 'reject')) {
        setRejected((previous) => new Set(previous).add(id));
      } else {
        setFailed(id);
      }
    } finally {
      setSaving(null);
    }
  };

  return (
    <div className="rounded-lg border border-amber-400/30 bg-amber-500/5 p-2.5 flex flex-col gap-2">
      <span className="text-amber-300 text-[0.8125rem] font-semibold">
        Near-duplicate pairs ({pairs.length}) — reject one of each
      </span>
      {pairs.map(({ a, b }) => {
        const resolved = rejected.has(a.id) || rejected.has(b.id);
        const changed = live && [a, b].some((image) => live.get(image.id)?.filename !== image.filename);
        return (
          <div key={`${a.id}-${b.id}`} className="grid grid-cols-2 gap-2 border-t border-border pt-2">
            {[a, b].map((image) => {
              const { id, filename } = image;
              const url = `/api/dataset/${datasetId}/img/${encodeURIComponent(filename)}`;
              const status = live?.get(id)?.status;
              return (
                <div key={id} className="min-w-0 flex flex-col items-center gap-1">
                  <img src={datasetThumbUrl(url)} alt={`Image ${id}`} loading="lazy"
                    className={`w-full h-36 sm:h-44 rounded object-contain bg-black ${rejected.has(id) ? 'grayscale opacity-50' : ''}`} />
                  <span className="text-xs text-content-muted">
                    #{id}{status && !rejected.has(id) && (status === 'keep' ? ' · Kept' : ' · Undecided')}
                  </span>
                  <button type="button" disabled={locked || saving !== null || resolved || changed}
                    onClick={() => reject(id)}
                    className="w-full min-h-10 rounded-lg bg-red-500/15 border border-red-500/40 text-red-300 text-xs font-semibold disabled:opacity-50">
                    {saving === id ? 'Saving…' : rejected.has(id) ? 'Rejected' : 'Reject this'}
                  </button>
                  {failed === id && <span role="alert" className="text-xs text-red-300">Could not save. Try again.</span>}
                </div>
              );
            })}
            {resolved && <span role="status" className="col-span-2 text-center text-emerald-400 text-xs">✓ Resolved</span>}
            {!resolved && changed && <span className="col-span-2 text-center text-content-muted text-xs">Image changed. Check again.</span>}
          </div>
        );
      })}
    </div>
  );
}
