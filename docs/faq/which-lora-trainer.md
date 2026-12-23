# Train a LoRA on the same photos with AI Toolkit and Fizgig
<!-- description: Train on the same photos with AI Toolkit and Fizgig in LoRA Dataset Studio. Reuse training presets and compare LoRA checkpoints at a fixed seed. -->

**With the LoRA Dataset Studio (LDS) [member update](../../README.md#latest-member-updates), you can train a LoRA on your own photos with [AI Toolkit](https://github.com/ostris/ai-toolkit) and [Fizgig](https://github.com/shootthesound/Fizgig), then compare the results in your browser.** You can switch trainers between runs without exporting your dataset or typing commands. The GitHub download supports AI Toolkit only.

## Which trainer fits my dataset?

Choose **AI Toolkit** for guided recipes that adjust the step count to your dataset size, for FLUX.1 or for supported video LoRAs. Choose **Fizgig** to train an image LoRA with local model files and set the number of epochs, or passes through the dataset. Check the exact model variant before comparing trainers. Both support Krea 2 Raw. For Krea 2 Turbo, use AI Toolkit.

## How do I compare two runs on my own photos?

1. In the member update, open **Setup → Train a LoRA locally** on a supported NVIDIA PC. Install or connect both trainers in separate folders. Local training needs no plugin.
2. For a character LoRA, choose **Krea 2 Raw** and [caption your portraits](lora-captions-tags-or-natural-language.md) once. In the dataset’s **Training** tab, choose AI Toolkit and start the first run.
3. When it finishes, switch to Fizgig. Keep the same photos, captions and base model. Choose settings for Fizgig and start the second run.
4. Review the previews in **Runs**. With ComfyUI connected, [compare saved checkpoints in Test Studio](pick-the-best-lora-checkpoint.md) at the same strength, prompt and seed. Try an outfit or setting missing from your portraits. Which version keeps the face recognizable while following the new prompt?

[See both trainers on the same dataset in the Patreon walkthrough](https://www.patreon.com/Loraperfectgf/posts/i-integrated-two-178741770).

## Can I save my LoRA training settings?

- **Your own settings.** For AI Toolkit, save a named recipe under **My presets** and export or import it as JSON. For Fizgig, your browser remembers the settings for each dataset and model. You can enter local training settings manually without a published preset.
- **Published presets.** Members can choose from [60 training presets](../../README.md#train-a-lora-with-ai-toolkit-or-fizgig), 25 for AI Toolkit and 35 for Fizgig. Filter by trainer and model, then review and adjust the settings before you start. [See how to choose a preset on Patreon](https://www.patreon.com/Loraperfectgf/posts/i-integrated-60-178817138).

![Runs page listing local and cloud training runs side by side](../screenshots/training/runs-hub.png)

## What LDS does with ai-toolkit

AI Toolkit is the default trainer. LDS runs it as a command-line process, from its own folder and its own Python environment (the one with PyTorch), and starts and stops it for you. The web interface that ships inside ai-toolkit is unrelated: LDS never launches it or reads it.

From the dataset's training panel, LDS:

- builds the ai-toolkit config from the family recipe, the dataset kind and your **Advanced options**;
- checks images, captions, duplicates, free disk, VRAM, the base model and compatibility before the launch, then again when a queued run actually starts;
- queues local runs and lists every run, local or cloud, on the **Runs** page with progress, logs, samples, stop, retry, continue and download actions, plus a paste-safe **Share config** summary.

## Connect ai-toolkit once

The quickest way is **Setup**, at the *LoRA training* step: **Install AI Toolkit** downloads it into a folder of its own with the CUDA build of PyTorch it documents, checks that your GPU is visible and selects the folder for you. It needs an NVIDIA GPU and about 8 GB free, and it is not offered in Docker. You can cancel it and resume later.

To connect a copy you install yourself:

1. Install ai-toolkit in its own folder. The [getting started guide](../guide/getting-started.md) recommends Python 3.11, or ai-toolkit's own installer, `python -m manager install`, which provisions a supported Python and the CUDA build of PyTorch that matches your driver. A plain `pip install torch` on Windows installs a CPU-only build, and training then runs on the CPU for hours without an error.
2. In **Settings → Local tools → ai-toolkit**, set the folder that contains `run.py`. Fill **Python interpreter** only when there is no `venv` or `.venv` folder next to it, for example with conda, uv or a portable Python.
3. Press **Test**. It checks that the interpreter can import PyTorch; a passing test unlocks training and JoyCaption captioning.

## Use another trainer

**Export ZIP** writes one `10_<trigger>` folder of PNG images with same-name `.txt` captions. Captions carry the trigger word, and a reference photo, when the dataset has one, is included as an extra image captioned with the trigger alone; Style exports contain content captions only, with no trigger and no reference. The `10_` prefix follows the kohya repeat-count folder convention, and ai-toolkit ignores the folder name. **Write .txt files** puts the same kohya-style captions next to each kept image in the dataset folder instead.

For an architecture LDS does not support, or for experimental config keys, use ai-toolkit directly with the exported set.

## Limits

- Local training needs an NVIDIA GPU with enough memory; see [how much VRAM a LoRA needs](lora-training-vram.md).
- The trainer selector is available in the two-trainer update. You can export images and captions as a ZIP for kohya_ss or OneTrainer in either edition.
- The Docker images and the RunPod image do not include local ai-toolkit training: connect an ai-toolkit on the host, or train in the cloud.
- Without a suitable GPU, use [Cloud training](../../bundled/cloud_training/) to rent one on [vast.ai](https://cloud.vast.ai/?ref_id=683073) with your own API key. Model support varies by trainer. Cloud training with Fizgig requires an active membership.
- If ai-toolkit uses conda, uv or the system Python and is not detected, fill the Python interpreter field; see [ai-toolkit isn't detected](../guide/troubleshooting.md#ai-toolkit-isnt-detected-conda--uv--no-venv).

## Related

- [Compare LDS with kohya_ss, OneTrainer, AI Toolkit and FluxGym](../lora-training-tools-compared.md)
- [What steps, rank and learning rate should I use?](lora-steps-rank-learning-rate.md)
- [How much VRAM do I need to train a LoRA?](lora-training-vram.md)
- [Train, guided and advanced (workflow guide)](../guide/workflow.md#6-train--guided-advanced-when-you-need-it)
- [ai-toolkit settings](../guide/settings-reference.md#ai-toolkit)
