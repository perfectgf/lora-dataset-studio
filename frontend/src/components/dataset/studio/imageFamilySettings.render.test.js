import assert from 'node:assert/strict';
import test from 'node:test';
import { createElement, render } from '../../../../tests/support/mountJsx.mjs';
import { MemoryRouter } from 'react-router';

const { default: StudioGenerationSettings } = await import('./StudioGenerationSettings.jsx');
const { default: ComparisonStudio } = await import('./ComparisonStudio.jsx');
const { default: StudioPreflightBanner } = await import('./StudioPreflightBanner.jsx');
const { default: StudioModelDownloads } = await import('./StudioModelDownloads.jsx');
const { CapabilitiesContext } = await import('../../../context/CapabilitiesContext.jsx');
const renderComparison = (props) => render(() => createElement(MemoryRouter, null,
  createElement(ComparisonStudio, props)));

const renderRepairs = (comfyui, readiness) => render(() => createElement(MemoryRouter, null,
  createElement(CapabilitiesContext.Provider, { value: { known: true, caps: { comfyui } } },
    createElement(StudioModelDownloads, { readiness }))));

test('Studio separates the live API from the folder needed for local downloads', () => {
  const readiness = { family: 'zimage', label: 'Z-Image', downloads: [
    { action: 'studio_zimage_vae', label: 'VAE', filename: 'ae.safetensors' }] };
  const badFolder = renderRepairs({ reachable: true, dir_valid: false }, readiness);
  assert.match(badFolder, /href="#\/setup\?step=comfyui"/);
  assert.match(badFolder, /<button[^>]*\sdisabled=""[^>]*>Download VAE</);
  const stopped = renderRepairs({ reachable: false, dir_valid: true }, readiness);
  assert.match(stopped, /href="#\/setup\?step=comfyui"/);
  assert.match(stopped, /<button(?![^>]*\sdisabled=)[^>]*>Download VAE</);
  const waiting = renderRepairs({ reachable: false, dir_valid: true, hint: 'Slow node check.' }, null);
  assert.match(waiting, /Slow node check/);
  assert.match(waiting, /Check ComfyUI and models again/);
  assert.equal(renderRepairs({ reachable: true, dir_valid: false }, { models_ready: true }), '');
});

test('a protected file selection stays visible even when the resolver offers no download', () => {
  const html = renderRepairs({ reachable: true, dir_valid: true }, {
    family: 'qwenimage21', pin_warnings: [{ slot: 'vae', message: 'Choose a different VAE.' }],
  });
  assert.match(html, /Choose a different VAE/);
  assert.ok(html.includes('href="#/settings/engines?focus=studio-models"'));
  assert.doesNotMatch(html, /Download missing models/);
});

test('the negative prompt control renders only when the server says the pipeline applies it', () => {
  const original = globalThis.localStorage;
  globalThis.localStorage = { getItem: (key) => key.endsWith('sec_negative') ? 'true' : null };
  try {
    for (const family of ['anima', 'qwenimage21']) {
      const html = render(StudioGenerationSettings, { family, capabilities: { negative_prompt: true } });
      assert.match(html, /aria-label="Negative prompt"/);
    }
    for (const family of ['flux', 'flux2klein', 'zimage']) {
      const html = render(StudioGenerationSettings, { family, capabilities: { negative_prompt: false } });
      assert.doesNotMatch(html, /aria-label="Negative prompt"/);
    }
  } finally { globalThis.localStorage = original; }
});

