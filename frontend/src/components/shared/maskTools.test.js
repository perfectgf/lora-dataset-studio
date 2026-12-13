/**
 * The geometry and key map of the repair mask's selection tools. The canvas
 * work itself (fill, overlay, pointer capture) runs in the browser; what is
 * pinned here is every decision those handlers delegate to a pure helper.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  boxFromDrag, fillablePolygon, isTypingTarget, nextBrushSize, pathData, polygonClick,
  shortcutAction,
} from './maskTools.js';

const square = [{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 100, y: 100 }];

test('a polygon closes on its first point, or on a quick second click at the last one', () => {
  assert.equal(polygonClick([], { x: 5, y: 5 }, 8), 'add');
  assert.equal(polygonClick(square, { x: 3, y: -4 }, 8), 'close');
  // A two-corner path cannot close: the click near the start is a new corner.
  assert.equal(polygonClick(square.slice(0, 2), { x: 3, y: 4 }, 8), 'add');
  assert.equal(polygonClick(square, { x: 101, y: 99 }, 8, 200), 'close');
  assert.equal(polygonClick(square, { x: 101, y: 99 }, 8, 900), 'ignore');
  assert.equal(polygonClick(square, { x: 50, y: 80 }, 8, 100), 'add');
});

test('only a shape that encloses something is filled', () => {
  assert.ok(fillablePolygon(square));
  assert.ok(!fillablePolygon(square.slice(0, 2)));
  assert.ok(!fillablePolygon([{ x: 0, y: 0 }, { x: 5, y: 5 }, { x: 10, y: 10 }]), 'collinear');
});

test('a drag box is normalised, and Shift makes it a square toward the pointer', () => {
  assert.deepEqual(boxFromDrag({ x: 50, y: 40 }, { x: 10, y: 100 }), { x: 10, y: 40, w: 40, h: 60 });
  assert.deepEqual(boxFromDrag({ x: 50, y: 40 }, { x: 10, y: 100 }, true), { x: -10, y: 40, w: 60, h: 60 });
  assert.deepEqual(boxFromDrag({ x: 0, y: 0 }, { x: 30, y: -10 }, true), { x: 0, y: -30, w: 30, h: 30 });
});

test('Photoshop letters pick the tools; Shift switches inside L and M', () => {
  const key = (k, extra = {}) => ({ key: k, ...extra });
  assert.deepEqual(shortcutAction(key('b'), 'lasso'), { tool: 'brush' });
  assert.deepEqual(shortcutAction(key('l'), 'brush'), { tool: 'lasso' });
  assert.deepEqual(shortcutAction(key('L', { shiftKey: true }), 'lasso'), { tool: 'polygon' });
  assert.deepEqual(shortcutAction(key('L', { shiftKey: true }), 'polygon'), { tool: 'lasso' });
  assert.deepEqual(shortcutAction(key('l'), 'polygon'), { tool: 'polygon' }, 'L keeps the current lasso');
  assert.deepEqual(shortcutAction(key('L', { shiftKey: true }), 'ellipse'), { tool: 'polygon' },
    'from another tool, Shift+L is the polygonal lasso its button names');
  assert.deepEqual(shortcutAction(key('m'), 'brush'), { tool: 'rect' });
  assert.deepEqual(shortcutAction(key('M', { shiftKey: true }), 'rect'), { tool: 'ellipse' });
  assert.deepEqual(shortcutAction(key('e'), 'brush'), { eraser: true });
  assert.equal(shortcutAction(key('l', { ctrlKey: true }), 'brush'), null);
  assert.equal(shortcutAction(key('x'), 'brush'), null);
});

test('[ and ] resize the brush, also through AltGr and on the keys right of P', () => {
  assert.deepEqual(shortcutAction({ key: '[' }, 'brush'), { size: -1 });
  assert.deepEqual(shortcutAction({ key: ']', ctrlKey: true, altKey: true }, 'brush'), { size: 1 });
  assert.deepEqual(shortcutAction({ key: 'Dead', code: 'BracketLeft' }, 'brush'), { size: -1 });
  assert.equal(nextBrushSize(28, 1), 34);
  assert.equal(nextBrushSize(8, -1), 8);
  assert.equal(nextBrushSize(120, 1), 120);
  assert.equal(nextBrushSize(10, -1) % 2, 0, 'stays on the slider grid');
});

test('a key typed into a text field is never a shortcut', () => {
  assert.ok(isTypingTarget({ tagName: 'INPUT', type: 'text' }));
  assert.ok(isTypingTarget({ tagName: 'TEXTAREA' }));
  assert.ok(isTypingTarget({ tagName: 'DIV', isContentEditable: true }));
  assert.ok(!isTypingTarget({ tagName: 'INPUT', type: 'range' }));
  assert.ok(!isTypingTarget({ tagName: 'BUTTON' }));
  assert.ok(!isTypingTarget(null));
});

test('the preview path closes only when asked', () => {
  assert.equal(pathData(square.slice(0, 2)), 'M0.0 0.0 L100.0 0.0');
  assert.equal(pathData(square, true), 'M0.0 0.0 L100.0 0.0 L100.0 100.0 Z');
});
