# 360° Panorama

Turn a description, up to four photos or both into a 360° panorama you can look around in, on your own computer.

Describe a place, or add photos of it: the first one is straight ahead and the model places the others. The result
is a 3200 × 1600 equirectangular picture whose left and right edges meet. Look around in it on the page, and
download a file that 360° viewers open as a full sphere, or one full turn as a looping GIF under 10 MB.

In the LDS Gallery, **360° Panorama** under a picture makes it the first photo of a new panorama. Under a panorama,
**Look around** opens it there.

## Models

The graph runs on nodes that ship with ComfyUI 0.27 or newer. Only weights are installed, and files that are
already there are reused.

| Model | Job | Licence |
|---|---|---|
| [Iris-360 Fast](https://huggingface.co/speridlabs/iris-360) by Speridlabs | Makes the panorama in 8 steps | Iris 360 DEV Noncommercial Open Weights License and FLUX Non-Commercial License |
| [Qwen3 8B](https://huggingface.co/Comfy-Org/vae-text-encorder-for-flux-klein-9b) | Reads the description; the text encoder of FLUX.2 Klein 9B | See the model page |
| [FLUX.2 VAE](https://huggingface.co/Comfy-Org/vae-text-encorder-for-flux-klein-9b) | Encodes photos, decodes the panorama | See the model page |

LDS ships neither the weights nor Speridlabs' code. The four published files are downloaded from their page at a
fixed revision, checked against their published fingerprints, and written as the one file ComfyUI loads:
`models/diffusion_models/iris-360-fast-int8.safetensors`. Layers are renamed and joined; no weight is recomputed.
Removing the plugin leaves this file there.

## How a panorama is made

1. Photos are turned upright, converted to sRGB and framed to the nearest shape the model takes.
2. Eight steps draw a canvas that runs 32 pixels past its right edge.
3. The decoder is shown 256 pixels from across the seam on both sides. Cards under 30 GB decode in tiles, each with a
   tone of its own, so the tone of the two edges is evened first; then what was drawn past the right edge is faded
   into the left one.

Each panorama is one job of LDS's own GPU queue. Panoramas stay in the plugin's data folder; removing one sends it
to the LDS trash. The LDS Gallery gets its own copy of each finished one, in a dataset named *360° Panorama*; an LDS
that is too old for that keeps them on the plugin's page only.