test('SDXL shows the real preset and keeps a cleared or Anime negative empty', () => {
  const original = globalThis.localStorage;
  const capabilities = { negative_prompt: true, negative_prompt_default: 'manga, drawing' };
  const props = { family: 'sdxl', capabilities, cfgs: [4] };
  const negativeText = (html) => html.match(/<textarea[^>]*aria-label="Negative prompt"[^>]*>(.*?)<\/textarea>/s)?.[1];
  try {
    const saved = new Map();
    globalThis.localStorage = { getItem: (key) => saved.get(key) ?? null };
    assert.equal(negativeText(render(StudioGenerationSettings, props)), 'manga, drawing');
    saved.set('studioGen_negative', '');
    assert.equal(negativeText(render(StudioGenerationSettings, props)), '');
    saved.set('studioGenComp_sdxl_negative', 'photo edit');
    const selection = [
      { dataset_id: 1, checkpoint: 'a.safetensors', family: 'sdxl', subject_type: 'human' },
      { dataset_id: 2, checkpoint: 'b.safetensors', family: 'sdxl', subject_type: 'anime' },
    ];
    const compare = () => renderComparison({ selection, runType: 'sdxl', generationCapabilities: capabilities });
    assert.equal(negativeText(compare()), '');
    selection[1].subject_type = 'human';
    assert.equal(negativeText(compare()), 'photo edit');
  } finally { globalThis.localStorage = original; }
});

test('comparison displays its actual family and selected model defaults', () => {
  const html = renderComparison({
    selection: [
      { dataset_id: 1, checkpoint: 'first.safetensors', family: 'qwenimage21' },
      { dataset_id: 2, checkpoint: 'second.safetensors', family: 'qwenimage21' },
    ],
    runType: 'qwenimage21',
    baseModels: [{ filename: 'qwen-base.safetensors', label: 'Qwen base' }],
    modelDefaults: { 'qwen-base.safetensors': { cfg: 4, steps: 30 } },
    axes: { cfg_choices: [3, 4, 5], steps_choices: [20, 30, 40], default_cfg: 4, default_steps: 30 },
    generationCapabilities: { negative_prompt: true },
  });
  assert.match(html, /Base model \(Qwen-Image 2\.1\)/);
  assert.match(html, /CFG \(multi\) — default 4/);
  assert.match(html, /Steps \(multi\) — default 30/);
  assert.match(html, /Prompt \(optional\)/);
});

test('a model settings failure disables both comparison launch buttons and explains why', () => {
  const html = renderComparison({
    selection: [
      { dataset_id: 1, checkpoint: 'first.safetensors', family: 'anima' },
      { dataset_id: 2, checkpoint: 'second.safetensors', family: 'anima' },
    ], runType: 'anima', settingsError: 'Anima is unavailable on this server.',
  });
  assert.match(html, /Anima is unavailable on this server/);
  const runButtons = html.match(/<button[^>]*>🚀 Run the test<\/button>/g) || [];
  assert.equal(runButtons.length, 2);
  assert.ok(runButtons.every((button) => button.includes('disabled')));
});

test('a configured missing base is shown and blocks comparison instead of selecting an alternative', () => {
  const html = renderComparison({
    selection: [
      { dataset_id: 1, checkpoint: 'first.safetensors', family: 'anima' },
      { dataset_id: 2, checkpoint: 'second.safetensors', family: 'anima' },
    ], runType: 'anima', defaultModel: 'missing-configured.safetensors',
    baseModels: [{ filename: 'another.safetensors', label: 'Another base' }],
  });
  assert.match(html, /Base model unavailable: missing-configured\.safetensors/);
  assert.match(html, /value="missing-configured\.safetensors" selected=""/);
  assert.ok(html.includes('href="#/settings/engines?focus=studio-models"'));
  assert.doesNotMatch(html, /Download missing models/);
  const runButton = html.match(/<button[^>]*aria-label="Run the test"[^>]*>/)?.[0];
  assert.ok(runButton?.includes('disabled'));
});

test('invalid model configuration blocks comparison even when another model is installed', () => {
  const html = renderComparison({
    selection: [
      { dataset_id: 1, checkpoint: 'first.safetensors', family: 'anima' },
      { dataset_id: 2, checkpoint: 'second.safetensors', family: 'anima' },
    ], runType: 'anima',
    baseModels: [{ filename: 'another.safetensors', label: 'Another base' }],
    generationReadiness: { config_error: 'The selected model is outside the configured folders.' },
  });
  assert.match(html, /The selected model is outside the configured folders/);
  assert.ok(html.includes('href="#/settings/engines?focus=studio-models"'));
  const runButtons = html.match(/<button[^>]*>🚀 Run the test<\/button>/g) || [];
  assert.equal(runButtons.length, 2);
  assert.ok(runButtons.every((button) => button.includes('disabled')));
});

