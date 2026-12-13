import { useRef, useState } from 'react';
import { droppedImages, isImageTransfer } from './imageDrop';

export default function useImageDrop(onFiles, { disabled = false, maxFiles = 16, maxBytes } = {}) {
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef(false);
  const dropProps = {
    onDragOver(event) {
      if (!isImageTransfer(event.dataTransfer)) return;
      event.preventDefault(); event.stopPropagation();
      event.dataTransfer.dropEffect = disabled || pending.current ? 'none' : 'copy';
      if (!disabled && !pending.current) setDragging(true);
    },
    onDragLeave(event) {
      if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false);
    },
    async onDrop(event) {
      if (!isImageTransfer(event.dataTransfer)) return;
      event.preventDefault(); event.stopPropagation(); setDragging(false);
      if (disabled || pending.current) return;
      pending.current = true; setLoading(true); setError('');
      try { await onFiles(await droppedImages(event.dataTransfer, { maxFiles, maxBytes })); }
      catch (failure) { setError(failure.message || 'Could not import this image.'); }
      finally { pending.current = false; setLoading(false); }
    },
  };
  return { dropProps, dragging, loading, error };
}
