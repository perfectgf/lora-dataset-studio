import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Images, X } from 'lucide-react';
import { postJson } from '../../api/fetchClient';
import { useFocusTrap } from '../../hooks/useFocusTrap';
import NearDuplicatePairs from './NearDuplicatePairs';

export default function SimilarImagesButton({ datasetId, images, onStatus, locked }) {
  const ready = images.filter(({ status }) => status === 'pending' || status === 'keep');
  const [request, setRequest] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(null);
  const dialog = useRef(null);
  useFocusTrap(dialog, !!request);

  // Capture all filtered pages at the click. Polling a running generation must
  // neither restart the comparison nor replace the pairs under the user's hand.
  const scan = (after = null) => {
    setReport(null);
    setError('');
    setRequest({ ids: after ? request.ids : ready.map((image) => image.id), after });
  };
  useEffect(() => {
    if (!request) return;
    const controller = new AbortController();
    const { signal } = controller;
    postJson(`/api/dataset/${datasetId}/similar-images`, request, { signal })
      .then((result) => {
        if (!signal.aborted) setReport(result);
      })
      .catch((err) => {
        if (!signal.aborted) setError(err.message || 'Could not compare images.');
      });
    const escape = (event) => { if (event.key === 'Escape') setRequest(null); };
    window.addEventListener('keydown', escape);
    return () => {
      controller.abort();
      window.removeEventListener('keydown', escape);
    };
  }, [datasetId, request]);

  const loading = !report && !error;
  return (
    <>
      <button type="button" onClick={() => scan()} disabled={ready.length < 2 || saving !== null} aria-haspopup="dialog"
        title={ready.length < 2 ? 'At least two finished images are needed' : 'Compare kept and undecided images across all filtered pages'}
        className="inline-flex items-center justify-center gap-2 min-h-11 sm:self-start rounded-lg border border-border bg-surface px-3 py-2 text-sm font-semibold text-content hover:bg-surface-raised disabled:opacity-50">
        <Images aria-hidden="true" className="h-4 w-4" />
        Find similar images ({ready.length})
      </button>
      {request && createPortal(
        <div className="fixed inset-0 z-[9992] flex items-center justify-center bg-black/80 p-3"
          onClick={(event) => { if (event.target === event.currentTarget) setRequest(null); }}>
          <div ref={dialog} role="dialog" aria-modal="true" aria-label="Similar images"
            className="flex max-h-[90dvh] w-full max-w-lg flex-col gap-3 rounded-xl border border-border bg-app p-3 shadow-xl sm:p-4">
            <header className="flex items-center justify-between gap-2">
              <h2 className="m-0 text-base font-semibold text-content">Similar images</h2>
              <button type="button" onClick={() => setRequest(null)} aria-label="Close"
                className="grid h-10 w-10 place-items-center rounded-lg text-content-muted hover:bg-surface">
                <X aria-hidden="true" className="h-5 w-5" />
              </button>
            </header>
            <div className="flex flex-col gap-2 overflow-y-auto overscroll-contain text-sm text-content-muted">
              {loading && <p role="status">{request.after ? 'Checking for more pairs…' : `Comparing ${request.ids.length} images…`}</p>}
              {error && <p role="alert" className="text-red-300">{error}</p>}
              {report && (
                <>
                  <p role="status">
                    Checked {report.checked} kept and undecided images across all filtered pages.
                    {report.skipped > 0 && ` Skipped ${report.skipped} unreadable file(s).`}
                  </p>
                  {report.dup_pairs.length === 0 ? (
                    <p className="text-content">{request.after ? 'No more pairs to review.'
                      : report.checked < 2 ? 'At least two readable images are needed.' : 'No near-duplicates found.'}</p>
                  ) : (
                    <>
                      <p className="text-xs">{locked
                        ? 'You can compare images now. Wait for the current pass to finish before rejecting.'
                        : 'Rejecting an image keeps its file. You can change your decision in Rejected.'}</p>
                      <NearDuplicatePairs pairs={report.dup_pairs} datasetId={datasetId}
                        images={ready} onStatus={onStatus} locked={locked} saving={saving} setSaving={setSaving} />
                    </>
                  )}
                </>
              )}
            </div>
            <footer className="flex flex-wrap items-center justify-between gap-2">
              <button type="button" onClick={() => scan()} disabled={loading || saving !== null || ready.length < 2}
                className="min-h-11 px-3 rounded-lg bg-surface text-content text-sm disabled:opacity-50">
                Check again ({ready.length})
              </button>
              {report?.next_after && (
                <button type="button" onClick={() => scan(report.next_after)} disabled={saving !== null}
                  className="min-h-11 px-2 rounded-lg bg-surface text-content text-sm disabled:opacity-50">
                  Next pairs
                </button>
              )}
              <button type="button" onClick={() => setRequest(null)}
                className="min-h-11 px-4 rounded-lg bg-gradient-primary text-gray-950 font-semibold text-sm">
                Done
              </button>
            </footer>
          </div>
        </div>, document.body)}
    </>
  );
}