test('new-family missing files link to their install controls and identify core nodes accurately', () => {
  const html = render(() => createElement(MemoryRouter, null, createElement(StudioPreflightBanner, { missing: {
    family: 'anima', files: [{ path: 'models/diffusion_models/anima.safetensors', kind: 'diffusion model' }],
    nodes: ['AnimaTokenizer'], node_packs: [{ class_type: 'AnimaTokenizer', pack: 'ComfyUI', core: true }],
  } })));
  assert.match(html, /Anima test pipeline/);
  assert.ok(html.includes('href="#/settings/engines?focus=studio-models"'));
  assert.match(html, /Missing ComfyUI node/);
  assert.doesNotMatch(html, /Missing custom node/);
  assert.match(html, /Fix missing ComfyUI nodes/);
  assert.match(html, /Check nodes again/);
});

test('Krea files that Setup installs point at Setup instead of asking for a manual copy', () => {
  const html = render(() => createElement(MemoryRouter, null, createElement(StudioPreflightBanner, { missing: {
    family: 'krea', nodes: [], files: [{ path: 'models/diffusion_models/krea/krea2_turbo_fp8_scaled.safetensors',
      kind: 'diffusion model', setup_action: 'krea_model' }],
  } })));
  assert.match(html, /Setup installs them at/);
  assert.match(html, /href="#\/setup\?step=install"/);
  assert.match(html, /krea2_turbo_fp8_scaled\.safetensors/);
});

test('missing nodes remain actionable when all model files are present', () => {
  const html = renderComparison({
    selection: [{ dataset_id: 1, checkpoint: 'first.safetensors', family: 'qwenimage21' }],
    runType: 'qwenimage21',
    generationReadiness: { label: 'Qwen-Image 2.1', models_ready: true, downloads: [],
      missing_nodes: ['TextEncodeQwenImage21'] },
  });
  assert.match(html, /TextEncodeQwenImage21/);
  assert.match(html, /Fix missing ComfyUI nodes/);
  assert.match(html, /Check nodes again/);
  assert.doesNotMatch(html, /Download missing models/);
  const runButtons = html.match(/<button[^>]*>🚀 Run the test<\/button>/g) || [];
  assert.equal(runButtons.length, 2);
  assert.ok(runButtons.every((button) => button.includes('disabled')));
});

test('missing Qwen files offer in-place downloads and keep generation blocked until all files exist', () => {
  const html = renderComparison({
    selection: [
      { dataset_id: 1, checkpoint: 'first.safetensors', family: 'qwenimage21' },
      { dataset_id: 2, checkpoint: 'second.safetensors', family: 'qwenimage21' },
    ], runType: 'qwenimage21', defaultModel: 'qwen-base.safetensors',
    baseModels: [{ filename: 'qwen-base.safetensors', label: 'Qwen base' }],
    generationReadiness: { label: 'Qwen-Image 2.1', models_ready: false, downloads: [
      { action: 'studio_qwenimage21_text_encoder', label: 'Text encoder',
        filename: 'qwen-encoder.safetensors', size_bytes: 9_000_000_000 },
      { action: 'studio_qwenimage21_vae', label: 'VAE', filename: 'qwen-vae.safetensors' },
    ] },
  });
  assert.match(html, /Download Text encoder/);
  assert.match(html, /Download VAE/);
  assert.match(html, /qwen-encoder.safetensors/);
  assert.match(html, /Check installed files again/);
  const runButtons = html.match(/<button[^>]*>🚀 Run the test<\/button>/g) || [];
  assert.equal(runButtons.length, 2);
  assert.ok(runButtons.every((button) => button.includes('disabled')));
});
