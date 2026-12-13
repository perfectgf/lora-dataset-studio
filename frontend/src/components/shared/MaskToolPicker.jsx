/**
 * The tool row of the repair mask editor: the brush and the four selection
 * tools (see InpaintBrushEditor). Rendered by the host in its own toolbar, as a
 * SIBLING of the drawing area: a button inside an element that captures the
 * pointer would never receive a mouse click.
 */
import { Brush, CircleDashed, LassoSelect, Pentagon, SquareDashed } from 'lucide-react';
import { MASK_TOOLS } from './maskTools';

const ICONS = { brush: Brush, lasso: LassoSelect, polygon: Pentagon, rect: SquareDashed, ellipse: CircleDashed };
const HINTS = {
  brush: 'paint freely; [ and ] change the size',
  lasso: 'draw around the area, it closes when you let go',
  polygon: 'click each corner, then the first point, a double-click or Enter closes it',
  rect: 'drag; hold Shift for a square',
  ellipse: 'drag; hold Shift for a circle',
};

export default function MaskToolPicker({ tool, onChange, disabled = false }) {
  return (
    <div role="group" aria-label="Mask tool"
      className="flex items-center rounded-lg border border-white/15 bg-white/5 p-0.5">
      {MASK_TOOLS.map(({ id, label, shortcut }) => {
        const Icon = ICONS[id];
        const active = tool === id;
        return (
          <button key={id} type="button" aria-pressed={active} disabled={disabled}
            aria-label={`${label} (${shortcut})`}
            title={`${label} (${shortcut}): ${HINTS[id]}`}
            onClick={() => onChange(id)}
            className={`flex h-7 w-8 items-center justify-center rounded-md disabled:opacity-40 ${active
              ? 'bg-pink-500/25 text-pink-100' : 'text-white/60 hover:text-white'}`}>
            <Icon size={15} aria-hidden="true" />
          </button>
        );
      })}
    </div>
  );
}
