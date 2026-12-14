import assert from 'node:assert/strict';
import test from 'node:test';
import { defaultExtendMargins, extendMargins, readIdeogramWorkspace } from './ideogramWorkspace.js';

// Measured on 14/12/2026: Extend's zoom out on every side repeated the subject in the new
// space (5 renders in 18), growing to 16:9 around the center never did (0 in 18).
const picture = { id: 'a'.repeat(64), width: 832, height: 1248 };
const saved = (extra) => ({ mode: 'edit', operation: 'extend', references: [picture], ...extra });
const zero = { extend_top: 0, extend_bottom: 0, extend_left: 0, extend_right: 0 };

test('a new workspace starts Extend by growing the picture to 16:9 around its center', () => {
  const state = readIdeogramWorkspace({});
  assert.equal(state.extend_by, 'format');
  assert.equal(state.extend_format, '16:9');
  assert.equal(state.anchor, 'center');
  assert.deepEqual(extendMargins(readIdeogramWorkspace(saved({})), picture),
    { extend_top: 0, extend_bottom: 0, extend_left: 693, extend_right: 694 });
});

test('a workspace saved before moves once to the format when its margins were never set by hand', () => {
  for (const margins of [zero, defaultExtendMargins(picture.width, picture.height)]) {
    const state = readIdeogramWorkspace(saved({ extend_by: 'margins', ...margins }));
    assert.equal(state.extend_by, 'format');
    assert.equal(state.extend_format, '16:9');
    assert.equal(state.extend_start, 'format');
  }
});

test('margins set by hand and a format chosen by the user stay as they were', () => {
  const typed = readIdeogramWorkspace(saved({ extend_by: 'margins', ...zero, extend_left: 100, extend_right: 100 }));
  assert.equal(typed.extend_by, 'margins');
  assert.equal(typed.extend_left, 100);
  const chosen = readIdeogramWorkspace(saved({ extend_by: 'format', extend_format: '4:3', anchor: 'left' }));
  assert.deepEqual([chosen.extend_by, chosen.extend_format, chosen.anchor], ['format', '4:3', 'left']);
});

test('after the move, a return to the zoom out is the user\'s choice and stays', () => {
  const moved = readIdeogramWorkspace(saved({ extend_by: 'margins', ...zero }));
  const back = JSON.parse(JSON.stringify({ ...moved, extend_by: 'margins' }));
  assert.equal(readIdeogramWorkspace(back).extend_by, 'margins');
  const zoomOut = { ...back, ...defaultExtendMargins(picture.width, picture.height) };
  assert.equal(readIdeogramWorkspace(zoomOut).extend_by, 'margins');
});
