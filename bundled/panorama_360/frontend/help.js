import { action } from '@lds/plugin-sdk/help'

const CHAPTER = 'panorama_360.guide'
const WORDS = ['360', 'panorama', 'panoramic', 'equirectangular', 'sphere', 'skybox', 'hdri', 'vr', 'iris', 'iris-360']

export const HELP = [
  action('panorama-360', 'Make a 360° panorama',
    [...WORDS, 'look around', 'place', 'environment', 'surroundings', 'photos'],
    '/panorama-360', CHAPTER, 'make-a-panorama'),
  action('panorama-360-setup', 'Prepare 360° Panorama', [...WORDS, 'install', 'models', 'comfyui'],
    '/plugins/panorama_360/settings', CHAPTER, 'models'),
]
