/**
 * The Ideogram 4.6 edit mask: paint, on the image being edited, the area to change (the
 * area to inpaint, or the areas the Snapback always keeps edited). It is the ✦ Repair brush (InpaintBrushEditor), with the same
 * selection tools (MaskToolPicker), size, erase and clear controls; the painted canvas leaves as a hard white-on-black PNG
 * at the picture's own size (maskPngFromCanvas), stored like the workspace's images.
 */
import { useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { postForm } from '../../../api/fetchClient';
import { useFocusTrap } from '../../../hooks/useFocusTrap';
import InpaintBrushEditor, { maskPngFromCanvas } from '../../shared/InpaintBrushEditor';
import MaskToolPicker from '../../shared/MaskToolPicker';

/** The painted mask's data: URL as a PNG blob, decoded here without a request. */
function pngBlob(dataUrl) {
  const bytes = Uint8Array.from(atob(dataUrl.split(',')[1] || ''), (c) => c.charCodeAt(0));
  return new Blob([bytes], { type: 'image/png' });
}

export default function IdeogramMaskDialog({ src, onClose, onSaved }) {
  const dialogRef = useRef(null);
  const canvasRef = useRef(null);
  const [brushSize, setBrushSize] = useState(48);
  const [eraser, setEraser] = useState(false);
  const [tool, setTool] = useState('brush');
  const [painted, setPainted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useFocusTrap(dialogRef);

  const save = async () => {
    if (busy) return;
    const mask = maskPngFromCanvas(canvasRef.current);
    if (!mask) { setError('Paint the area to change first.'); return; }
    setBusy(true); setError('');
    try {
      const blob = pngBlob(mask);
      const form = new FormData();
      form.append('image', new File([blob], 'snapback-mask.png', { type: 'image/png' }));
      const saved = await postForm('/api/studio/pictures', form);
      onSaved({ id: saved.id, url: saved.url });
    } catch (e) {
      setError(e?.message || 'Could not save the mask.');
    } finally {
      setBusy(false);
    }
  };

  // Portaled: the Studio's sticky, scrollable aside would clip it and cap its z-index.
  return createPortal(
    <div className="fixed inset-0 z-[9998] flex flex-col bg-black p-3 sm:p-4" role="dialog" aria-modal="true"
      aria-label="Paint the edit mask" ref={dialogRef} onClick={(e) => e.stopPropagation()}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold text-white">Edit mask</span>
        <span className="text-[0.6875rem] text-white/60">
          Paint the area to change. With Inpaint, every pixel outside it stays exactly as it was.
        </span>
        <button type="button" onClick={onClose} disabled={busy} aria-label="Close"
          className="ml-auto h-8 w-8 rounded-full bg-white/10 text-white hover:bg-white/20 disabled:opacity-40">×</button>
      </div>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-[0.6875rem] text-white/70">
        <MaskToolPicker tool={tool} onChange={setTool} disabled={busy} />
        <label className="flex items-center gap-1.5">
          Size
          <input type="range" min="8" max="120" step="2" value={brushSize} disabled={busy} aria-label="Brush size"
            onChange={(e) => setBrushSize(Number(e.target.value))} className="w-24 accent-pink-400" />
        </label>
        <button type="button" aria-pressed={eraser} disabled={busy} onClick={() => setEraser((v) => !v)}
          className={`min-h-8 rounded-lg border px-2.5 py-1 font-semibold disabled:opacity-40 ${eraser
            ? 'border-amber-300/60 bg-amber-500/20 text-amber-100'
            : 'border-white/20 bg-white/10 text-white hover:bg-white/20'}`}>
          ⌫ Erase
        </button>
        <button type="button" disabled={busy || !painted}
          onClick={() => {
            const c = canvasRef.current;
            c?.getContext('2d')?.clearRect(0, 0, c.width, c.height);
            setPainted(false);
          }}
          className="min-h-8 rounded-lg border border-white/20 bg-white/10 px-2.5 py-1 font-semibold text-white hover:bg-white/20 disabled:opacity-40">
          Clear
        </button>
      </div>
      <div className="flex min-h-0 flex-1 items-center justify-center [container-type:size]">
        <InpaintBrushEditor src={src} alt="Image to edit" disabled={busy} eraser={eraser} brushCss={brushSize}
          canvasRef={canvasRef} onDirty={setPainted}
          tool={tool} onToolChange={setTool} onEraserChange={setEraser} onBrushSizeChange={setBrushSize} />
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
        {error && <p role="alert" className="m-0 mr-auto rounded-lg border border-red-400/40 bg-red-500/10 px-3 py-1.5 text-[0.75rem] text-red-200">{error}</p>}
        <button type="button" onClick={onClose} disabled={busy}
          className="rounded-lg border border-white/25 px-4 py-2 text-sm text-white disabled:opacity-40">Cancel</button>
        <button type="button" onClick={save} disabled={busy || !painted}
          className="rounded-lg border border-pink-400/60 bg-pink-500/25 px-5 py-2 text-sm font-semibold text-pink-50 disabled:opacity-40">
          {busy ? 'Saving mask…' : 'Use this mask'}
        </button>
      </div>
    </div>,
    document.body,
  );
}
