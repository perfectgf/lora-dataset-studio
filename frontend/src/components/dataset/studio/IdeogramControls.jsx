import { useCallback, useEffect, useRef, useState } from 'react';
import { ImagePlus, Pencil, Upload, ArrowLeft, ArrowRight, X, Images, Brush, Expand, Frame, Shuffle } from 'lucide-react';
import { apiFetch, postForm } from '../../../api/fetchClient';
import InstallRunner from '../../setup/InstallRunner';
import { fmtSize } from '../../setup/fmtSize';
import './IdeogramControls.css';
import useImageDrop from './useImageDrop';
import StudioGalleryPicker from './StudioGalleryPicker';
import IdeogramMaskDialog from './IdeogramMaskDialog';
import { droppedImages, STUDIO_IMAGE_TYPE } from './imageDrop';
import {
  EXTEND_SIDES, IDEOGRAM_ANCHORS, IDEOGRAM_DEFAULTS, IDEOGRAM_LIMITS, IDEOGRAM_MAX_SIDE, defaultExtendMargins,
  extendMargins, ideogramPayload, ideogramSeed, parseIdeogramNumber, readIdeogramWorkspace, reframeBox,
} from './ideogramWorkspace';

const MODES = [
  { id: 't2i', label: 'Text to image', Icon: ImagePlus },
  { id: 'edit', label: 'Edit image', Icon: Pencil },
];
// What Edit image does with its picture.
const OPERATIONS = [
  { id: 'edit', label: 'Change', Icon: Pencil },
  { id: 'extend', label: 'Extend', Icon: Expand },
  { id: 'reframe', label: 'Reframe', Icon: Frame },
  { id: 'remix', label: 'Remix', Icon: Shuffle },
];
const OPERATION_HINTS = {
  edit: 'Describe the change, not the whole picture. Say what must not move; one change per run works best.',
  extend: 'Describe what fills the new space. Every pixel of the picture stays as it is.',
  reframe: 'Choose the new shape in Format below. The whole picture fits inside it; describe what fills the rest.',
  remix: 'Describe the picture you want. Each seed draws a variant that keeps the layout and colors of the image.',
};
// The Studio's formats, as Format lists them.
const FORMATS = ['1:1', '4:5', '5:4', '3:4', '4:3', '2:3', '3:2', '9:16', '16:9', '10:16', '16:10', '9:20', '2:1', '21:9'];
const ANCHOR_LABELS = {
  'top-left': 'Top left', top: 'Top', 'top-right': 'Top right', left: 'Left', center: 'Center',
  right: 'Right', 'bottom-left': 'Bottom left', bottom: 'Bottom', 'bottom-right': 'Bottom right',
};
const SIDE_LABELS = { extend_top: 'Top', extend_bottom: 'Bottom', extend_left: 'Left', extend_right: 'Right' };
const MAX_UPLOAD_BYTES = 25 * 1024 ** 2;

/** A number typed freely, kept when it is inside the node's range, put back otherwise. */
function NumberField({ name, label, value, step, limits, onCommit, hint = null }) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => { setDraft(String(value)); }, [value]);
  const [low, high] = limits[name] || IDEOGRAM_LIMITS[name];
  const commit = () => {
    const number = parseIdeogramNumber(name, draft, limits);
    if (number === null) setDraft(String(value));
    else if (number !== value) onCommit(number);
  };
  return <label className="ideogram-field">
    <span>{label}{hint && <small>{hint}</small>}</span>
    <input type="number" inputMode="decimal" min={low} max={high} step={step} value={draft}
      aria-label={`Ideogram 4.6 ${label}`} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }} />
  </label>;
}

