import { useEffect, useState } from 'react';
import { PROMPT_SOURCE_NOTES, carriesImage, fetchImagePrompt, readImageDrop } from './promptFromImage';

// Drop an image on a Studio prompt field: the prompt that made it replaces the text at once, and
// the note beside the label offers Undo for the replaced text instead of a confirmation dialog.
// Plain text dragged onto the field keeps the textarea's own behaviour. `fieldProps` go on the
// textarea; the drop stops there, so a drop zone around the field never sees it as well.
export default function usePromptImageDrop(value, onChange) {
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null); // { text, previous? }
  useEffect(() => {
    if (!note) return undefined;
    const timer = setTimeout(() => setNote(null), note.previous === undefined ? 6000 : 15000);
    return () => clearTimeout(timer);
  }, [note]);

  const fieldProps = {
    onDragOver(event) {
      if (!carriesImage(event.dataTransfer)) return;
      event.preventDefault();
      event.stopPropagation();
      event.dataTransfer.dropEffect = busy ? 'none' : 'copy';
      setDragging(true);
    },
    onDragLeave() { setDragging(false); },
    async onDrop(event) {
      if (!carriesImage(event.dataTransfer)) return;
      event.preventDefault();
      event.stopPropagation();
      setDragging(false);
      if (busy) return;
      const dropped = readImageDrop(event.dataTransfer);
      const previous = value;
      setBusy(true);
      try {
        const { prompt, source } = await fetchImagePrompt(dropped);
        if (!prompt) {
          setNote({ text: 'No prompt found in this image. Your prompt is unchanged.' });
          return;
        }
        onChange(prompt);
        setNote({
          text: PROMPT_SOURCE_NOTES[source] || PROMPT_SOURCE_NOTES.text,
          previous: prompt === previous ? undefined : previous,
        });
      } catch (error) {
        setNote({ text: error?.message || 'Could not read this image.' });
      } finally {
        setBusy(false);
      }
    },
  };
  const undo = note && note.previous !== undefined
    ? () => { onChange(note.previous); setNote(null); }
    : null;
  return { fieldProps, dragging, busy, note, undo };
}

// The status beside the prompt label: what a drop is doing, then what it did.
export function PromptDropNote({ drop }) {
  const text = drop.dragging ? 'Drop to use the prompt that made this image.'
    : drop.busy ? 'Reading the image…' : drop.note?.text;
  if (!text) return null;
  return (
    <span role="status" className="flex items-center gap-1.5 text-content-muted text-[0.625rem] normal-case">
      {text}
      {!drop.dragging && !drop.busy && drop.undo && (
        <button type="button" onClick={drop.undo}
          className="px-1.5 py-0.5 rounded border border-border bg-surface text-content-subtle hover:text-content">
          Undo
        </button>
      )}
    </span>
  );
}
