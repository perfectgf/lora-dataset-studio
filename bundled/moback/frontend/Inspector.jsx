import { HelpBadge } from '@lds/plugin-sdk'
import { CARD, ErrorNote, FIELD, GHOST, Icon, LABEL, NOTE, Options, PRIMARY } from './controls.jsx'
import { MEMORY, MODES, SCENES } from './model.js'
import { Preparation } from './Setup.jsx'
import References from './References.jsx'

function randomSeed() {
  const data = new Uint32Array(1)
  globalThis.crypto.getRandomValues(data)
  return data[0]
}

export default function Inspector({ edit, set, source, currentFrame, busy, onReport, run, error, problem, ready }) {
  const mode = value => {
    if (edit.mode === value) return
    const refs = source && value !== 'text' && !edit.refs.length
      ? [{ id: Date.now(), frame: edit.start, file: null }] : edit.refs
    set({ mode: value, refs })
  }
  return <div className={CARD + ' space-y-4 p-4'}>
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      <div className="flex items-center gap-1.5 text-sm font-semibold">Scene guidance <HelpBadge topic="moback.edit" /></div>
      <Options label="Guidance mode" value={edit.mode} options={MODES} onChange={mode} disabled={busy} />
      {edit.mode !== 'text' && <References source={source} edit={edit} set={set} currentFrame={currentFrame} />}
      <label className={LABEL}>Background and lighting
        <textarea value={edit.prompt} maxLength={2000} rows="4" placeholder="A quiet beach at dusk, with warm side light from the setting sun…"
          className={FIELD + ' mt-1 resize-y font-normal placeholder:text-content-subtle'}
          onChange={event => set({ prompt: event.target.value })} />
      </label>
      <div className="flex flex-wrap gap-1.5">
        {Object.keys(SCENES).map(name => <button key={name} type="button" className={GHOST}
          title={SCENES[name]} onClick={() => set({ prompt: SCENES[name] })}>{name}</button>)}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <label className={LABEL}>Long edge
          <select className={FIELD + ' mt-1'} value={edit.side} onChange={event => set({ side: Number(event.target.value) })}>
            <option value="480">480 px</option><option value="720">720 px</option>
            <option value="1080">1080 px</option><option value="0">Original</option>
          </select>
        </label>
        <label className={LABEL}>Memory
          <select className={FIELD + ' mt-1'} value={edit.memory} onChange={event => set({ memory: event.target.value })}>
            {Object.entries(MEMORY).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
          </select>
        </label>
      </div>
      <div className="flex items-end gap-2">
        <label className={LABEL + ' min-w-0 flex-1'}>Seed
          <input type="number" min="0" max="4294967295" className={FIELD + ' mt-1'} value={edit.seed}
            onChange={event => set({ seed: event.target.value === '' ? '' : Number(event.target.value) })} />
        </label>
        <button type="button" className={GHOST} onClick={() => set({ seed: randomSeed() })}><Icon name="dice" />Random</button>
      </div>
    </fieldset>
    <div className="border-t border-border pt-3">
      <Preparation compact precision={edit.precision} onPrecision={precision => set({ precision })} onReport={onReport} disabled={busy} />
    </div>
    <div className="space-y-2">
      <ErrorNote>{error}</ErrorNote>
      {problem && source && !error && <p className={NOTE}>{problem}</p>}
      <button type="button" className={PRIMARY + ' min-h-11 w-full text-sm'} disabled={busy || !!problem || !ready}
        onClick={run}>{busy ? 'Preparing video…' : 'Render with MoBack'}<Icon name="arrow" /></button>
    </div>
  </div>
}