function SeedField({ value, onCommit }) {
  const [draft, setDraft] = useState(value == null ? '' : String(value));
  useEffect(() => { setDraft(value == null ? '' : String(value)); }, [value]);
  const commit = () => {
    if (draft.trim() === '') { if (value !== null) onCommit(null); return; }
    const seed = ideogramSeed(draft);
    if (seed === null) setDraft(value == null ? '' : String(value));
    else if (seed !== value) onCommit(seed);
  };
  return <label className="ideogram-field">
    <span>Seed<small>empty = image seed</small></span>
    <input type="number" inputMode="numeric" min="0" step="1" value={draft} placeholder="Image seed"
      aria-label="Ideogram 4.6 magic prompt seed" onChange={(e) => setDraft(e.target.value)} onBlur={commit}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }} />
  </label>;
}

/** Where the picture sits in its new frame: a 3 × 3 grid. */
function AnchorPicker({ value, onChange }) {
  return <div className="ideogram-anchor" role="group" aria-label="Where the picture sits">
    {IDEOGRAM_ANCHORS.map((anchor) => <button type="button" key={anchor} aria-pressed={value === anchor}
      aria-label={ANCHOR_LABELS[anchor]} title={ANCHOR_LABELS[anchor]} onClick={() => onChange(anchor)}><span /></button>)}
  </div>;
}

/** The picture's size after an Extend, and why it cannot run, if it cannot. */
function extendPlan(state, source) {
  if (!source?.width || !source?.height) return { size: null, problem: '' };
  const margins = extendMargins(state, source);
  const size = [source.width + margins.extend_left + margins.extend_right,
    source.height + margins.extend_top + margins.extend_bottom];
  if (!EXTEND_SIDES.some((side) => margins[side] > 0)) {
    return { size, margins, problem: state.extend_by === 'format'
      ? 'The picture already has this shape: choose another format to extend it.'
      : 'Set the pixels to add on at least one side of the picture.' };
  }
  if (Math.max(...size) > IDEOGRAM_MAX_SIDE) {
    return { size, margins, problem: `The extended picture would be ${size[0]}×${size[1]}: Ideogram 4.6 draws up to ${IDEOGRAM_MAX_SIDE} pixels a side.` };
  }
  return { size, margins, problem: '' };
}

