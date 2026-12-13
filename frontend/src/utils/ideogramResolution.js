// Ideogram 4.6 canvas for Text to image: the official templates' Resolution Selector
// (megapixels × 1024², each side rounded to a multiple of 32), at 1, 2, 3 or 4 MP.
// 2 MP is the official default; 4 MP still keeps type crisp. The multiplier scales
// both sides like every Studio size. Keep in step with the server's ideogram dims.
export const IDEOGRAM_TIERS = [
  { value: 'fast', label: '1 MP', megapixels: 1 },
  { value: 'standard', label: '2 MP', megapixels: 2 },
  { value: 'hq', label: '3 MP', megapixels: 3 },
  { value: 'max', label: '4 MP', megapixels: 4 },
];
// Every Studio format, by the ResolutionSelector name and by its W:H key.
const RATIOS = {
  square: [1, 1], landscape: [4, 3], portrait: [3, 4], widescreen: [16, 9],
  tall: [9, 16], photo: [3, 2], phototall: [2, 3], ultrawide: [21, 9],
  classic: [5, 4], classictall: [4, 5], screen: [16, 10], screentall: [10, 16],
  phone: [9, 20], panorama: [2, 1],
  '1:1': [1, 1], '4:3': [4, 3], '3:4': [3, 4], '16:9': [16, 9], '9:16': [9, 16],
  '5:4': [5, 4], '4:5': [4, 5], '3:2': [3, 2], '2:3': [2, 3], '16:10': [16, 10],
  '10:16': [10, 16], '21:9': [21, 9], '9:20': [9, 20], '2:1': [2, 1],
};

/** [width, height] of a ratio given by name, as 'W:H', or as a [w, h] pair. */
function ratioOf(aspect) {
  if (Array.isArray(aspect) && aspect.length === 2 && aspect.every((v) => Number(v) > 0)) {
    return aspect.map(Number);
  }
  if (RATIOS[aspect]) return RATIOS[aspect];
  const match = /^(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)$/.exec(String(aspect || ''));
  return match && Number(match[1]) > 0 && Number(match[2]) > 0
    ? [Number(match[1]), Number(match[2])] : RATIOS.square;
}

export function ideogramDimensions(aspect = 'square', tier = 'standard', multiplier = 1) {
  const [rw, rh] = ratioOf(aspect);
  const value = Number(multiplier);
  const m = Number.isFinite(value) ? Math.max(1, Math.min(1.9, value)) : 1;
  const megapixels = (IDEOGRAM_TIERS.find((item) => item.value === tier) || IDEOGRAM_TIERS[1]).megapixels;
  const scale = Math.sqrt((megapixels * m ** 2 * 1024 * 1024) / (rw * rh));
  return [rw * scale, rh * scale].map((side) => Math.min(8192, Math.max(32, Math.round(side / 32) * 32)));
}
