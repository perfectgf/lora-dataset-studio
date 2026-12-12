import { useContext, useEffect, useRef, useState } from 'react';
import { apiFetch, postJson } from '../../api/fetchClient';
import { CapabilitiesContext } from '../../context/CapabilitiesContext';

const buttonClass = 'min-h-10 rounded-md border border-border px-3 py-1.5 text-xs text-content hover:bg-surface-raised disabled:opacity-50';
const POLL_MS = 2000;

/** On an LDS Cloud machine the user cannot restart ComfyUI by hand, so LDS does it,
 *  once Setup and ComfyUI's queue are idle. Renders nothing anywhere else. */
export default function ComfyCloudRestart({ onDone }) {
  const caps = useContext(CapabilitiesContext)?.caps;
  const [phase, setPhase] = useState('idle');
  const [message, setMessage] = useState('');
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  if (!caps?.cloud_machine) return null;

  const restart = async () => {
    setPhase('working');
    setMessage('');
    try {
      let state = await postJson('/api/setup/comfyui/restart', {});
      while (alive.current && state.phase !== 'idle') {
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
        state = await apiFetch('/api/setup/comfyui/restart');
      }
      if (!alive.current) return;
      if (state.last?.ok) {
        setPhase('done');
        await onDone?.();
      } else {
        setPhase('error');
        setMessage(state.last?.error || 'ComfyUI did not restart.');
      }
    } catch (e) {
      if (alive.current) { setPhase('error'); setMessage(e.message || 'Could not restart ComfyUI.'); }
    }
  };

  return (
    <div className="space-y-1">
      <button type="button" className={buttonClass} disabled={phase === 'working'} onClick={restart}>
        {phase === 'working' ? 'Restarting ComfyUI…' : 'Restart ComfyUI'}
      </button>
      <p aria-live="polite">
        {phase === 'working' && 'LDS restarts ComfyUI as soon as Setup and its queue are idle, then checks again.'}
        {phase === 'done' && 'ComfyUI restarted.'}
      </p>
      {phase === 'error' && <p role="alert" className="break-words text-red-400">{message}</p>}
    </div>
  );
}
