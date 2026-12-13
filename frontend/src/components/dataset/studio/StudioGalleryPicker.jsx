import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, Images, X } from 'lucide-react';
import { apiFetch } from '../../../api/fetchClient';
import { useFocusTrap } from '../../../hooks/useFocusTrap';
import './StudioGalleryPicker.css';

export default function StudioGalleryPicker({ maxImages, onImport, onClose }) {
  const dialog = useRef(null);
  useFocusTrap(dialog);
  const [lora, setLora] = useState('');
  const [feed, setFeed] = useState({ images: [], loras: [] });
  const [selected, setSelected] = useState([]);
  const [loading, setLoading] = useState(true);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState('');
  const request = useRef(0);
  const load = useCallback(async (beforeId = null) => {
    const current = ++request.current;
    setLoading(true); setError('');
    try {
      const query = new URLSearchParams({ lora, limit: '40' });
      if (beforeId) query.set('before_id', beforeId);
      const next = await apiFetch(`/api/studio/picture-gallery?${query}`);
      if (request.current === current) setFeed(previous => ({ ...next,
        images: beforeId ? [...previous.images, ...next.images] : next.images }));
    } catch (failure) {
      if (request.current === current) setError(failure.message || 'Could not load the gallery.');
    } finally { if (request.current === current) setLoading(false); }
  }, [lora]);
  useEffect(() => { load(); return () => { request.current += 1; }; }, [load]);
  const toggle = image => setSelected(current => current.some(item => item.id === image.id)
    ? current.filter(item => item.id !== image.id)
    : maxImages === 1 ? [image] : current.length < maxImages ? [...current, image] : current);
  const importSelection = async () => {
    setImporting(true); setError('');
    try { if (await onImport(selected)) onClose(); else setError('Some images could not be imported. Check the references and try again.'); }
    catch (failure) { setError(failure.message || 'Could not import the selected images.'); }
    finally { setImporting(false); }
  };
  return createPortal(<div className="studio-gallery-backdrop" onClick={event => {
    if (event.target === event.currentTarget && !importing) onClose();
  }}><section ref={dialog} className="studio-gallery-dialog bg-surface-overlay" role="dialog" aria-modal="true" aria-label="Choose reference images from Gallery"
    onKeyDown={event => { if (event.key === 'Escape' && !importing) { event.stopPropagation(); onClose(); } }}>
    <header><div><h2><Images size={18} /> From Gallery</h2><p>{maxImages === 1 ? 'Choose an image to edit.' : `Choose up to ${maxImages} images. Selection order becomes reference order.`}</p></div>
      <button type="button" aria-label="Close gallery" onClick={onClose} disabled={importing}><X size={20} /></button></header>
    <div className="studio-gallery-toolbar"><label>LoRA used<select aria-label="Filter gallery by LoRA used" value={lora} disabled={importing}
      onChange={event => setLora(event.target.value)}><option value="">All images</option>
      {feed.loras.map(item => <option key={item.filename} value={item.filename}>{item.label}</option>)}</select></label>
      <span>{feed.count ?? 0} image{feed.count === 1 ? '' : 's'} · {selected.length} selected</span></div>
    <p className="studio-gallery-note">Includes the main LoRA and additional LoRAs recorded with each image.</p>
    {!!selected.length && <div className="studio-gallery-selection" aria-label="Selected reference images">{selected.map((item, index) =>
      <button key={item.id} type="button" disabled={importing} onClick={() => toggle(item)} aria-label={`Remove selected reference ${index + 1}`}>
        <img src={item.url.replace('/img/', '/thumb/') + '?s=128'} alt="" /><span>{index + 1}</span><X size={12} /></button>)}</div>}
    <div className="studio-gallery-scroll" aria-busy={loading}>
      <div className="studio-gallery-grid">{feed.images.map(item => {
        const picked = selected.findIndex(image => image.id === item.id);
        return <button key={item.id} type="button" aria-pressed={picked >= 0} aria-label={`Select gallery image ${item.id}`}
          disabled={importing || loading || (maxImages > 1 && picked < 0 && selected.length >= maxImages)} onClick={() => toggle(item)}>
          <img src={item.url.replace('/img/', '/thumb/') + '?s=384'} alt={item.prompt || 'Generated image'} loading="lazy" />
          {picked >= 0 && <span className="studio-gallery-picked"><Check size={12} />{picked + 1}</span>}
          <span className="studio-gallery-caption">{item.prompt || 'Generated image'}</span>
        </button>;
      })}</div>
      {!loading && !feed.images.length && <p className="studio-gallery-empty">{lora ? 'No image matches this LoRA.' : 'Your generated images will appear here.'}</p>}
      {loading && <p className="studio-gallery-empty" role="status">Loading images…</p>}
      {feed.has_more && !loading && <button type="button" className="studio-gallery-more" onClick={() => load(feed.next_before_id)}>Load more</button>}
    </div>
    {error && <p className="studio-gallery-error" role="alert">{error}</p>}
    <footer><span>Original images are imported. Your selection stays when you change the filter.</span>
      <button type="button" className="studio-gallery-confirm" disabled={!selected.length || importing} onClick={importSelection}>
        {importing ? 'Importing…' : `Use ${selected.length || ''} ${maxImages === 1 ? 'image' : 'references'}`}</button></footer>
  </section></div>, document.body);
}
