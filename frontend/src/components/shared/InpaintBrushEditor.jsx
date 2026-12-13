/**
 * 🖌 The repair BRUSH — paint the pixels to replace instead of boxing them.
 *
 * Contributed by OneCodingDude on GitHub (PR #37). A rectangle is the wrong shape
 * for most of what people actually want gone: a necklace, a pair of glasses, a
 * strap. Boxing one of those hands the model a square full of face it was never
 * asked to touch, and the reconstruction drifts accordingly.
 *
 * The canvas is kept at the image's NATURAL size, not its displayed size, so the
 * mask that leaves here lines up with the file on disk whatever the screen did
 * with the picture. `maskPngFromCanvas` then hardens it: anything the brush
 * touched becomes pure white, everything else pure black, because a soft alpha
 * edge would reach the server as "repaint this a bit", which no lane means.
 *
 * Pointer events (not mouse) with capture, and `touch-none`: this has to work
 * under a finger, and a phone that scrolls the page while you paint is not a
 * brush.
 *
 * SIZING — the wrapper and the img carry the SAME viewport-based lengths, and
 * the canvas overlays with `inset-0`. Both halves of that matter:
 *
 *   - `max-h-full` on the img was a no-op. It resolves against the wrapper's
 *     content height, which is itself defined by the img — indefinite, so the
 *     used value is `none`. Nothing bounded the height: the picture grew to the
 *     full stage width, overflowed downwards and covered the prompt/Repair row
 *     underneath it. (The contribution used container-query units; they were
 *     swapped for `max-h-full` on the way in, which is where this came from.
 *     They are back, with a `vh` floor for hosts that declare no container.)
 *   - because the wrapper is `inline-block` and shrink-wraps a single block img
 *     with no padding, wrapper box == img box, so `absolute inset-0` puts the
 *     canvas exactly on the displayed picture. When the img was allowed to
 *     outgrow the wrapper, the canvas kept the WRAPPER's smaller box: a click
 *     39.5% down the visible image landed at 50% in the mask, and the bottom of
 *     the picture could not be reached at all. Same construct the box editor
 *     (WatermarkRegionEditor) has always used, for the same reason.
 *
 * Any change here must keep `img.getBoundingClientRect()` equal to the canvas's.
 *
 * SELECTION TOOLS — `tool` picks the brush (default) or a shape: a freehand
 * lasso, a polygonal lasso (click each corner; close on the first point, with a
 * double-click or Enter), a rectangle or an ellipse (drag; Shift makes it a
 * square or a circle). A finished shape is FILLED into the same canvas, or cut
 * out of it with `eraser`, so the mask that leaves is the same hard PNG and the
 * server cannot tell a lasso from a brush stroke. The shape in progress is drawn
 * on an SVG overlay that ignores the pointer, never on the mask itself.
 *
 * Passing `onToolChange` turns on the Photoshop shortcuts (B, L / Shift+L,
 * M / Shift+M, E, [ and ]), which then also call `onEraserChange` and
 * `onBrushSizeChange`. Escape cancels a shape in progress and stops there, so
 * the dialog around it only closes when nothing is being drawn. Without
 * `onToolChange` the editor is the brush it always was, keyboard-free.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  boxFromDrag, distance, fillablePolygon, isTypingTarget, nextBrushSize, pathData,
  polygonClick, shortcutAction,
} from './maskTools';

const SHAPE_TOOLS = new Set(['lasso', 'polygon', 'rect', 'ellipse']);
/* CSS pixels, converted with the canvas scale: how close a click must land to a
   corner to close the polygon (or count as a repeat), how far the pointer moves
   before the lasso takes a new point, and the smallest drag that makes a box. */
const CLOSE_CSS = 8;
const LASSO_STEP_CSS = 2;
const MIN_BOX_CSS = 2;

