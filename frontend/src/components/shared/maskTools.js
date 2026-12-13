/**
 * Selection tools of the repair mask editor: lasso, polygonal lasso, rectangle
 * and ellipse beside the brush, with Photoshop-style shortcuts.
 *
 * Pure helpers only (no DOM, no React), so `node --test` exercises the geometry
 * and the key map directly. Points are CANVAS pixels, i.e. the image's natural
 * size. Tolerances are given in CSS pixels and multiplied by the canvas scale by
 * the caller, so "on the first point" means the same few pixels on screen
 * whatever the resolution of the photo.
 */

export const MASK_TOOLS = [
  { id: 'brush', label: 'Brush', shortcut: 'B' },
  { id: 'lasso', label: 'Lasso', shortcut: 'L' },
  { id: 'polygon', label: 'Polygonal lasso', shortcut: 'Shift+L' },
  { id: 'rect', label: 'Rectangle', shortcut: 'M' },
  { id: 'ellipse', label: 'Ellipse', shortcut: 'Shift+M' },
];

const GROUPS = { lasso: ['lasso', 'polygon'], marquee: ['rect', 'ellipse'] };

export const groupOf = (tool) =>
  Object.keys(GROUPS).find((group) => GROUPS[group].includes(tool)) || null;

/** Same bounds as the size slider of the hosts. */
export const BRUSH_MIN = 8;
export const BRUSH_MAX = 120;

/** `[` / `]`: a step that grows with the brush, on the slider's 2 px grid. */
export function nextBrushSize(size, direction, min = BRUSH_MIN, max = BRUSH_MAX) {
  const current = Math.max(min, Math.min(max, Math.round(Number(size) || min)));
  const step = Math.max(2, 2 * Math.round(current * 0.1));
  const next = current + (direction < 0 ? -step : step);
  return Math.max(min, Math.min(max, Math.round(next / 2) * 2));
}

const NON_TEXT_INPUTS = new Set(['range', 'checkbox', 'radio', 'button', 'submit', 'reset',
  'color', 'file', 'image']);

/** A key typed into a text field belongs to that field, never to a shortcut. */
export function isTypingTarget(el) {
  if (!el) return false;
  if (el.isContentEditable) return true;
  const tag = String(el.tagName || '').toUpperCase();
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (tag !== 'INPUT') return false;
  return !NON_TEXT_INPUTS.has(String(el.type || 'text').toLowerCase());
}

/**
 * What a key press asks for, or null when it is not a shortcut:
 * `{ tool }`, `{ eraser: true }` (toggle) or `{ size: -1 | 1 }`.
 *
 * L and M select the first tool of their group (lasso, rectangle) and Shift+L /
 * Shift+M the second (polygonal lasso, ellipse), as the tool buttons say. Inside
 * a group, L / M keep the current tool and Shift switches to the other one.
 */
export function shortcutAction(event, current) {
  const { key = '', code = '', shiftKey, ctrlKey, metaKey, altKey } = event || {};
  // `[` and `]` need AltGr on some layouts (reported as Ctrl+Alt on Windows):
  // the character decides. The physical keys right of P count too.
  if (key === '[' || (code === 'BracketLeft' && !ctrlKey && !metaKey)) return { size: -1 };
  if (key === ']' || (code === 'BracketRight' && !ctrlKey && !metaKey)) return { size: 1 };
  if (ctrlKey || metaKey || altKey) return null;
  const letter = key.toLowerCase();
  if (letter === 'b' && !shiftKey) return { tool: 'brush' };
  if (letter === 'e' && !shiftKey) return { eraser: true };
  const group = letter === 'l' ? 'lasso' : letter === 'm' ? 'marquee' : null;
  if (!group) return null;
  const [first, second] = GROUPS[group];
  if (groupOf(current) !== group) return { tool: shiftKey ? second : first };
  if (!shiftKey) return { tool: current };
  return { tool: current === first ? second : first };
}

export const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

/** Shoelace area, always positive. */
export function polygonArea(points) {
  let twice = 0;
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    twice += a.x * b.y - b.x * a.y;
  }
  return Math.abs(twice) / 2;
}

/** A lasso or polygon worth filling: at least a triangle that encloses something. */
export const fillablePolygon = (points) => points.length >= 3 && polygonArea(points) >= 1;

/**
 * The box of a rectangle or ellipse drag, normalised to a positive size.
 * `square` (Shift) makes it a square, grown from the start point toward the
 * pointer, on the longer side of the drag.
 */
export function boxFromDrag(start, end, square = false) {
  let dx = end.x - start.x;
  let dy = end.y - start.y;
  if (square) {
    const side = Math.max(Math.abs(dx), Math.abs(dy));
    dx = (dx < 0 ? -1 : 1) * side;
    dy = (dy < 0 ? -1 : 1) * side;
  }
  return {
    x: Math.min(start.x, start.x + dx),
    y: Math.min(start.y, start.y + dy),
    w: Math.abs(dx),
    h: Math.abs(dy),
  };
}

/**
 * The outcome of one click of the polygonal lasso on `points` (the vertices
 * placed so far): 'close' on the first point or on a quick second click at the
 * last one (a double-click), 'ignore' for a slow repeat on the last point, and
 * 'add' otherwise. `tolerance` is in canvas pixels; `elapsed` in milliseconds
 * since the previous click.
 */
export function polygonClick(points, point, tolerance, elapsed = Infinity, doubleClickMs = 500) {
  if (!points.length) return 'add';
  if (points.length >= 3 && distance(point, points[0]) <= tolerance) return 'close';
  if (distance(point, points[points.length - 1]) <= tolerance) {
    return points.length >= 3 && elapsed <= doubleClickMs ? 'close' : 'ignore';
  }
  return 'add';
}

/** SVG path data through `points`, closed with Z when asked. */
export function pathData(points, closed = false) {
  if (!points.length) return '';
  const body = points.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  return closed ? `${body} Z` : body;
}
