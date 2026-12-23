# Which LoRA trainer should I use? Do I need the command line?
<!-- description: Train a LoRA in your browser with AI Toolkit or Fizgig in LoRA Dataset Studio. See which version includes both trainers and how to reuse training presets. -->

**Train a LoRA from your photos and compare saved versions in your browser.** The GitHub download of LoRA Dataset Studio (LDS) supports [AI Toolkit](https://github.com/ostris/ai-toolkit). The [member update](../../README.md#latest-member-updates) integrates AI Toolkit and [Fizgig](https://github.com/shootthesound/Fizgig). You can install both on a supported NVIDIA PC, select one in your dataset’s **Training** tab and watch the previews in **Runs**. Each trainer has its own folder and environment.

## Which trainer fits my dataset?

Choose **AI Toolkit** for guided recipes based on the number of images, for FLUX.1 or for supported video LoRAs. Choose **Fizgig** to train an image LoRA in epochs with your local model files. On a model supported by both, use the same dataset and compare the results with a fixed prompt and seed. Local training needs no plugin.

## Can I save my LoRA training settings?

In AI Toolkit, save a named recipe under **My presets** and export or import it as JSON. For Fizgig, your browser remembers settings for each dataset and model. Members can also start with one of [60 published training presets](../../README.md#train-a-lora-with-ai-toolkit-or-fizgig), 25 for AI Toolkit and 35 for Fizgig.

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

- [What steps, rank and learning rate should I use?](lora-steps-rank-learning-rate.md)
- [How much VRAM do I need to train a LoRA?](lora-training-vram.md)
- [Train, guided and advanced (workflow guide)](../guide/workflow.md#6-train--guided-advanced-when-you-need-it)
- [ai-toolkit settings](../guide/settings-reference.md#ai-toolkit)