/** OS-drawn circle so the cursor IS the brush size. Chromium caps at 128 px. */
function cssBrushCursor(size, eraser) {
  const s = Math.max(6, Math.min(120, Math.round(Number(size) || 24)));
  const canvas = document.createElement('canvas');
  canvas.width = s;
  canvas.height = s;
  const ctx = canvas.getContext('2d');
  if (!ctx) return 'crosshair';
  const c = s / 2;
  const r = Math.max(1, c - 1.5);
  ctx.beginPath();
  ctx.arc(c, c, r, 0, Math.PI * 2);
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(c, c, r, 0, Math.PI * 2);
  ctx.strokeStyle = eraser ? '#111' : '#f472b6';
  ctx.lineWidth = 1;
  ctx.stroke();
  const hot = Math.floor(c);
  return `url(${canvas.toDataURL('image/png')}) ${hot} ${hot}, crosshair`;
}

function canvasPoint(canvas, event, brushCss) {
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const scale = canvas.width / rect.width;
  return {
    x: (event.clientX - rect.left) * scale,
    y: (event.clientY - rect.top) * (canvas.height / rect.height),
    radius: Math.max(1, (brushCss * scale) / 2),
    scale,
  };
}

/** Fill a finished shape into the mask, or cut it out of it. */
function fillShape(ctx, shape, erase) {
  ctx.save();
  ctx.globalCompositeOperation = erase ? 'destination-out' : 'source-over';
  ctx.fillStyle = 'rgb(244, 114, 182)';
  ctx.beginPath();
  if (shape.kind === 'rect') {
    ctx.rect(shape.box.x, shape.box.y, shape.box.w, shape.box.h);
  } else if (shape.kind === 'ellipse') {
    const { x, y, w, h } = shape.box;
    ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2);
  } else {
    shape.points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
    ctx.closePath();
  }
  ctx.fill();
  ctx.restore();
}

function releaseCapture(holder, pointerId) {
  try {
    if (holder?.captureTarget?.hasPointerCapture?.(pointerId)) {
      holder.captureTarget.releasePointerCapture(pointerId);
    }
  } catch { /* capture already gone */ }
}

/** The shape in progress, outlined dark-under-light so it reads on any picture. */
function ShapePreview({ preview, erase }) {
  const { kind, scale = 1 } = preview;
  const fill = erase ? 'rgba(17, 17, 17, 0.45)' : 'rgba(244, 114, 182, 0.3)';
  let outline;
  let area = null;
  let handle = null;
  if (kind === 'rect' || kind === 'ellipse') {
    const { x, y, w, h } = boxFromDrag(preview.start, preview.end, preview.square);
    outline = kind === 'rect'
      ? { tag: 'rect', props: { x, y, width: w, height: h } }
      : { tag: 'ellipse', props: { cx: x + w / 2, cy: y + h / 2, rx: w / 2, ry: h / 2 } };
  } else if (kind === 'lasso') {
    outline = { tag: 'path', props: { d: pathData(preview.points, true) } };
  } else {
    const points = preview.cursor ? [...preview.points, preview.cursor] : preview.points;
    area = pathData(points, true);
    outline = { tag: 'path', props: { d: pathData(points), fill: 'none' } };
    const first = preview.points[0];
    const closable = preview.points.length >= 3 && preview.cursor
      && distance(preview.cursor, first) <= CLOSE_CSS * scale;
    handle = { cx: first.x, cy: first.y, r: 4.5 * scale, closable };
  }
  const Tag = outline.tag;
  return (
    <>
      {area && <path d={area} fill={fill} stroke="none" />}
      <Tag {...outline.props} fill={outline.props.fill || fill} stroke="rgba(0, 0, 0, 0.8)"
        strokeWidth="3" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      <Tag {...outline.props} fill="none" stroke="#fff" strokeWidth="1.5" strokeDasharray="6 4"
        vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      {handle && (
        <circle cx={handle.cx} cy={handle.cy} r={handle.r}
          fill={handle.closable ? '#fff' : 'rgba(0, 0, 0, 0.6)'} stroke="#fff" strokeWidth="1.5"
          vectorEffect="non-scaling-stroke" />
      )}
    </>
  );
}

