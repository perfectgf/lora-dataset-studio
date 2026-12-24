const CHAPTER = 'panorama_360.guide'

export const GUIDE = {
  chapters: [{ id: CHAPTER, title: '360° Panorama',
    description: 'Turn a description, photos or both into a place you can look around in.' }],
  sections: [
    { chapter: CHAPTER, anchor: 'make-a-panorama', markdown: `## Make a panorama

Open **360° Panorama** from the navigation. Describe a place, add up to four photos of it, or do both, then press **Generate**.

**Describe the place** in the order you would look at it: what it is, then what is ahead, to the right, behind, to the left, overhead and underfoot. One sentence for each, with its materials, colours and light, gives the best result.

**Photos** become part of the panorama. The first one is straight ahead, and the model places the others where they belong. Press **Put ahead** on another photo to change that. With photos, describe what they do not show. To start from a picture of the **Gallery**, open it there and press **360° Panorama**. On a 16 GB card, the makers of Iris-360 advise three photos at most.

**No people** tells the model that the place is empty. Untick it when your description has people in it.

**Seed** is the starting noise. Leave it empty for a new panorama each time; the same seed, description and photos give the same panorama again.` },
    { chapter: CHAPTER, anchor: 'look-around-and-keep-it', markdown: `## Look around and keep it

Drag the panorama to look around. Use the wheel or two fingers to zoom. From the keyboard, use the arrow keys, **+** and **-**.

**Download** saves the full 3200 × 1600 picture. The file says that it is a full sphere, so 360° viewers open it as one. Panoramas stay on this page until you remove them; a removed one goes to the LDS trash.

**Download GIF** saves one full turn, in a loop, for the places where a 360° viewer is not an option. It stays under 10 MB, so you can send it almost anywhere. The first time takes a few seconds.

With an up-to-date LDS, each finished panorama is also in the **Gallery**, in a dataset named *360° Panorama*. Open it there and press **Look around**. That is a second copy: removing one leaves the other.` },
    { chapter: CHAPTER, anchor: 'models', markdown: `## Models

Everything runs in your own ComfyUI, version 0.27 or newer, on nodes that ship with it; nothing is uploaded and no custom node is installed. If you do not have ComfyUI yet, **Setup** helps you install it. An NVIDIA card with 16 GB is recommended. The missing files are installed from the page or from **Plugins → 360° Panorama → Settings**, and files that are already there are reused.

| Model | Job | Size | Licence |
|---|---|---|---|
| Iris-360 Fast | Makes the panorama in 8 steps | 9.19 GB | Iris 360 DEV and FLUX non-commercial licences |
| Qwen3 8B | Reads your description; shared with FLUX.2 Klein 9B | 8.66 GB | See the model page |
| FLUX.2 VAE | Turns photos and panoramas into what the model works on; shared with FLUX.2 Klein | 336 MB | See the model page |

Iris-360 is made by Speridlabs and downloaded from their own page. LDS writes it as the single file ComfyUI loads, \`iris-360-fast-int8.safetensors\` in \`models/diffusion_models\`, without changing its weights. Removing the plugin leaves this file there.` },
  ],
}
