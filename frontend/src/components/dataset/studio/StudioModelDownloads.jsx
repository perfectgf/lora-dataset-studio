import { useState } from 'react';
import { apiFetch } from '../../../api/fetchClient';
import InstallRunner from '../../setup/InstallRunner';
import { fmtSize } from '../../setup/fmtSize';
import { HelpBadge } from '../../../help/HelpMode';
import ComfyNodeRepair from '../../setup/ComfyNodeRepair';
import StudioComfyNotice, { useStudioComfyCheck } from '../../setup/StudioComfyNotice';
import { studioModelSettingsLink } from '../../../utils/studioFamilySettings';

/** Use only repairs the resolver says can satisfy the selected files. */
export default function StudioModelDownloads({ readiness, onRefresh }) {
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState('');
  const downloads = readiness?.downloads || [];
  const nodes = readiness?.missing_nodes || [];
  const warnings = readiness?.pin_warnings || [];
  const check = useStudioComfyCheck(downloads.length > 0);
  if (!downloads.length && !nodes.length && !warnings.length && !check.offline) return null;

  const refresh = async () => {
    setChecking(true);
    setError('');
    try {
      await check.recheck();
      // Invalidate discovery before reloading the run: an installed base has a
      // loader-relative subfolder, unlike its missing-file placeholder.
      await apiFetch('/api/comfy/trained-image-models?force=1');
      await onRefresh?.();
    } catch (e) {
      setError(e.message || 'Could not check the downloaded models. Try checking again.');
    } finally {
      setChecking(false);
    }
  };

  return (
    <>
    <StudioComfyNotice {...check} />
    {warnings.length > 0 && <div role="alert" className="space-y-1 break-words text-xs text-amber-300">
      {warnings.map((item) => <p key={item.slot}>{item.message}</p>)}
      {studioModelSettingsLink(readiness.family) && (
        <a className="underline" href={studioModelSettingsLink(readiness.family)}>Check model settings</a>
      )}
    </div>}
    {nodes.length > 0 && <ComfyNodeRepair nodes={nodes} nodePacks={readiness.node_packs} onRefresh={onRefresh} />}
    {downloads.length > 0 && <section aria-label="Download missing models"
      className="min-w-0 space-y-3 rounded-lg border border-amber-400/40 bg-amber-400/5 p-3">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold text-content">Prepare {readiness.label} for generation<HelpBadge topic="studio_models" /></h3>
        <p className="text-xs text-content-muted">
          {check.needsFolder
            ? 'LDS could not verify these files locally. Check the folder before downloading another copy.'
            : 'Each model family needs its own files. LDS checks each download and keeps your prompt and checkpoint selection.'}
        </p>
      </div>
      {downloads.map((item) => (
        <div key={item.action} className="min-w-0 space-y-1.5 border-t border-border pt-2">
          <p className="text-xs font-medium text-content">
            {item.label}{item.size_bytes > 0 ? ` · ${fmtSize(item.size_bytes)}` : ''}
          </p>
          <p className="break-all text-[0.6875rem] text-content-muted">{item.filename}</p>
          <InstallRunner action={item.action} disabled={check.needsFolder}
            buttonLabel={`${item.repair ? 'Repair' : 'Download'} ${item.label}`}
            onDone={refresh} />
          {item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer"
            className="inline-block text-xs text-content-muted underline">Model details and license</a>}
        </div>
      ))}
    </section>}
    {(downloads.length > 0 || check.offline || warnings.length > 0) && <>
      <button type="button" onClick={refresh} disabled={checking}
        className="min-h-10 rounded-md border border-border px-2.5 py-1.5 text-xs text-content disabled:opacity-50">
        {checking ? 'Checking…' : check.offline || check.needsFolder ? 'Check ComfyUI and models again' : 'Check installed files again'}
      </button>
      {error && <p role="alert" className="text-xs text-red-400">{error}</p>}
    </>}
    </>
  );
}
