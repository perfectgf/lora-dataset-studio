"""The ComfyUI graph of one panorama, on nodes that ship with ComfyUI."""
from __future__ import annotations

from . import recipe

NODES = frozenset({
    'UNETLoader', 'CLIPLoader', 'VAELoader', 'CLIPTextEncode', 'EmptyFlux2LatentImage', 'ManualSigmas',
    'KSamplerSelect', 'RandomNoise', 'BasicGuider', 'SamplerCustomAdvanced', 'LatentCut', 'LatentConcat',
    'VAEDecode', 'VAEDecodeTiled', 'SaveImage', 'LoadImage', 'VAEEncode', 'ReferenceLatent',
})
# Decoding the whole canvas at once takes about 27 GB of graphics memory; in tiles, about 5.
WHOLE_DECODE_GB = 30
_TILE, _TILE_OVERLAP = 1024, 256


def _node(kind, **inputs):
    return {'class_type': kind, 'inputs': inputs}


def panorama(files, text, seed, prefix, *, photos=(), whole=False):
    """From noise to the decoded canvas, still wider than the panorama: ``pictures.close_ring`` finishes it.

    ``photos`` are names in ComfyUI's input folder; the first one is straight ahead.
    """
    graph = {
        '1': _node('UNETLoader', unet_name=files['model'], weight_dtype='default'),
        '2': _node('CLIPLoader', clip_name=files['text_encoder'], type='flux2', device='default'),
        '3': _node('VAELoader', vae_name=files['vae']),
        '4': _node('CLIPTextEncode', clip=['2', 0], text=text),
    }
    told = ['4', 0]
    for index, name in enumerate(photos):
        load, encode, tell = (str(20 + 3 * index + step) for step in range(3))
        graph[load] = _node('LoadImage', image=name)
        graph[encode] = _node('VAEEncode', pixels=[load, 0], vae=['3', 0])
        graph[tell] = _node('ReferenceLatent', conditioning=told, latent=[encode, 0])
        told = [tell, 0]
    levels = ', '.join(f'{sigma:.8f}' for sigma in recipe.sigmas(bool(photos)))
    graph.update({
        '5': _node('EmptyFlux2LatentImage', width=recipe.WIDTH + recipe.OVERLAP, height=recipe.HEIGHT, batch_size=1),
        '6': _node('ManualSigmas', sigmas=levels),
        '7': _node('KSamplerSelect', sampler_name='euler'),
        '8': _node('RandomNoise', noise_seed=seed),
        '9': _node('BasicGuider', model=['1', 0], conditioning=told),
        '10': _node('SamplerCustomAdvanced', noise=['8', 0], guider=['9', 0], sampler=['7', 0],
                    sigmas=['6', 0], latent_image=['5', 0]),
    })
    # The decoder looks around each pixel, so both edges are shown what lies across the seam.
    around = recipe.CONTEXT // recipe.TOKEN
    end, start = recipe.WIDTH // recipe.TOKEN, recipe.OVERLAP // recipe.TOKEN
    graph.update({
        '11': _node('LatentCut', samples=['10', 0], dim='x', index=end - around, amount=around),
        '12': _node('LatentCut', samples=['10', 0], dim='x', index=start, amount=around),
        '13': _node('LatentConcat', samples1=['11', 0], samples2=['10', 0], dim='x'),
        '14': _node('LatentConcat', samples1=['13', 0], samples2=['12', 0], dim='x'),
        '15': (_node('VAEDecode', samples=['14', 0], vae=['3', 0]) if whole else
               _node('VAEDecodeTiled', samples=['14', 0], vae=['3', 0], tile_size=_TILE, overlap=_TILE_OVERLAP,
                     temporal_size=64, temporal_overlap=8)),
        '16': _node('SaveImage', images=['15', 0], filename_prefix=prefix),
    })
    return graph