function stroke(ctx, from, to, erase) {
  ctx.save();
  ctx.globalCompositeOperation = erase ? 'destination-out' : 'source-over';
  ctx.strokeStyle = 'rgb(244, 114, 182)';
  ctx.fillStyle = ctx.strokeStyle;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.lineWidth = to.radius * 2;
  ctx.beginPath();
  ctx.moveTo(from.x, from.y);
  ctx.lineTo(to.x, to.y);
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(to.x, to.y, to.radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

/** The painted canvas as a hard black/white PNG data URL — null if untouched. */
export function maskPngFromCanvas(canvas) {
  if (!canvas || !canvas.width || !canvas.height) return null;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const src = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const out = document.createElement('canvas');
  out.width = canvas.width;
  out.height = canvas.height;
  const outCtx = out.getContext('2d');
  const dst = outCtx.createImageData(canvas.width, canvas.height);
  let painted = false;
  for (let i = 0; i < src.data.length; i += 4) {
    const on = src.data[i + 3] > 8;
    const v = on ? 255 : 0;
    if (on) painted = true;
    dst.data[i] = v;
    dst.data[i + 1] = v;
    dst.data[i + 2] = v;
    dst.data[i + 3] = 255;
  }
  if (!painted) return null;
  outCtx.putImageData(dst, 0, 0);
  return out.toDataURL('image/png');
}

export default function InpaintBrushEditor({
  src,
  alt = 'image',
  disabled = false,
  eraser = false,
  brushCss = 28,
  onDirty,
  canvasRef,
  tool = 'brush',
  onToolChange,
  onEraserChange,
  onBrushSizeChange,
}) {
  const imageRef = useRef(null);
  const localCanvasRef = useRef(null);
  const dragRef = useRef(null);
  /* The shape in progress lives in a ref (the pointer and keyboard handlers read
     it synchronously) and is mirrored into `preview` for the overlay. */
  const shapeRef = useRef(null);
  const [preview, setPreview] = useState(null);
  const onDirtyRef = useRef(onDirty);
  onDirtyRef.current = onDirty;
  const shapeTool = SHAPE_TOOLS.has(tool) ? tool : null;
  const cursorCss = useMemo(() => cssBrushCursor(brushCss, eraser), [brushCss, eraser]);

  const setCanvas = (node) => {
    localCanvasRef.current = node;
    if (typeof canvasRef === 'function') canvasRef(node);
    else if (canvasRef) canvasRef.current = node;
  };

  const fitCanvas = useCallback(() => {
    const image = imageRef.current;
    const canvas = localCanvasRef.current;
    if (!image || !canvas || !image.naturalWidth) return;
    if (canvas.width !== image.naturalWidth || canvas.height !== image.naturalHeight) {
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
    }
  }, []);

  const showShape = useCallback((shape) => {
    shapeRef.current = shape;
    const canvas = localCanvasRef.current;
    setPreview(shape && canvas ? { ...shape, w: canvas.width, h: canvas.height } : null);
  }, []);

  const cancelShape = useCallback(() => {
    const shape = shapeRef.current;
    showShape(null);
    if (shape?.pointerId != null) releaseCapture(shape, shape.pointerId);
  }, [showShape]);

  const commitShape = useCallback((shape) => {
    const ctx = localCanvasRef.current?.getContext('2d');
    if (!ctx) return;
    fillShape(ctx, shape, eraser);
    onDirtyRef.current?.(true);
  }, [eraser]);

  /** Close the polygon in progress: filled when it encloses something, dropped otherwise. */
  const closePolygon = useCallback(() => {
    const shape = shapeRef.current;
    if (shape?.kind !== 'polygon') return false;
    showShape(null);
    if (fillablePolygon(shape.points)) commitShape(shape);
    return true;
  }, [commitShape, showShape]);

  // A new image (or a fresh repair on the same one) starts from a blank mask.
  useEffect(() => {
    const canvas = localCanvasRef.current;
    if (canvas) canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
    onDirtyRef.current?.(false);
    cancelShape();
    fitCanvas();
  }, [src, fitCanvas, cancelShape]);

  // Another tool drops the shape in progress.
  useEffect(() => { cancelShape(); }, [tool, cancelShape]);

  const paint = useCallback((event) => {
    const canvas = localCanvasRef.current;
    if (!canvas || disabled) return;
    const point = canvasPoint(canvas, event, brushCss);
    if (!point) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const drag = dragRef.current;
    stroke(ctx, drag?.last || point, point, eraser);
    dragRef.current = { pointerId: event.pointerId, last: point, captureTarget: event.currentTarget };
    onDirtyRef.current?.(true);
  }, [brushCss, disabled, eraser]);

  const onPointerDown = useCallback((event) => {
    if (disabled || event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    if (!shapeTool) {
      event.currentTarget.setPointerCapture?.(event.pointerId);
      paint(event);
      return;
    }
    const canvas = localCanvasRef.current;
    const hit = canvas && canvasPoint(canvas, event, brushCss);
    if (!hit) return;
    const point = { x: hit.x, y: hit.y };
    if (shapeTool === 'polygon') {
      // One click per corner, no capture: the pointer is free between clicks.
      const shape = shapeRef.current?.kind === 'polygon' ? shapeRef.current : null;
      if (!shape) {
        showShape({ kind: 'polygon', points: [point], cursor: point, scale: hit.scale, lastClick: event.timeStamp });
        return;
      }
      const verdict = polygonClick(shape.points, point, CLOSE_CSS * hit.scale, event.timeStamp - shape.lastClick);
      if (verdict === 'close') { closePolygon(); return; }
      showShape({
        ...shape, cursor: point, lastClick: event.timeStamp,
        points: verdict === 'add' ? [...shape.points, point] : shape.points,
      });
      return;
    }
    event.currentTarget.setPointerCapture?.(event.pointerId);
    const held = { pointerId: event.pointerId, captureTarget: event.currentTarget, scale: hit.scale };
    showShape(shapeTool === 'lasso'
      ? { kind: 'lasso', points: [point], ...held }
      : { kind: shapeTool, start: point, end: point, square: event.shiftKey, ...held });
  }, [disabled, paint, shapeTool, brushCss, showShape, closePolygon]);

  const onPointerMove = useCallback((event) => {
    const drag = dragRef.current;
    if (drag) {
      if (drag.pointerId !== event.pointerId) return;
      event.preventDefault();
      paint(event);
      return;
    }
    const shape = shapeRef.current;
    const canvas = localCanvasRef.current;
    if (!shape || !canvas) return;
    if (shape.kind !== 'polygon' && shape.pointerId !== event.pointerId) return;
    const hit = canvasPoint(canvas, event, brushCss);
    if (!hit) return;
    const point = { x: hit.x, y: hit.y };
    if (shape.kind === 'polygon') { showShape({ ...shape, cursor: point }); return; }
    event.preventDefault();
    if (shape.kind === 'lasso') {
      if (distance(shape.points[shape.points.length - 1], point) < LASSO_STEP_CSS * hit.scale) return;
      showShape({ ...shape, points: [...shape.points, point] });
      return;
    }
    showShape({ ...shape, end: point, square: event.shiftKey });
  }, [paint, brushCss, showShape]);

  const endDrag = useCallback((event) => {
    const drag = dragRef.current;
    if (drag && drag.pointerId === event.pointerId) {
      dragRef.current = null;
      releaseCapture(drag, event.pointerId);
      return;
    }
    const shape = shapeRef.current;
    if (!shape || shape.kind === 'polygon' || shape.pointerId !== event.pointerId) return;
    showShape(null);
    releaseCapture(shape, event.pointerId);
    // Only a release fills: a cancelled pointer or a lost capture draws nothing.
    if (event.type !== 'pointerup') return;
    if (shape.kind === 'lasso') {
      if (fillablePolygon(shape.points)) commitShape(shape);
      return;
    }
    const canvas = localCanvasRef.current;
    const hit = canvas && canvasPoint(canvas, event, brushCss);
    const box = boxFromDrag(shape.start, hit ? { x: hit.x, y: hit.y } : shape.end, event.shiftKey);
    const min = MIN_BOX_CSS * shape.scale;
    if (box.w >= min && box.h >= min) commitShape({ kind: shape.kind, box });
  }, [brushCss, commitShape, showShape]);

  const onDoubleClick = useCallback(() => {
    // The second click of a double-click usually closed it already; this catches a wider one.
    if (shapeRef.current?.kind === 'polygon' && shapeRef.current.points.length >= 3) closePolygon();
  }, [closePolygon]);

  /* Photoshop shortcuts, only for a host that lets the editor change its tool.
     Window CAPTURE phase: an Escape or Enter spent on a shape stops here, before
     the dialog's own window listener (Escape = close) can see it. */
  useEffect(() => {
    if (!onToolChange) return undefined;
    const consume = (event) => { event.preventDefault(); event.stopPropagation(); };
    const onKey = (event) => {
      if (disabled) return;
      const shape = shapeRef.current;
      if (event.key === 'Shift') {
        if (shape && (shape.kind === 'rect' || shape.kind === 'ellipse')) {
          showShape({ ...shape, square: event.type === 'keydown' });
        }
        return;
      }
      if (event.type !== 'keydown') return;
      if (event.key === 'Escape') {
        if (shape) { consume(event); cancelShape(); }
        return;
      }
      if (isTypingTarget(event.target)) return;
      if (event.key === 'Enter') {
        if (shape?.kind === 'polygon') { consume(event); closePolygon(); }
        return;
      }
      const action = shortcutAction(event, tool);
      if (!action) return;
      consume(event);
      if (action.tool) onToolChange(action.tool);
      else if (action.eraser) onEraserChange?.(!eraser);
      else if (action.size) onBrushSizeChange?.(nextBrushSize(brushCss, action.size));
    };
    window.addEventListener('keydown', onKey, true);
    window.addEventListener('keyup', onKey, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      window.removeEventListener('keyup', onKey, true);
    };
  }, [onToolChange, onEraserChange, onBrushSizeChange, disabled, tool, eraser, brushCss,
    showShape, cancelShape, closePolygon]);

  return (
    <div className="relative inline-block max-h-[min(70vh,calc(100cqh_-_1.5rem))] max-w-[min(92vw,100cqw)] leading-none"
      role="group" aria-label="Repair brush"
      onClick={(event) => event.stopPropagation()}>
      {/* No object-fit class here: the element box already carries the
          intrinsic ratio, and a fitted box that differs from the element box is
          precisely the drift the canvas cannot see. */}
      <img ref={imageRef} src={src} alt={alt} draggable={false}
        onLoad={fitCanvas}
        onDragStart={(event) => event.preventDefault()}
        className="block max-h-[min(70vh,calc(100cqh_-_1.5rem))] max-w-[min(92vw,100cqw)] select-none" />
      <canvas ref={setCanvas}
        aria-label="Paint the area to repair"
        className="absolute inset-0 h-full w-full touch-none"
        style={{ cursor: disabled ? 'default' : shapeTool ? 'crosshair' : cursorCss, opacity: 0.65 }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onLostPointerCapture={endDrag}
        onDoubleClick={onDoubleClick} />
      {preview && (
        <svg aria-hidden="true" className="pointer-events-none absolute inset-0 h-full w-full"
          viewBox={`0 0 ${preview.w} ${preview.h}`} preserveAspectRatio="none">
          <ShapePreview preview={preview} erase={eraser} />
        </svg>
      )}
    </div>
  );
}
