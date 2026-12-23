/* 📐 The markers the responsive probe measures the Test Studio by.
 *
 * Same contract as bankProbeMarkers.test.js: `scripts/responsiveProbe.mjs`
 * finds its surfaces by attribute, and these assertions keep the attributes
 * in place — the probe is the only thing that can SEE the layout, this file
 * only guarantees it is still looking at the right elements.
 *
 * First measured 2026-08-23: 48 violations on the first run (the bottom bar's
 * 27-px shortcut chips and its Generate button, at every width below lg), 0
 * after. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

const read = (rel) => fs.readFileSync(new URL(rel, import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const shell = read('./StudioShell.jsx');
const actionBar = read('./StudioActionBar.jsx');
const setup = read('./RunSetupPanel.jsx');
const picker = read('./LoraPicker.jsx');
const probe = read('../../../../scripts/responsiveProbe.mjs');

test('the Studio chrome and panels are marked for the responsive probe', () => {
  assert.match(shell, /<header data-probe-chrome="header"/);
  assert.match(actionBar, /<nav aria-label="Studio quick navigation" data-probe-chrome="action-bar"/);
  assert.match(setup, /data-probe-panel="setup"/);
  assert.match(picker, /data-probe-panel="picker"/);
});

test('the bottom bar is finger-sized below lg, untouched on a desktop', () => {
  // the shortcut chips and the Generate button both carry the pattern
  assert.equal((actionBar.match(/min-h-10 lg:min-h-0/g) || []).length, 2);
});

test('the probe reaches the Studio through its id-carrying route', () => {
  assert.match(probe, /'#\/dataset\/studio': \{/);
  // `#/dataset/studio/1` must land on the Studio spec, not on `#/datasets` and
  // not on nothing: the lookup is longest-prefix over segment boundaries.
  assert.match(probe, /const hashPath = \(\(args\.url\.split\('#'\)\[1\] \|\| '\/'\)\.split\('\?'\)\[0\]\);/);
  assert.match(probe, /return hashPath === p \|\| hashPath\.startsWith\(p \+ '\/'\);/);
  assert.match(probe, /\.sort\(\(a, b\) => b\.length - a\.length\)\[0\] \|\| null;/);
  // an unknown page is still measured at rest — never skipped silently
  assert.match(probe, /const pageSpec = \(route && PAGES\[route\]\) \|\| UNKNOWN_PAGE;/);
});

test('the shortcut state drives the bar the users drive', () => {
  assert.match(probe, /\{ name: 'shortcut', open: \['\[data-probe-chrome="action-bar"\] button'\] \}/);
});

test('the probe opens the VIDEO lane, and the tab whose grid lives deeper', () => {
  /* The lane is a tab: every run before this measured the Images lane and
     called the page clean, while the video panels had never been seen at
     360 px. The selectors are pinned on both sides — a renamed testid would
     otherwise put the lane back out of sight with the probe still green. */
  const lanes = read('../../../pages/StudioPage.jsx');
  const picker = read("../../../../../bundled/video/frontend/studio/video/VideoSourcePicker.jsx");
  assert.match(lanes, /data-testid=\{`studio-lane-\$\{id\}`\}/);
  assert.match(picker, /data-testid=\{`video-source-\$\{id\}`\}/);
  assert.match(probe, /\{ name: 'video', open: \['\[data-testid="studio-lane-video"\]'\] \}/);
  assert.match(probe, /\{ name: 'video-smooth', open: \['\[data-testid="studio-lane-video"\]', 'button:has-text\("Smooth"\)'\] \}/);
  assert.match(read("../../../../../bundled/video/frontend/studio/video/SmoothDialog.jsx"), /data-probe-chrome="smooth-dialog" data-probe-layer/);
  assert.match(lanes, /contributions\('studio.tab', 'studio'\)/);
  assert.match(probe, /'\[data-testid="video-source-gallery"\]'/);
  assert.match(probe, /'\[data-testid="video-source-clip"\]'/);
  // ⏭ Continue and the per-picture prompt segments: the probe clicks the
  // button by its text (twice, to stage two frames without a Gallery) and
  // the control is found by its testid — pinned on both sides, like ✨ Neural.
  const cards = read("../../../../../bundled/video/frontend/studio/video/VideoClipHistory.jsx");
  assert.match(cards, /<SkipForward aria-hidden="true" className="h-3\.5 w-3\.5" \/>Continue/);
  assert.match(probe, /\{ name: 'video-continue',/);
  assert.match(probe, /\{ name: 'video-batch-prompt',/);
  assert.match(probe, /'button:has-text\("Continue"\) >> nth=1'/);
  assert.match(read("../../../../../bundled/video/frontend/studio/video/VideoTestStudio.jsx"), /data-testid="video-prompt-mode"/);
});

test('the probe opens the 🌐 Civitai browser, whose action row grew a third button', () => {
  /*
   * Prompt batches expanded a card's action row from two buttons to three in a roughly 250px
   * column at 360px viewport width beside its thumbnail. No probe state opened the dialog, so the
   * row was never measured. Pin both access and markers: renaming the button could otherwise make
   * the surface unreachable while the probe stayed green.
   */
  const modal = read('./CivitaiBrowserModal.jsx');
  const button = read('./CivitaiBrowserButton.jsx');
  // The modal intentionally covers the page: mark it as an unbudgeted layer and name its panel for
  // fill measurements.
  assert.match(modal, /data-probe-layer data-probe-panel="civitai-browser"/);
  // Button text IS the probe selector.
  assert.match(button, /🌐 Civitai/);
  assert.match(probe, /\{ name: 'civitai', open: \['button:has-text\("🌐 Civitai"\)'\] \}/);
});

test('the probe opens the ✨ neural render dialog, and the dialog outranks the bar it opens over', () => {
  /* This dialog carried `data-probe-layer` from the day it shipped and was
     never measured once: no state OPENED it, and the probe skips — silently,
     as a coverage line — what it cannot open. It went out at z-50 over an
     action bar at z-[9960]. Measured at 360 px on 2026-09-03, reported from a
     phone: ✨ Render sat INSIDE the viewport, so any "is it visible" check
     passed, while elementFromPoint at its centre returned a pill of the bar.

     The four assertions are one chain: the button the probe clicks really
     carries that title, the probe really clicks it, the dialog really wins the
     stacking contest against the bar, and it really caps its own height. Break
     any link and this fails instead of the phone. */
  const history = read("../../../../../bundled/video/frontend/studio/video/VideoClipHistory.jsx");
  const dialog = read("../../../../../bundled/dlss5/frontend/NeuralRenderDialog.jsx");
  assert.match(history, /title="Re-render this clip with DLSS 5 Neural Rendering/);
  assert.match(probe, /'button\[title\*="DLSS 5 Neural"\]'/);

  const barZ = Number(actionBar.match(/fixed bottom-0[^"]*\bz-\[(\d+)\]/)[1]);
  const dialogZ = Number(dialog.match(/fixed inset-0 z-\[(\d+)\]/)[1]);
  assert.ok(dialogZ > barZ,
    `the dialog (z-${dialogZ}) must sit above the Studio action bar (z-${barZ})`);

  // Every other dialog in the app caps its height and scrolls; this one did not.
  assert.match(dialog, /max-h-\[90vh\][\s\S]{0,80}overflow-y-auto/);
  // …and its footer stays put, because the dials above it are long on a phone.
  assert.match(dialog, /sticky bottom-0/);
});
