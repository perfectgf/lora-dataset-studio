import assert from 'node:assert/strict';
import test from 'node:test';
import { render } from '../../../tests/support/mountJsx.mjs';

const { default: ResolutionSelector } = await import('./ResolutionSelector.jsx');

// Sizes the backend generates (lora_test_studio._aspect_dims) for each family's own rules:
// SDXL's long-side ceiling snapped to 64 px, Qwen-Image 2.1's 32 px grid, MOSS-Image's 4 MP.
// The selector must print these exact pixels, or the Studio promises a size it does not render.
const CASES = [
  { family: 'zimage', ratio: 'ultrawide', tier: 'standard', multiplier: 1, dims: [1520, 656] },
  { family: 'zimage', ratio: 'phone', tier: 'max', multiplier: 1.9, dims: [1312, 2912] },
  { family: 'krea', ratio: 'classictall', tier: 'hq', multiplier: 1.3, dims: [1328, 1664] },
  { family: 'sdxl', ratio: 'square', tier: 'hq', multiplier: 1.1, maxLongSide: 1024, dims: [1152, 1152] },
  { family: 'sdxl', ratio: 'ultrawide', tier: 'standard', multiplier: 1, maxLongSide: 1024, dims: [1024, 448] },
  { family: 'sdxl', ratio: 'phone', tier: 'fast', multiplier: 1.5, maxLongSide: 1024, dims: [704, 1536] },
  { family: 'sdxl', ratio: 'screen', tier: 'max', multiplier: 1.9, maxLongSide: 1024, dims: [1920, 1216] },
  { family: 'qwenimage21', ratio: 'square', tier: 'standard', multiplier: 1, multiple: 32, dims: [992, 992] },
  { family: 'qwenimage21', ratio: 'panorama', tier: 'hq', multiplier: 1.2, multiple: 32, dims: [1856, 928] },
  { family: 'qwenimage21', ratio: 'screentall', tier: 'max', multiplier: 1.9, multiple: 32, dims: [1824, 2912] },
  { family: 'moss', ratio: 'classic', tier: 'max', multiplier: 1.9, maxPixels: 2048 * 2048, dims: [2288, 1824] },
  { family: 'moss', ratio: 'photo', tier: 'standard', multiplier: 1, maxPixels: 2048 * 2048, dims: [1232, 816] },
];

test('the selector shows the size each family really generates', () => {
  for (const { family, ratio, tier, multiplier, maxLongSide, maxPixels, multiple, dims } of CASES) {
    const html = render(ResolutionSelector, {
      value: tier, aspectRatio: ratio, multiplier, maxLongSide, maxPixels, multiple,
    });
    const [w, h] = dims;
    // The readout names the selected tier's final size: "base → final" or "final · …".
    assert.match(html, new RegExp(`(→ |>)${w}×${h}( ·|<)`), `${family} ${ratio} ${tier} ×${multiplier}`);
  }
});