export default function IdeogramControls({ storageKey, onChange, format = null }) {
  const [state, setState] = useState(() => {
    try { return readIdeogramWorkspace(JSON.parse(localStorage.getItem(storageKey) || '{}')); }
    catch { return readIdeogramWorkspace({}); }
  });
  const set = useCallback((patch) => setState((current) => ({ ...current, ...patch })), []);
  const [options, setOptions] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [maskOpen, setMaskOpen] = useState(false);
  const limits = { ...IDEOGRAM_LIMITS, ...(options?.limits || {}) };
  const maxImages = limits.max_images || IDEOGRAM_LIMITS.max_images;
  const drop = useImageDrop(files => upload(files, true), { disabled: uploading, maxFiles: maxImages });
  const input = useRef(null);
  const uploadingRef = useRef(false);
  const refresh = useCallback(async () => {
    try { setOptions(await apiFetch('/api/studio/ideogram/options')); setError(''); }
    catch (e) { setError(e.message || 'Could not read the Ideogram 4.6 options.'); }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);

  const edit = state.mode === 'edit';
  // Edit image's pictures (the one to edit first) and Text to image's references are kept apart.
  const listKey = edit ? 'references' : 'text_references';
  const images = state[listKey];
  const source = edit ? images[0] || null : null;
  const operation = edit ? state.operation : 'edit';
  const plainEdit = edit && operation === 'edit';
  // Extend starts as a zoom out of the picture it got.
  useEffect(() => {
    if (operation === 'extend' && source?.width && state.extend_by === 'margins'
        && !EXTEND_SIDES.some((side) => state[side] > 0)) {
      set(defaultExtendMargins(source.width, source.height));
    }
  }, [operation, source, state, set]);
  const extend = operation === 'extend' ? extendPlan(state, source) : null;
  const reframe = operation === 'reframe' && format?.size && source?.width
    ? reframeBox(source.width, source.height, format.size[0], format.size[1], state.anchor) : null;
  const problem = uploading || drop.loading ? 'Wait for the images to finish importing.'
    : edit && !source ? 'Import an image to edit.'
      : extend?.problem ? extend.problem
        : operation === 'reframe' && format?.size && source?.width && !reframe
          ? 'The picture already has the shape chosen in Format: choose another format to reframe it.' : '';
  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(state)); } catch { /* private mode */ }
    onChange({ ...ideogramPayload(state), problem });
  }, [state, storageKey, problem, onChange]);

  const upload = async (files, _fromDrop = false, readFile = file => file) => {
    if (uploadingRef.current || !files?.length) return false;
    const room = maxImages - images.length;
    if (files.length > room) { setError(`You can add ${room} more image${room === 1 ? '' : 's'}.`); return false; }
    if (Array.from(files).some(file => file.size > MAX_UPLOAD_BYTES)) {
      setError('Choose images smaller than 25 MB each.'); return false;
    }
    uploadingRef.current = true;
    // Images go to the list of the mode shown: Text to image reads them as references,
    // Edit image edits the first one. Switching to Edit stays the mode button's job.
    const key = listKey;
    setUploading(true); setError('');
    const imported = [];
    try {
      for (const item of Array.from(files)) {
        const file = await readFile(item);
        const form = new FormData(); form.append('image', file);
        const saved = await postForm('/api/studio/pictures', form);
        imported.push({ id: saved.id, width: saved.width, height: saved.height, url: saved.url });
      }
    } catch (e) { setError(e.message || 'Could not import this image.'); }
    finally {
      if (imported.length) {
        setState((current) => {
          const list = [...current[key], ...imported].slice(0, maxImages);
          if (key !== 'references') return { ...current, [key]: list };
          // A new image to edit makes the painted mask and the margins meaningless.
          const sourceChanged = list[0]?.id !== current.references[0]?.id;
          return { ...current, references: list, mask: sourceChanged ? null : current.mask,
            ...(sourceChanged ? Object.fromEntries(EXTEND_SIDES.map((side) => [side, 0])) : {}) };
        });
      }
      uploadingRef.current = false; setUploading(false); if (input.current) input.current.value = '';
    }
    return imported.length === files.length;
  };
  const updateImages = (next) => setState((current) => {
    const list = next(current[listKey]);
    if (listKey !== 'references') return { ...current, [listKey]: list };
    const same = list[0]?.id === current.references[0]?.id;
    return { ...current, references: list, mask: same ? current.mask : null,
      ...(same ? {} : Object.fromEntries(EXTEND_SIDES.map((side) => [side, 0]))) };
  });
  const move = (from, to) => updateImages((current) => {
    const next = [...current]; [next[from], next[to]] = [next[to], next[from]]; return next;
  });
  const remove = (index) => updateImages((current) => current.filter((_, i) => i !== index));
  const caption = (index) => (edit && index === 0 ? 'Image to edit' : `Reference ${edit ? index : index + 1}`);

  const samplers = [...new Set([...(options?.samplers?.length ? options.samplers : [IDEOGRAM_DEFAULTS.sampler]), state.sampler])];
  const bf16 = options?.bf16;
  const field = (name, label, step, hint) => <NumberField name={name} label={label} value={state[name]}
    step={step} limits={limits} hint={hint} onCommit={(number) => set({ [name]: number })} />;

  return <section {...drop.dropProps} className={`ideo-workspace ideogram-workspace ${drop.dragging ? 'is-dragging' : ''}`}
    aria-label="Ideogram 4.6 workspace" data-help="studio.ideogram_workspace">
    <header className="ideo-workspace-heading"><h3>Image workspace</h3><span className="ideo-model-label">IDEOGRAM 4.6</span></header>
    <div className="ideo-mode-switch ideogram-mode-switch" role="group" aria-label="Ideogram 4.6 mode">
      {MODES.map(({ id, label, Icon }) => <button type="button" key={id} aria-pressed={state.mode === id}
        disabled={uploading} onClick={() => { set({ mode: id }); setError(''); }}><Icon size={16} aria-hidden="true" />{label}</button>)}
    </div>
    {edit && <div className="ideo-mode-switch ideogram-operation-switch" role="group" aria-label="What Edit image does"
      data-help="studio.ideogram_operations">
      {OPERATIONS.map(({ id, label, Icon }) => <button type="button" key={id} aria-pressed={operation === id}
        disabled={uploading} onClick={() => { set({ operation: id }); setError(''); }}><Icon size={15} aria-hidden="true" />{label}</button>)}
    </div>}
    <p className="ideo-mode-description">{drop.dragging ? (edit ? 'Drop to edit this image, or to add references.' : 'Drop to add reference images.')
      : edit ? OPERATION_HINTS[operation]
        : 'Put the words to print in quotes and say where they sit. Give hex codes instead of color names.'}</p>

    <div className="ideo-reference-section" data-help={edit ? 'studio.ideogram_images' : 'studio.ideogram_text_references'}>
      <div className="ideo-section-heading"><span>{edit ? 'Image to edit and references' : 'Reference images'}</span><span>{images.length} / {maxImages}</span></div>
      {!!images.length && <div className={`ideo-reference-grid ${images.length === 1 ? 'ideo-reference-single' : ''}`}>
        {images.map((reference, index) => <article className="ideo-reference-card" key={`${reference.id}:${index}`}>
          <div className="ideo-reference-preview"><img src={`/api/studio/pictures/${reference.id}`} alt={caption(index)} />
            <span className="ideo-reference-number">{index + 1}</span></div>
          <div className="ideo-reference-details">
            <span className="ideo-reference-caption">{caption(index)}</span>
            <div className="ideo-reference-actions">
              <button type="button" disabled={index === 0 || uploading} aria-label={`Move image ${index + 1} earlier`} onClick={() => move(index, index - 1)}><ArrowLeft size={14} /></button>
              <button type="button" disabled={index === images.length - 1 || uploading} aria-label={`Move image ${index + 1} later`} onClick={() => move(index, index + 1)}><ArrowRight size={14} /></button>
              <button type="button" disabled={uploading} aria-label={`Remove image ${index + 1}`} onClick={() => remove(index)}><X size={14} /></button>
            </div>
          </div>
        </article>)}
      </div>}
      {images.length < maxImages && <>
        <button type="button" className={`ideo-upload ${images.length || !edit ? 'is-compact' : ''}`} disabled={uploading || drop.loading}
          onClick={() => input.current?.click()}>
          <Upload size={18} aria-hidden="true" /><span>{uploading ? 'Importing images…' : images.length || !edit ? 'Add reference images' : 'Drop the image to edit here or browse'}<small>PNG, JPEG, WebP · up to 25 MB each</small></span>
        </button>
        <button type="button" className="ideo-gallery-open" disabled={uploading || drop.loading}
          onClick={() => setGalleryOpen(true)}><Images size={16} />From Gallery</button>
      </>}
      <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" multiple className="sr-only"
        aria-label="Import Ideogram 4.6 images" onChange={e => upload(e.target.files)} />
      <p className="ideo-reference-hint">{!edit
        ? 'Optional: a character, objects or a style to draw from. The magic prompt reads them and the model draws a new picture from them on the Format canvas. Name them in the prompt (image 1, image 2…).'
        : operation === 'remix' ? 'Remix starts from the first image; the other images are not used.'
          : 'The first image is the one being edited. The magic prompt reads every image, and the model uses them all as references, in this order.'}</p>
    </div>

    {operation === 'extend' && <div className="ideo-profile-section" data-help="studio.ideogram_extend">
      <div className="ideo-section-heading"><span>Extend</span><span>{extend?.size ? `${source.width}×${source.height} → ${extend.size[0]}×${extend.size[1]}` : 'Import an image'}</span></div>
      <div className="ideo-profile-switch" role="group" aria-label="Ideogram 4.6 extend by">
        <button type="button" aria-pressed={state.extend_by === 'margins'} onClick={() => set({ extend_by: 'margins' })}><span>Margins</span><small>Pixels to add on each side</small></button>
        <button type="button" aria-pressed={state.extend_by === 'format'} onClick={() => set({ extend_by: 'format' })}><span>To format</span><small>Grow to a shape, one way</small></button>
      </div>
      {state.extend_by === 'margins' ? <div className="ideogram-fields ideogram-margins">
        {EXTEND_SIDES.map((side) => <NumberField key={side} name={side} label={SIDE_LABELS[side]} value={state[side]}
          step={16} limits={limits} hint="pixels" onCommit={(number) => set({ [side]: number })} />)}
      </div> : <div className="ideogram-extend-format">
        <label className="ideogram-field">
          <span>Format</span>
          <select aria-label="Ideogram 4.6 extend format" value={state.extend_format} onChange={(e) => set({ extend_format: e.target.value })}>
            {FORMATS.map((key) => <option key={key} value={key}>{key}</option>)}
          </select>
        </label>
        <div className="ideogram-field"><span>Picture sits</span><AnchorPicker value={state.anchor} onChange={(anchor) => set({ anchor })} /></div>
      </div>}
      <p className="ideo-reference-hint">The picture keeps every pixel, except a thin strip along each new side where the new space blends in. The result has the new size.</p>
    </div>}

    {operation === 'reframe' && <div className="ideo-profile-section" data-help="studio.ideogram_reframe">
      <div className="ideo-section-heading"><span>Reframe</span><span>{format?.size ? `${format.key} · ${format.size[0]}×${format.size[1]}` : 'Format of each image'}</span></div>
      <div className="ideogram-extend-format">
        <div className="ideogram-field"><span>Picture sits</span><AnchorPicker value={state.anchor} onChange={(anchor) => set({ anchor })} /></div>
        <p className="ideo-reference-hint ideogram-first-hint">Format below sets the new shape and size. The whole picture is kept: a shape narrower than the picture shrinks it to fit, then the rest is drawn.</p>
      </div>
    </div>}

    {operation === 'remix' && <div className="ideo-profile-section" data-help="studio.ideogram_remix">
      <div className="ideo-section-heading"><span>Remix</span><span>Strength {Number(state.remix_strength).toFixed(2)}</span></div>
      <label className="ideogram-force">
        <span>Strength<small>Lower keeps the layout and colors and changes the details; higher draws a looser variation</small></span>
        <span className="ideogram-force-row">
          <input type="range" min="0.05" max="1" step="0.05" value={state.remix_strength}
            aria-label="Ideogram 4.6 remix strength" onChange={(e) => set({ remix_strength: Number(e.target.value) })} />
          <output>{Number(state.remix_strength).toFixed(2)}</output>
        </span>
      </label>
      <p className="ideo-reference-hint">Launch several seeds or images for several variants.</p>
    </div>}

    <div className="ideo-profile-section" data-help="studio.ideogram_magic_prompt">
      <div className="ideo-section-heading"><span>Prompt</span><span>{state.magic_prompt ? 'Magic prompt' : 'As typed'}</span></div>
      <div className="ideo-profile-switch" role="group" aria-label="Ideogram 4.6 magic prompt">
        <button type="button" aria-pressed={state.magic_prompt} onClick={() => set({ magic_prompt: true })}><span>Magic prompt</span><small>Rewrite into a caption</small></button>
        <button type="button" aria-pressed={!state.magic_prompt} onClick={() => set({ magic_prompt: false })}><span>As typed</span><small>Exact copy, hex codes, JSON captions</small></button>
      </div>
      {state.magic_prompt && <details className="ideogram-details">
        <summary>Magic prompt settings</summary>
        <div className="ideogram-fields">
          <SeedField value={state.mp_seed} onCommit={(seed) => set({ mp_seed: seed })} />
          {field('temperature', 'Temperature', 0.01, '0 = greedy')}
          {field('top_k', 'Top K', 1)}
          {field('top_p', 'Top P', 0.01)}
          {field('max_length', 'Max length', 1, 'tokens')}
        </div>
      </details>}
      <p className="ideo-reference-hint">{state.magic_prompt
        ? 'Each result keeps the caption it was sampled from under Caption used.'
        : 'Your text is sampled exactly as written, including a JSON caption.'}</p>
    </div>

    <div className="ideo-profile-section" data-help="studio.ideogram_sampling">
      <div className="ideo-section-heading"><span>Sampling</span><span>{state.steps} steps · {state.sampler}</span></div>
      <div className="ideogram-fields">
        {field('steps', 'Steps', 1)}
        <label className="ideogram-field">
          <span>Sampler</span>
          <select aria-label="Ideogram 4.6 sampler" value={state.sampler} onChange={(e) => set({ sampler: e.target.value })}>
            {samplers.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        {field('mu', 'Mu', 0.05)}
        {field('std', 'Std', 0.05)}
        {field('alpha', 'Alpha', 0.05, 'resolution shift')}
      </div>
      <p className="ideo-reference-hint">Official 4.6 profile: 12 steps, euler, mu 1.25, std 2.25, alpha 0.25. Seed and batch size come from the launch controls.</p>
    </div>

    {(edit || images.length > 0) && <div className="ideo-profile-section" data-help="studio.ideogram_reference_size">
      <div className="ideo-section-heading"><span>Reference size</span><span>{state.reference_resolution === 'keep' ? 'Kept' : `${state.reference_megapixels} MP`}</span></div>
      <div className="ideo-profile-switch" role="group" aria-label="Ideogram 4.6 reference size">
        <button type="button" aria-pressed={state.reference_resolution === 'keep'} onClick={() => set({ reference_resolution: 'keep' })}><span>Keep size</span><small>{edit ? "The result keeps the image's size" : 'Each image at its own size'}</small></button>
        <button type="button" aria-pressed={state.reference_resolution === 'resize'} onClick={() => set({ reference_resolution: 'resize' })}><span>Resize</span><small>Every image to a set size</small></button>
      </div>
      {state.reference_resolution === 'resize' && <div className="ideogram-fields">
        {field('reference_megapixels', 'Megapixels', 0.01, '1 ≈ 1024×1024')}
      </div>}
    </div>}

    {plainEdit && <div className="ideo-profile-section" data-help="studio.ideogram_mask">
      <div className="ideo-section-heading"><span>Mask</span><span>{!state.mask ? 'None'
        : state.inpaint ? `Inpaint · force ${state.denoise}` : 'Snapback mask'}</span></div>
      <div className="ideogram-mask">
        <span>{!state.mask ? 'Optional: paint the area to change.'
          : state.inpaint ? 'Only the painted area changes; every pixel outside it stays exactly as it was.'
            : 'The whole picture is edited; painted areas always keep the edit.'}</span>
        <div>
          <button type="button" disabled={!source || uploading} onClick={() => setMaskOpen(true)}><Brush size={14} aria-hidden="true" />{state.mask ? 'Repaint mask' : 'Paint mask'}</button>
          {state.mask && <button type="button" onClick={() => set({ mask: null })}><X size={14} aria-hidden="true" />Clear</button>}
        </div>
      </div>
      {state.mask && <>
        <div className="ideo-profile-switch ideogram-mask-use" role="group" aria-label="Ideogram 4.6 mask use" data-help="studio.ideogram_inpaint">
          <button type="button" aria-pressed={state.inpaint} onClick={() => set({ inpaint: true })}><span>Inpaint</span><small>Regenerate the painted area only</small></button>
          <button type="button" aria-pressed={!state.inpaint} onClick={() => set({ inpaint: false })}><span>Snapback mask</span><small>Edit everything, keep the edit there</small></button>
        </div>
        {state.inpaint && <label className="ideogram-force" data-help="studio.ideogram_inpaint">
          <span>Force<small>1 draws the area anew from its surroundings; lower keeps its layout and changes the details</small></span>
          <span className="ideogram-force-row">
            <input type="range" min="0.05" max="1" step="0.05" value={state.denoise}
              aria-label="Ideogram 4.6 inpaint force" onChange={(e) => set({ denoise: Number(e.target.value) })} />
            <output>{Number(state.denoise).toFixed(2)}</output>
          </span>
        </label>}
      </>}
    </div>}

    {plainEdit && !(state.mask && state.inpaint) && <div className="ideo-profile-section" data-help="studio.ideogram_snapback">
      <div className="ideo-section-heading"><span>Snapback</span><span>{state.snapback ? 'On' : 'Off'}</span></div>
      <div className="ideo-profile-switch" role="group" aria-label="Ideogram 4.6 snapback">
        <button type="button" aria-pressed={state.snapback} onClick={() => set({ snapback: true })}><span>On</span><small>Restores untouched pixels</small></button>
        <button type="button" aria-pressed={!state.snapback} onClick={() => set({ snapback: false })}><span>Off</span><small>Keeps the whole new render</small></button>
      </div>
      {state.snapback && <div className="ideogram-fields">
        {field('change_threshold', 'Change threshold', 0.5, '0–255')}
        {field('blur', 'Blur', 0.5)}
        {field('feather', 'Feather', 1, 'pixels')}
        <label className="ideogram-field ideogram-check">
          <input type="checkbox" checked={state.shade_match} aria-label="Ideogram 4.6 shade match"
            onChange={(e) => set({ shade_match: e.target.checked })} />
          <span>Shade match<small>Match the colors around the change</small></span>
        </label>
      </div>}
    </div>}

    <div className="ideo-profile-section" data-help="studio.ideogram_builds">
      <div className="ideo-section-heading"><span>Model build</span><span>Base model above</span></div>
      <p className="ideo-reference-hint ideogram-first-hint">INT8 fits a 24 GB card. BF16 suits an 80 GB card. Choose the build in Base model; only installed builds are listed.</p>
      {bf16 && !bf16.installed && <details className="ideogram-details">
        <summary>BF16 build · {fmtSize(bf16.size_bytes)}</summary>
        <div className="ideo-adapter-install">
          <p>Download both BF16 files once: the diffusion model and its Qwen3-VL text encoder switch together.</p>
          {(bf16.actions || []).map((action, index) => <InstallRunner key={action} action={action} onDone={refresh}
            buttonLabel={index === 0 ? 'Download BF16 diffusion model' : 'Download BF16 text encoder'} />)}
          {bf16.source_url && <a href={bf16.source_url} target="_blank" rel="noreferrer">Ideogram 4.6 on Hugging Face</a>}
        </div>
      </details>}
      {options?.license_url && <a className="ideogram-license" href={options.license_url} target="_blank" rel="noreferrer">Ideogram 4.6 non-commercial license</a>}
    </div>

    {error && <div className="ideo-workspace-error" role="alert">{error}{!options && <button type="button" onClick={refresh}>Check again</button>}</div>}
    {drop.error && <div className="ideo-workspace-error" role="alert">{drop.error}</div>}
    {galleryOpen && <StudioGalleryPicker maxImages={maxImages - images.length} onClose={() => setGalleryOpen(false)}
      onImport={picked => upload(picked, false, async image => (await droppedImages({ files: [],
        getData: type => type === STUDIO_IMAGE_TYPE ? image.url : '' }))[0])} />}
    {maskOpen && source && <IdeogramMaskDialog src={`/api/studio/pictures/${source.id}`}
      onClose={() => setMaskOpen(false)}
      onSaved={(mask) => { set({ mask }); setMaskOpen(false); }} />}
  </section>;
}
