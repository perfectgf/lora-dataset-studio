# MoBack for LDS

MoBack changes the background and light in a moving shot without a hand-drawn mask. The plugin runs locally. No subscription is required.

## Install

1. In [LoRA Dataset Studio](https://github.com/perfectgf/lora-dataset-studio), choose **Update & restart**. This release requires LDS 2026.11.16.4 or later.
2. Open **Plugins → All**, select **MoBack** and choose **Install**. Review the installation and restart LDS when idle. Subsequent versions appear in **Plugins → Updates**.
3. Set the ComfyUI folder and connection in **Settings → Local tools**. In **Studio → MoBack**, choose **Prepare nodes**, download the models for one precision and restart ComfyUI when idle. Press **Recheck**.
4. Choose an MP4 and a short range. For your first render try 49 frames, FP8 and a 720 px long edge. Choose **Text** and enter “Replace the background with a rooftop overlooking the city at sunset. Keep the subject and natural movement.” Select **Render with MoBack**, then compare and download the result.

## Editing

Open **Studio → MoBack** to edit an MP4. If a finished Studio clip offers a **MoBack** button you can also start there. Choose a continuous shot and describe its new surroundings and lighting. Guide the edit with text, one to three background pictures or one to three modified frames with distinct frame numbers. Studio can download the exact frame to edit. Load pictures from disk or the LDS Gallery.

The output covers the selected interval only, up to 241 frames per render. The long edge setting limits resolution without upscaling. The first audio track can be kept as AAC. Output uses a constant frame rate, so variable-rate phone footage can drift. Preview results in MoBack, download an MP4, or add a new clip to Video history when the source came from there. Source clips remain intact.

## Preparation

The demo used ComfyUI-MoBack 1.0.1 with Transformers 4.57.6, huggingface-hub 0.36.2 and tokenizers 0.22.2. Transformers 5.3.0 can raise StopIteration in Qwen3-VL when processing video. If versions conflict, use a separate ComfyUI environment with the tested versions. Keep your existing installation and point LDS to the separate one.

For a readable weight from another revision, choose **Keep backups and replace**. LDS checks the new file size and SHA-256 before switching. The old file stays under `ComfyUI/lds-model-backups`. Recheck to prepare any remaining files. Complete external model folders by hand. **Prepare nodes** downloads the original archive from the LDS mirror (about 765 KB) and verifies its SHA-256. If the mirror is offline, choose **Recheck** and retry later.

Use the preparation panel in Studio or Plugins → MoBack → Settings. Choose one precision. The FP8 set is about 52 GB and the BF16 set about 80 GB including the shared files. The panel checks the configured local ComfyUI folders, the loaded nodes and the selected loader entries. Downloads start only on request. Restart ComfyUI when idle and recheck after installing nodes.

- The [official ComfyUI nodes](https://github.com/ShaoDingBao/ComfyUI-MoBack) need an NVIDIA GPU with BF16 support. Memory defaults to Auto. Use a short clip and a small output first. Follow the upstream installation instructions when LDS cannot safely manage the ComfyUI Python environment.
- Put the matching [MoBack-Turbo experts and both query files](https://huggingface.co/ShaoDingBao/MoBack-Turbo) under `models/moback/MoBack-Turbo`. The loader also accepts expert files under `models/diffusion_models`.
- Use the complete [Qwen3-VL-8B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) folder under `models/text_encoders` or `models/LLM`. Put [wan_2.1_vae.safetensors](https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/tree/main/split_files/vae) or the official Wan2.1_VAE.pth under `models/vae`.
- MoBack uses ffmpeg from LDS or PATH. See [ffmpeg downloads](https://ffmpeg.org/download.html). No separate ffprobe is required.

The plugin owns its API, files, setup and completion handler. It submits one graph to the LDS queue per edit. A queue ID links each completion to its own files. Video history is an optional integration using the clip action and derived MP4 import. Closing the workspace leaves queued work intact. Use **Latest render** to return to the last job. **Compare with source** plays the matching section of the original Studio clip or the MP4 that is still open. The MoBack player controls both videos and plays the only audio.

MoBack results remain until removed. Removing one leaves the source, imported history clips and ComfyUI's own output files intact. Temporary source uploads are released on close or swept after six hours on a later visit.

## Credits and terms

[MoBack](https://orange-3dv-team.github.io/MoBack/) by the Orange 3DV team and collaborators. The LDS integration uses [ComfyUI-MoBack](https://github.com/ShaoDingBao/ComfyUI-MoBack) by Dingbao Shao and contributors. See LICENSE for the PolyForm Noncommercial 1.0.0 terms of the LDS plugin. The external tools and models have their own licenses. The plugin archive contains no weights.
