# LoRA Dataset Studio V2

**Build training datasets from your photos and videos, train LoRAs locally or in the cloud, and compare the results side by side.**

- **Train a character LoRA from your photos.** Start with a portrait or a folder of pictures. Generate missing views with [Dataset Forge](bundled/qwen_dataset/), train your LoRA and [compare checkpoints side by side](#pick-the-best-checkpoint-with-evidence).
- **Replace a character in your video.** Give [Creative Library](#member-plugins) a clip and a portrait. Replace the whole character or just the head, then check how closely the result follows the original movement and timing.
- **Try different looks with your LoRA.** Combine outfits, poses, scenes and lighting in [Creative Library](#member-plugins). For example, pick three outfits and two poses to generate all six combinations in one batch.

Dataset Forge is one of the [17 public plugins](#plugins). [Member plugins](#member-plugins) include Creative Library and tools to relight a portrait, turn your footage into a first-person video, upscale a clip or make a short film from a script.

[**Install**](#setup--install) · [7-minute LoRA demo](#character-lora-demo) · [Patreon tutorials](#patreon-tutorials) · [Explore 81 tools](#what-it-does) · [GPU requirements](#minimum-requirements) · [Docs](docs/README.md) · [Discord](https://discord.gg/RYmF7qMfdh)

<table>
  <tr>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/02-workspace.png"><img src="docs/screenshots/02-workspace.png" alt="Training images of the same character from different angles" width="100%"></a><br><sub>Build a dataset from one portrait</sub></td>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/studio/studio-grid.png"><img src="docs/screenshots/studio/studio-grid.png" alt="The trained character rendered at different LoRA strengths in Test Studio" width="100%"></a><br><sub>Compare the trained LoRA at different strengths</sub></td>
  </tr>
</table>

## Character LoRA demo

Watch how to [build a dataset from one portrait](#build-a-dataset-from-one-photo), train a character LoRA and [compare the results side by side](#pick-the-best-checkpoint-with-evidence).

https://github.com/user-attachments/assets/d51ff89c-34e9-41a9-b47d-08939a8c867b

People shown in the demo and screenshots are AI-generated.

> [!WARNING]
> **No affiliation with loradataset.com.** That website is not operated, endorsed, or supported by the LoRA Dataset Studio team. Any payments made to that service do not support this project. Use this repository and the links provided here to find our official downloads and community channels.

## Setup & install

1. Download `LoRA-Dataset-Studio-windows.zip` from the [latest release](https://github.com/perfectgf/lora-dataset-studio/releases/latest) and extract it into a new folder.
2. Double-click `start.bat`. It prepares Python and opens LDS in your browser.

Complete **Setup**, then create a dataset or install the plugins you need. Importing, organizing and manually captioning images require no GPU or API key. Local training also needs [ai-toolkit](https://github.com/ostris/ai-toolkit), which **Setup** can install for you in one click on a PC with an NVIDIA GPU, and local generation needs [ComfyUI](https://github.com/comfyanonymous/ComfyUI): see [external tools](docs/guide/installation.md#external-tools).

| Installation | Instructions |
|---|---|
| Git checkout or manual Python environment | [Native installation](docs/guide/installation.md#windows) |
| Linux or macOS | [`start.sh` launcher](docs/guide/installation.md#linux-and-macos) |
| Docker with an existing or fresh ComfyUI | [Docker guide](docs/guide/docker.md) |
| Docker without a GPU | [API-only setup](docs/guide/installation.md#docker-without-a-gpu) |
| Pinokio | [One-click installation](docs/guide/installation.md#pinokio) |
| Rented RunPod GPU | [RunPod guide](docs/guide/runpod.md) |
| Rented vast.ai GPU, from LDS itself | [LDS Cloud](docs/guide/vast.md) |

**Train and generate without a local GPU.** Choose **LDS Cloud** in **Setup** to rent a GPU on [vast.ai](https://cloud.vast.ai/?ref_id=683073) and run LDS in your browser. LDS installs the tools on the rented machine and copies your settings and configured service keys there. Send it datasets from your computer, then bring the LoRAs and datasets you made there back. Your vast.ai key stays on your computer.

**Before you remove a cloud machine**, check [what the backup includes](docs/guide/vast.md#your-work-and-your-cloud-profile). LDS saves your work on your computer and puts it back on the next machine. **Download models you merged there or added by hand.** If you choose **Stop**, you still pay for disk storage. **Destroy** erases the disk and ends the rental.

**Update LDS** from **Settings → Maintenance → Updates** and **plugins** from **Plugins → Updates**. Find [public releases on GitHub](https://github.com/perfectgf/lora-dataset-studio/releases). [Member updates](#latest-member-updates) come through the linked Patreon service.

Git and Pinokio checkouts fast-forward to a verified release. ZIP installations swap in a verified archive and retain their datasets, media, settings and history. Docker installations from the Windows ZIP install member updates from the host with `update-docker.bat patreon`. Public features remain available without a membership. Reserved features require an active **LDS Member**, **New Releases** or **Full Catalogue** membership. `v1` is frozen and old `main` installations must [migrate to V2](docs/guide/migrate-to-v2.md). Pinokio and Docker keep their own [update procedures](docs/guide/installation.md).

### Minimum requirements

The core runs without a GPU. Each task has its own floor:

| What you want to do | Smallest NVIDIA card |
|---|---|
| Import, sort, crop, caption by hand, export | No GPU |
| Caption automatically | About 8 GB |
| Generate dataset shots locally | About 16 GB |
| Train Z-Image or SDXL | 16 GB |
| Train FLUX.2 Klein 4B | 16 to 24 GB (9B: 32 to 48 GB) |
| Train Krea 2 | 24 GB at 1024 px, 768 px only below 24 GB |
| Train FLUX.1 | About 24 GB |
| Train Anima | About 10 GB, an estimate for this 2B model, not a measurement |
| No suitable card | Run LDS on a rented [vast.ai](https://cloud.vast.ai/?ref_id=683073) GPU with [LDS Cloud](docs/guide/vast.md), train there with the [Cloud training](bundled/cloud_training/) plugin, or run LDS on a [RunPod GPU](docs/guide/runpod.md) |

These floors come from a 24 GB reference card; training below 16 GB has not been measured. The app needs Python 3.11–3.12 (3.13+ runs the core but not the local ML extras); the Windows launcher downloads Python 3.12 if needed. See the [hardware and dependency tables](docs/guide/requirements.md) before downloading models or renting a GPU.

## What it does

Start with a portrait, a folder of images or a video. In your browser, select training examples, write captions, train a LoRA and test it on new prompts. You can also use an image you generate as the first frame of a video or add it to a dataset. For local generation, LDS sends ready-made workflows to [ComfyUI](https://github.com/comfyanonymous/ComfyUI) so you can work without building a node graph. Download models from **Setup** or the plugin's settings. See the [feature reference](docs/guide/features.md) for examples and limits.

[Build a dataset from one photo](#build-a-dataset-from-one-photo) (10) · [Sort a big folder with the Image Bank](#sort-a-big-folder-with-the-image-bank) (15) · [Curate, caption and clean](#curate-caption-and-clean) (8) · [Train without writing a config](#train-without-writing-a-config) (9) · [Pick the best checkpoint with evidence](#pick-the-best-checkpoint-with-evidence) (10) · [Keep control of your files](#keep-control-of-your-files) (7) · [Build video datasets (beta)](#build-video-datasets-beta) (22)

### Build a dataset from one photo

Give LDS one reference photo of your character: it proposes the shots a LoRA needs and generates the missing ones, locally or through an API engine. Your own photos, ZIPs and folders work too. The demo above shows the whole Character workflow.

- **Character, Concept and Style datasets**: each kind has its own captioning, masking, readiness checks and training policies.
- **Human, animal, creature, object and anime subjects**: identity wording and shot catalogs adapted to the subject; Anime keeps the illustrated rendering.
- **Generate from a reference** with FLUX.2 Klein or Krea 2 Edit locally, Qwen-Image 2.1 through [Dataset Forge](bundled/qwen_dataset/), or Gemini, ChatGPT and OpenRouter through [API image engines](bundled/api_engines/).
- **Several engines in one batch**: split one shot list across engines; every result stays labelled with the engine that made it.
- **Generation queue**: generations, upscale batches and retries line up, and a dock shows what the GPU is doing and what is waiting.
- **Krea 2 Edit**: restage a single reference while preserving identity, without a character LoRA first.
- **Variation catalog**: balanced expression, angle, lighting, framing, outfit and background shots, with your own entries and JSON import and export.
- **Shot-type views**: sort or group the grid by shot type to see what you have too many or too few of.
- **Reference editing and exact retry**: edit the reference with any engine, compare before and after, then retry with the exact prompt.
- **Import or scrape**: drag in images, merge ZIP or folder datasets, search Reddit, Pexels or the open web, or scan a gallery URL.

### Sort a big folder with the Image Bank

Point the Bank at a folder and review it in place: it scores, groups and searches thousands of images, then builds a balanced shortlist to promote into a dataset.

<p align="center"><a href="docs/screenshots/bank/bank-overview.png"><img src="docs/screenshots/bank/bank-overview.png" alt="Image Bank: sort a large image folder before building a LoRA dataset" width="800"></a></p>

- **Folder or web scrape to bank**: inventory a live folder in place, or scrape straight into a bank.
- **One scoring pass, many answers**: one pass gives aesthetic, NSFW and style rankings, groups, and the embeddings later tools reuse.
- **Quality and similarity passes**: flag blur, noise, flat frames, small images and black bars; group duplicates, crops, recompressions and near-duplicates.
- **Auto-reject by flag**: turn any set of quality flags into one bulk rejection, and undo it as one decision.
- **People, framing and captions**: cluster faces without a reference, classify face, bust, body and back, and caption the bank for full-text search.
- **Medium and head angle**: split photographs, anime, 3D renders and illustrations, and filter by frontal, three-quarter, profile or back view.
- **Find and shortlist**: find by text, pick diverse or framing-balanced sets, find similar images, or describe the set you want in a sentence.
- **Coverage advice**: names what the pool never shows, such as no profile views or a single outfit. Advice only: nothing is rejected.
- **Fast review tools**: filter, sort, review one by one, rotate without rewriting the source, and re-run only the passes that apply.
- **Editable watermark masks**: detect marks, redraw the mask zones, then crop or repaint into a separate clean copy; the source file is never written to.
- **Crop and upscale in the bank**: reframe a shot, or re-render it at a higher resolution with Klein or SeedVR2, without leaving the bank.
- **Find text**: read burned-in lettering (speech bubbles, subtitles, Latin or CJK) into the same masks, on the CPU.
- **Dataset and bank round trip**: promote bank keepers into a dataset, or copy dataset keepers into a bank, with their metadata.
- **Safe bulk work**: undo the last bulk decision, tune thresholds where you work, move a bank without losing its analysis, or run the whole chain overnight.
- **One destructive action**: **Delete rejected** is the only Bank action that touches the source folder, behind a typed confirmation that says where the files go.

### Curate, caption and clean

Choose which images your LoRA will learn from. Remove unwanted text and watermarks, then write or generate captions in the format your model expects.

<p align="center"><a href="docs/screenshots/03-curate.png"><img src="docs/screenshots/03-curate.png" alt="LoRA dataset curation: keep, reject and crop training images" width="800"></a></p>

- **Curation grid**: keep or reject, crop, mirror, rotate, zoom, resize and multi-select, with non-destructive upscale candidates from Klein or SeedVR2.
- **Identity and composition checks** help you find faces that differ from your reference and see which framings are missing. Use InsightFace scores, auto-triage, framing badges and the live composition meter for character datasets.
- **Model-matched captions**: prose or booru tags chosen by target family, with leak checks for Concept and content-only rules for Style.
- **Appearance policy**: per trait, choose whether captions omit or describe hair, makeup and nails, facial hair and glasses.
- **Caption Lab** lets you compare up to four caption configurations on one image before applying one to your dataset. You can also find and replace text, check tag frequencies, regenerate selected captions, stop a batch and recover after a reload.
- **External caption round trip**: export image and `.txt` pairs, caption them in any tool, then re-import without duplicates or overwritten captions.
- **Dual long and short captions**: text-side augmentation for the local families that support it; both wordings stay editable.
- **Watermark review**: detect, review and edit masks, then crop, inpaint with LaMa or re-render with Klein; every edit keeps a backup of the original.

### Train without writing a config

Pick a recipe for Krea 2, FLUX.1, FLUX.2 Klein, Qwen-Image 2.1, Z-Image, SDXL or Anima. LDS fills in the [ai-toolkit](https://github.com/ostris/ai-toolkit) settings and scales the training steps with the size of your dataset, on your GPU or a rented one.

<p align="center"><a href="docs/screenshots/training/runs-hub.png"><img src="docs/screenshots/training/runs-hub.png" alt="LoRA training runs with ai-toolkit" width="800"></a></p>

- **Guided local training** helps you train on your GPU. Choose a preset for your model, review the suggested step count and adjust the settings before you queue the run.
- **Slider LoRA (beta)**: train a two-sided slider from positive and negative prompts, so strength moves the trait either way.
- **Cloud training**: rent a [vast.ai](https://cloud.vast.ai/?ref_id=683073) GPU from the same launch flow, stream progress and checkpoints home, and terminate pods automatically.
- **Parallel cloud runs**: several cloud trainings on one dataset at once to compare settings, each on its own pod.
- **Full-model training (Krea 2)**: train the whole transformer instead of an adapter, on a rented GPU only.
- **Merge a LoRA into a checkpoint**: fold one or more LoRAs into a base, each at its own weight, with a plan shown before anything is written.
- **Custom bases and continuation**: train compatible custom weights and continue from any saved epoch.
- **Runs**: local and cloud runs together, with progress, logs, stop, retry, continue and download.
- **Experiment lineage**: inspect, annotate and diff the tree of runs and the checkpoint each continuation resumed from.

### Pick the best checkpoint with evidence

Render every checkpoint with the same seed and prompts, vote, rank by face similarity, and keep everything you generated.

<p align="center"><a href="docs/screenshots/studio/studio-grid.png"><img src="docs/screenshots/studio/studio-grid.png" alt="Test Studio grid comparing LoRA checkpoints at a fixed seed" width="800"></a></p>

- **LoRA Canvas** lets you trace a checkpoint back to its training run, compare outputs on one board and blend LoRAs.
- **Test Studio** compares checkpoints and strengths with a fixed seed, stacks LoRAs, and ranks results by votes or face similarity. With [Ideogram 4.6](docs/guide/using-the-app.md#generate-and-edit-with-ideogram-46), you can also create images with lettering, extend the frame, remix a picture or repaint a selected area.
- **Prompt batch**: tick several prompts and one launch renders them all with the same checkpoints, settings and seed.
- **Scenes**: run a bank's or a dataset's captions in order as one batch of prompts.
- **Gallery**: one feed of every image the app generated, across datasets, with filters, downloads and upscale.
- **Camera angles.** Generate new views from one Gallery or dataset image. Choose a direction, height and distance. Check details the original photo didn’t show before adding a view to your dataset. Runs locally with Qwen-Image-Edit.
- **Civitai top prompts**: browse Civitai's most-reacted images next to their prompts and reuse one or several, with a free Civitai API key.
- **Video Test Studio**: the same comparison for a video LoRA: one clip per start frame, with the same seed and prompt.
- **[DLSS 5 Neural Rendering](bundled/dlss5/)** lets you compare a finished clip with a new render side by side. Requires Windows x86-64, an NVIDIA driver, the native bridge and a compatible model file you supply.
- **Studio shortcuts and recovery**: open Studio from a run, draw prompts from kept captions, and pause safely when ComfyUI drops.

### Keep control of your files

Your datasets stay yours: standard exports, one-file backups and storage you can move.

- **Training ZIP and sidecars**: kept images with same-name `.txt` captions, for ai-toolkit and Kohya-compatible tools.
- **Portable backup and restore**: datasets, decisions, captions, settings and run history in one file; API keys stay out.
- **Hugging Face publishing**: publish kept pairs to a dataset repository, private by default, after a rights confirmation.
- **Publish to Civitai**: push a checkpoint and the images you pick to a Civitai model page; checkpoints stay drafts by default.
- **ComfyUI deployment**: deploy LoRA checkpoints or downloaded cloud results into your ComfyUI LoRA folder.
- **Recoverable deletion**: deleted app data goes to the Trash, and destructive Bank actions state their destination first.
- **Storage you can see and move**: every folder the app writes to, with its size, and the option to move data to another drive.

### Build video datasets (beta)

Turn long videos into training clips: cut, measure, clean and caption the shots before you train. This lane is in beta.

<p align="center"><a href="docs/screenshots/video/video-studio-clips.png"><img src="docs/screenshots/video/video-studio-clips.png" alt="Video Test Studio comparing video LoRA clips" width="800"></a></p>

- **Folder to video bank**: point a bank at a folder of videos; it is referenced in place and never written to.
- **Create a video dataset directly**: add local files or selected web videos, encoded to the model, length and size you choose.
- **Automatic shot detection**: finds the cuts, so a long file becomes individually reviewable shots.
- **Review without waiting**: thumbnails first, and a click plays the shot from the source; nothing is encoded before you decide.
- **Target-aware cutting**: clip lengths are limited to the frame counts your model accepts (Wan, LTX, MiniMax H3).
- **Encode only what you keep.** Review shots directly from the source video. LDS encodes your selection once, when you add it to a dataset.
- **Fix a bad cut instead of rejecting it**: trim either bound, split a shot at the playhead, or draw a shot the detector missed.
- **Measure every shot**: one pass scores stillness, blur, black moments and frozen stretches; nothing is auto-rejected.
- **Check the sound in each shot.** See its audio level and how much of it is silent before training a model that uses sound.
- **Cap one source's share**: limit how many clips a single file contributes.
- **Trim the transition off both ends**: optional trim at export; a clip made too short is dropped, never exported short.
- **Train it without leaving the app**: a promoted set gets a Train button that runs it through your ai-toolkit.
- **Shots described in words**: a pass writes what happens in each shot, which becomes its caption; your edits are never overwritten.
- **Spot the shot you already have**: groups near-identical takes and keeps the sharpest one unflagged.
- **Spot the watermarked shots**: runs the watermark detector on each shot's sharpest frame.
- **See the bands and the subtitles**: measures letterbox bars and text that holds still, and shows the crop that would remove them.
- **Catch encoding damage**: duplicated frames, compression blocking and upscales that hide at thumbnail size.
- **Find a scene by typing a word**: ranks the shots by a phrase and tells you which second matched. A ranking, not a filter.
- **Triage one keystroke per shot**: keep, reject or skip from the keyboard.
- **Sort shots by what the camera did**: labels pans, tilts, push-ins, handheld and locked-off shots.
- **Find missed transitions.** Review shots that may contain a dissolve or another gradual cut before adding them to your training set.
- **See which shots may be generated**: flags clips whose motion looks generated. A hint, not a verdict.

Dependencies vary by feature. Bank search ranks matches; it does not guarantee exclusions. Undo covers specific actions, and **Delete rejected** can remove source files after confirmation. Video and slider workflows are experimental. See the [feature reference](docs/guide/features.md), [requirements](docs/guide/requirements.md) and [known limitations](docs/guide/known-limitations.md) for the detailed behavior.

## Patreon tutorials

Follow the **“I integrated”** series to build a dataset from your footage, train a LoRA or edit your own photos and videos. Some tutorials use [member features](#latest-member-updates) or [member plugins](#member-plugins).

### Datasets and LoRA training

- [Generate new camera angles from one photo](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179048915)
- [Extract sharp frames from your videos for a training dataset](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049305)
- [Find near-duplicates and decide which photos to keep](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178817286)
- [Choose a training preset for your model from 60 options](https://www.patreon.com/Loraperfectgf/posts/i-integrated-60-178817138)
- [Choose a LoRA checkpoint from previews in Fizgig or AI Toolkit](https://www.patreon.com/Loraperfectgf/posts/i-integrated-two-178741770)
- [Restore your datasets and LoRAs on another machine with LDS Cloud](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049421)

### Photos and characters

- [Pose and frame your character in 3D before generating a portrait](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049379)
- [Place several LoRA characters in one scene](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049152)
- [Try five lighting setups on the same portrait with Studio Light](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178816551)
- [Edit just one part of a photo with masked inpainting](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178816933)
- [Refine a MOSS image at higher resolution in a second pass](https://www.patreon.com/Loraperfectgf/posts/i-integrated-two-179029303)

### Video and filmmaking

- [Turn your story into a short film and redo a single shot](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179123344)
- [Plan scenes on a storyboard and check continuity across cuts](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178817201)
- [Replace a character in a 20-second clip using one portrait](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178550269)
- [Turn your footage into a first-person video](https://www.patreon.com/Loraperfectgf/posts/i-integrated-pov-178817398)
- [Add or replace an object in a moving shot](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178817334)
- [Replace your video background without drawing a mask](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178608838)
- [Preview a one-second sample before upscaling your video to twice its width and height](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049341)

## Screenshots

Click a screenshot to view it at full size.

<table>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/bank/bank-analyze-and-overview.png"><img src="docs/screenshots/bank/bank-analyze-and-overview.png" alt="Image Bank analysis and dataset coverage" width="100%"></a><br><sub>See which shots your dataset is missing</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/bank/bank-launch-all.png"><img src="docs/screenshots/bank/bank-launch-all.png" alt="Batch image analysis in the Image Bank" width="100%"></a><br><sub>Analyze a folder of images in one batch</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/bank/find-text-launch.png"><img src="docs/screenshots/bank/find-text-launch.png" alt="Text detection on training images" width="100%"></a><br><sub>Find text in your training images</sub></td>
  </tr>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/canvas/canvas-board.png"><img src="docs/screenshots/canvas/canvas-board.png" alt="LoRA Canvas: compare and blend LoRAs on a board" width="100%"></a><br><sub>Compare and blend your LoRAs</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/studio/civitai-prompt-browser.png"><img src="docs/screenshots/studio/civitai-prompt-browser.png" alt="Civitai prompt browser for LoRA tests" width="100%"></a><br><sub>Reuse prompts to test your LoRA</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/release/camera-angles-picker.png"><img src="docs/screenshots/release/camera-angles-picker.png" alt="Camera angles: new viewpoints for a character dataset" width="100%"></a><br><sub>Generate new views from one image</sub></td>
  </tr>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/generate/generate-variations.png"><img src="docs/screenshots/generate/generate-variations.png" alt="Image generation engines in LoRA Dataset Studio" width="100%"></a><br><sub>Choose how to generate missing shots</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/studio/studio-grid.png"><img src="docs/screenshots/studio/studio-grid.png" alt="Test Studio comparing two LoRA checkpoints at four strengths" width="100%"></a><br><sub>Compare LoRA strengths</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/video/dlss5-compare.png"><img src="docs/screenshots/video/dlss5-compare.png" alt="DLSS 5 neural rendering before and after comparison" width="100%"></a><br><sub>Compare the original clip with the new render</sub></td>
  </tr>
</table>

## Plugins

Open **Plugins → All** to browse the [plugin catalog](https://github.com/perfectgf/lora-dataset-studio-public-plugins). Choose **Install** on one plugin, or tick several and choose **Review selected** to install them with one restart. Open **Settings** on each plugin's card to prepare its tools and models. Get updates from **Plugins → Updates**.

| Plugin | What it does | Main requirements |
|---|---|---|
| [360° Panorama](bundled/panorama_360/) | Turn a description, up to four photos or both into a 360° panorama you can look around in, and save it for any 360° viewer | ComfyUI 0.27 or newer and an NVIDIA card with 16 GB; 18.2 GB of models, partly shared with FLUX.2 Klein; preparation included. Iris-360 is non-commercial |
| [API image engines](bundled/api_engines/) | Generate images with Gemini/Nano Banana, ChatGPT or OpenRouter; experimental ChatGPT subscription connection | Provider credentials; API usage is billed by the provider |
| [Camera angles](bundled/camera_angles/) | Create new viewpoints of Gallery or dataset images with controls for direction, height and distance | ComfyUI, Qwen-Image-Edit and Multiple-Angles LoRA |
| [Canvas](bundled/canvas/) | Arrange runs and checkpoints on a visual board, compare or blend LoRAs, generate images and export layouts | ComfyUI for generation; one model family per generation batch |
| [Cloud training](bundled/cloud_training/) | Train image or video models on rented GPUs, monitor runs, recover checkpoints and deliver full Krea 2 models | [vast.ai](https://cloud.vast.ai/?ref_id=683073) account and API key; Hugging Face access for applicable runs |
| [Dataset Forge](bundled/qwen_dataset/) | Generate dataset variations locally with Qwen-Image 2.1, using 1–10 references of the same subject and your selected shots. The reference resolution follows the graphics card ComfyUI runs on: 1536 px for a single reference on 23 GB or more, 1024 px otherwise, unless you set your own | Recent ComfyUI and Qwen-Image 2.1 model files; preparation included |
| [Klein Improve](bundled/image_upscale/) | Re-render image detail with instructions, LoRA presets and finishing controls | ComfyUI and Klein models; appearance and color can change |
| [Live channels](bundled/live/) | Continuously render scripted H3 scenes and watch them in a browser or VLC | Compatible local ComfyUI, H3 weights and stream encoder; experimental |
| [MoBack](bundled/moback/) | Change a moving shot's background and lighting with a description, reference pictures or edited frames, without drawing a mask | Local ComfyUI, a compatible NVIDIA GPU, MoBack models and ffmpeg. Up to 241 frames per render |
| [Model tools](bundled/model_tools/) | Quantize full models to fp8 or merge weighted LoRAs into a base checkpoint | Python with PyTorch and output disk space; CPU processing, no GPU required |
| [Publish to Civitai](bundled/civitai_publish/) | Upload checkpoints and generated images to a model page | Civitai API key; checkpoints default to drafts, image posts default to publication |
| [Publish to Hugging Face](bundled/hf_publish/) | Export kept images, captions, metadata and a dataset card to the Hub | Write-enabled Hugging Face token; private repository by default and rights confirmation |
| [Remove Background](bundled/remove_background/) | Keep one subject of a picture from a description, a click, a rough selection or automatically, touch up the mask and save a clean cut-out | Recent ComfyUI; SAM 3.1, BiRefNet and Lucida models; preparation included. RMBG 3.0 is optional and non-commercial |
| [Resource monitor](bundled/resource_monitor/) | Show CPU, GPU, RAM, VRAM and temperatures, with guarded memory release | No model download |
| [SeedVR2](bundled/seedvr2/) | Restore and upscale images with high-resolution tiling and finishing controls | ComfyUI, SeedVR2 nodes and models; optional TTP nodes for tiling |
| [Video lane](bundled/video/) | Generate MiniMax H3 clips up to 15 seconds long from text or an image, extend clips, smooth motion, build video datasets and train video LoRAs | Dependencies vary by task and include PyAV/ffmpeg, ai-toolkit, ComfyUI and model weights. Video Bank remains in beta |
| [Web scraping](bundled/scrape/) | Import selected images or clips from searches and supported gallery URLs into datasets or banks | Source-dependent credentials and permissions; Pexels requires explicit dataset/ML authorization |

API providers apply their own billing and content policies. Model licenses also apply, including MiniMax H3's territory restrictions; check the [video limits](docs/guide/features.md#video-bank-beta--first-release-read-the-limits) before using it. Plugin authors can start with the [SDK and package guide](docs/plugins/README.md).

### Member plugins

Turn your videos into training images, place several LoRA characters in one scene or edit a finished clip. These plugins require an active, linked **LDS Member**, **New Releases** or **Full Catalogue** membership. Open a plugin’s card in **Plugins** for its current version, requirements and setup instructions.

| Plugin | Documented version | What you can do |
|---|---|---|
| Creative Library | **1.2.64** | **Try new looks with your LoRA or put your character in a video.** Combine outfits, poses, scenes and lighting in a batch, save favorites or fill a Multi-subject template. Use the online library or import Sick Ollie packs. In Photo shoot, **📚** opens matching entries. For video, choose a clip or a supported TikTok or Instagram link. Replace the whole character or select **Head only**. Available engines include H3 Ref2VA, Akatz V1.5, Viggle Remake and Loxi-Edit. |
| Dataset Pilot (Beta) | **1.7.3** | **Build a separate face dataset for each person in your reference photos.** Save a recipe for image generation, identity and quality checks, framing, watermark repair and captions. Review each dataset and resume interrupted batches. LDS favors engines that produced usable images, sets aside near-duplicates and fills gaps within your original budget. If no image meets your identity threshold, review the best score and the list of removed images. |
| LoRA Manager | **1.9.1** | Manage and deploy training saves, import a `.safetensors` LoRA, merge weighted LoRAs, or bake LoRA/LoKr adapters into compatible base checkpoints, including H3 Image and fp8 or int8 bases. Manage merged files and ComfyUI copies; the merge engine runs on the CPU. |
| PiD 4K Upscale | **1.0.1** | **Enlarge a Krea 2 Studio image to four times its width and height.** The new image appears beside the original. A square result is about 4096 × 4096 pixels. LDS prepares the decoder models when needed. |
| First-person POV (Beta) | **1.5.1** | **Turn third-person footage into a video seen through your subject’s eyes.** Open a video file or a Studio clip in **POV**, frame the subject and compare both versions side by side. The model generates details hidden from the original camera. Check hand contact and timing. Requires Windows. |
| Studio Light (Beta) | **1.1.0** | **Change the lighting in an existing portrait.** Open **Relight**, move the lamps around your subject and adjust how much original light to keep. Preview the setup before rendering. The render redraws the image, so check the face and background against the original. |
| Film Director (Beta) | **1.10.0** | **Make a short film from a story or script and your character photos.** In **Film**, assign the photos to the cast, review the storyboard, render scenes with sound and join them into an MP4. A remote writer receives your script. Choose a local writer to keep the text on your computer. |
| Video Upscale | **1.1.0** | **Double the width and height of a Studio clip or your own MP4.** Adjust detail, preview one second and compare both versions in sync. The new MP4 keeps the original sound and timing. Check faces and lettering for changes before processing the full clip. |
| Angle Variations | **1.0.2** | Generate new dataset viewpoints with Qwen-Image 2.1 Turbo, from three-quarter and profile views to back, high and low angles. |
| Multi-subject | **1.1.3** | **Put two to eight of your LoRA characters in one Krea 2 image.** Draw a region for each person and give them a separate LoRA, strength and description. You can install the Krea2 Regional nodes from the panel. |
| Prompt Writer | **1.0.2** | **Turn a short description into a complete image prompt.** Enter the setting, pose, outfit or lighting you want to keep. Choose **Write** to let your local Ollama or LM Studio model fill in the rest. You can also start with an empty prompt. |
| Full Model Files | **1.0.1** | Prepare INT8 convrot and Turbo files automatically after a full Krea 2 model returns from cloud training. |
| Face Swap | **1.2.2** | **Replace a face in your photo using another picture as the reference.** Choose **Face only** or **Face and hair**, adjust coverage and compare up to four results. Gallery saves a new picture beside the original. A dataset swap keeps the caption and review status, and **Undo** restores the original. Open Face Swap from a dataset, the Gallery, the Bank or a file. Requires Klein 9B, LanPaint nodes and face scoring. |
| H3 Video Decoders | **1.0.0** | Prepare and select the optional Sol-H3 video decoder in FP16 or INT8, with verified downloads and ComfyUI compatibility checks. |
| Qwen Watermark Cleaner | **1.1.0** | Clean watermarks in datasets, the Bank and Video Test Studio reference pictures with Qwen-Image 2.1 or its 8-step Turbo engine, with model preparation included. |
| Regenerate 2K | **1.0.1** | Redraw a finished clip at 1080p or 2K while keeping its scene, motion and sound. Prepares its nodes and models; made for GPUs with 32 GB or more. |
| Remove Background Studio | **1.3.1** | **Cut a subject out of your image and save it as a transparent PNG, a solid background image or a mask.** Import a file or choose an image from the Gallery, Bank or a dataset. Select the subject automatically, describe it, click or draw. Paint the mask to refine edges. Preview the cut-out before applying it to a video or dataset reference. |
| Civitai Studio | **1.2.0** | Prepare editable LoRA or checkpoint drafts with up to 20 matching Gallery examples, resume uploads, publish video checkpoints and stamp posted images with their LoRA name and strength. Post a finished Test Studio clip to the page of its LoRA or model with its generation data; the posted copy leaves without its embedded workflow. Example uploads omit embedded prompts, metadata and workflows. |
| Art Sources | **1.0.3** | Search Danbooru, Pixiv and JoyReactor from Scrape and the Bank without an account. Each picture keeps its source page, and Danbooru tags can become its caption. |
| Video Frames | **1.1.2** | **Build an image dataset from your videos.** Extract sharp, well-exposed stills from a folder of videos or clips you kept in a Video Bank. Limit the number of frames per video, optionally filter by face and check the report to see why frames were skipped. Add the stills to a new or existing dataset. |
| Steppe Upscale | **1.4.3** | **Enlarge a finished image or a video reference by 2× or 4×.** Studio keeps an enlarged result beside the original. For a video reference, the larger image replaces the selected reference. Requires ComfyUI 0.15.0 or later. LDS prepares the models on first use. |
| Video Crop | **1.0.0** | Crop the top, bottom or sides of a finished Test Studio clip. The result keeps its sound, length and frame rate and arrives as a new clip beside the original. |
| Agent Connection | **1.1.3** | **Ask an AI agent to turn your photos into a dataset and train a LoRA.** A connected MCP client can review face scores, curate images, write captions, export the dataset and follow training and checkpoint tests. Paid engines, rented GPUs and permanent deletion are disabled by default. Even after you enable them, each such action requires confirmation. |
| Telegram Archive | **1.1.0** | Archive the photos and videos of your Telegram chats, groups and channels on your computer, one folder per chat. Each run downloads only what is new, skips files you already have and stops before the disk fills up. **Open in Bank** turns a chat into a Bank, and the **Files** tab browses, downloads or deletes what is archived. Needs your own free Telegram API key; the key and the Telegram session stay on your computer. |
| Image Adjust | **1.4.2** | **Adjust your image and save a new copy beside the original.** Open **Adjust** from Studio, Gallery or Canvas to crop, rotate, change light and color, use curves or HSL, and preview effects. Use **Auto** or the histogram, then save a look to apply to other images. **Save** adds the result to the Gallery. Processing runs on the CPU and requires a one-time download of about 70 MB. |
| Video Studio (formerly Video Editor) | **1.5.2** | **Turn your clips into a finished video while keeping the originals.** Arrange clips on the timeline and trim them to the frame. Use cuts, fades, titles and music. Keep or mute each clip’s sound and adjust its speed from 0.25× to 4×. The edit appears as a new clip. To add, replace or remove an object in a shot, open **Video Edit** in LDS Studio. |
| Video Workflow | **1.0.2** | **Reuse the generation setup behind a finished video.** Select **Workflow** to download a JSON file you can open in ComfyUI. For a cropped, smoothed or neural-rendered clip, you get the workflow of the source clip. |
| Cloud Session | **1.0.3** | **See what a rented machine costs and stop it automatically when idle.** The default idle limit is 30 minutes. Select **Keep running** during the two-minute countdown to continue. Storage charges continue while stopped. **Destroy this machine** offers a backup before erasing the disk. Copy videos, image banks and [other files outside the backup](docs/guide/vast.md#your-work-and-your-cloud-profile) separately first. |

## Latest member updates

> [!IMPORTANT]
> **The public edition is free; member features require an active LDS Member, New Releases or Full Catalogue subscription.** Updates reach [Patreon](https://www.patreon.com/c/Loraperfectgf) members first. Bug fixes also reach the public edition; exclusive features and plugins remain members-only. Link that membership in LDS to use them, including in an already installed version. Your files and datasets remain yours when membership ends.

The public core and public plugins are free under the [PolyForm Noncommercial license](LICENSE), and running them needs no account; optional usage statistics are off by default. External APIs and rented GPUs have their own charges. Public features keep working without a membership.

The member edition also lets you train and test **MOSS-Image** and **MiniMax H3-Image** LoRAs. See [member plugins](#member-plugins) for additional photo and video tools.

<table>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/studio/photo-shoot.png"><img src="docs/screenshots/studio/photo-shoot.png" alt="Photo shoot set in LDS Studio: camera, backdrop and mannequin" width="100%"></a><br><sub>Pose and frame your character in 3D</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/watermark/flagged-gallery.png"><img src="docs/screenshots/watermark/flagged-gallery.png" alt="Every image the watermark scan flagged, each with its box" width="100%"></a><br><sub>Review all flagged watermarks together</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/studio/improved-beside-source.png"><img src="docs/screenshots/studio/improved-beside-source.png" alt="Improved picture next to its source in the Studio results" width="100%"></a><br><sub>Compare an enhanced image with the original</sub></td>
  </tr>
</table>

The table below covers the **2026.12.12.1 member update**. For later changes, open **What’s new** in LDS. Update the member core from **Settings → Maintenance → Updates** and plugins from **Plugins → Updates**. The public GitHub download has its own release schedule.

| Area | What's new |
|---|---|
| LDS Studio | In the member edition, Test Studio is now called **LDS Studio**, at the same place in the menu. Its tabs, your history and your links do not change. |
| Photo shoot | **Pose and frame your character on a 3D set before generating a portrait.** Choose the camera angle, background and outfit. For a full-body shot, try raising the mannequin’s arms and check that both hands fit in the frame. **Pose control** in Krea 2 uses **Depth** by default. **OpenPose** can follow the limbs more closely but may change framing, clothing or likeness. Photo shoot writes the prompt for Krea 2 or H3 Image and generates a separate picture for each selected character. |
| LoRA Canvas | **Compare images from different model families using the same prompt and seed.** Install Canvas 1.1.1 from the member store. On the board, select checkpoints from several families and click **Generate**. LDS renders one family at a time. Each additional family has its own base model, CFG and step settings. |
| Studio results | **✨ Upscale & improve** on an LDS Studio image puts the result in **Results** next to the image it came from, and still in the Gallery. **◐ Show source** flips between the improved picture and the original at the same zoom. |
| H3 Image workspace | **Edit your picture or combine a subject from one photo with the styling of another.** Edit one source or combine up to **16 ordered references**, with a role for each image: in Combine, a **subject** picture keeps its person's face, hair and body, and a **style** picture gives that person its outfit, expression, setting and light. Edit and Combine work at the official **4 MP**, in the first picture's proportions. Import originals from the **Gallery**, filter by the main or additional LoRAs recorded on each image, and keep your selection as you change filters. |
| H3 sampling and finishing | **Choose how much detail to add to your image and how closely to follow your prompt.** H3 Image starts on the native **Euler** sampler, which kept the most real skin texture in side-by-side tests. The official **prompt enhancer** rewrites your prompt into the detailed description H3 was trained on; **✨ Prompt used** under each result shows the text it sent, and **As typed** sends your prompt unchanged. The enhancer uses the Qwen3.5 9B file that MOSS-Image installs, or a one-time download of about 10 GB. Use the native **6-step** recipe or prepare the optional pDMD adapter for **Turbo at 2, 3 or 4 steps**. Standard refinement supports one, two or three passes: **6, 12 or 18 total sampling steps**, with optional enlargement up to 2× within the size limit, sharpening and film grain. References and settings stay with each result. |
| Krea 2 Edit | **Change a subject’s pose, outfit or lighting from one reference image.** Krea 2 Edit uses **Identity Edit v2** to help preserve the subject’s likeness. Its install button in **Setup** downloads it once from the LDS server (1.8 GB); the v1.2 file stays selectable in **Settings → Image engines**. Krea settings you never changed move to measured defaults, reference pull **3.0** and **11 steps**, for about 7 seconds more per image. A generation LoRA preset can name its own base model: a run that picks it loads that base for that run only, and stops with the file's name when it is not installed. |
| Generate variations | **Create shots missing from your dataset using a single reference photo.** To vary the outfit and background, Klein starts from a head crop with the consistency LoRA off. Krea 2 Edit uses a 512 px reference by default. Compare the face with your original before keeping a new shot. Existing custom settings stay in place. |
| Auto-triage | **Review images that score poorly against your reference face.** Choose a threshold after **Analyze faces** runs. **Regenerate** retries generated images below that threshold. **Delete** removes low-scoring images **and their files**. Both actions skip kept images and images without a score. |
| Watermark review | **See all flagged**, on a Bank's **🚩 Watermarks** panel or next to **Review flagged** in a dataset, shows every image the scan flagged, not only the first 12, each with the box the cleaning will act on. More load as you scroll, a click opens the original, and the box stays in place on an image you turned or edited. |
| Captions | Bank and dataset caption passes keep the model's answer only, so a reasoning vision model no longer writes its thinking into your captions. Captions already stored with that reasoning are cleaned once at the next start, after a backup; one the model cut short is emptied so the next pass writes it again. A pass that stops early says where and why (**Captioning stopped at X/Y**), and **Restart** or **Update** refuses while a pass runs instead of ending it. |
| ComfyUI restart | **↻ Restart ComfyUI** in **Setup** and in **Fix missing ComfyUI nodes** restarts the ComfyUI that LDS started itself, for example to load a node pack you just installed. If renders are running or queued, LDS shows how many would be lost and restarts only once you confirm. |
| Preset library | **Reuse a set of shots and its generation settings on your own reference photo.** In **Generate variations**, **📚 Preset library** (beta) lists shot presets prepared by LDS, with the cards they check and the engine and model they run on. **Import** downloads the files you do not have yet and adds the preset to your presets. |
| Dataset import | Paste a screenshot or a copied image into an open dataset with **Ctrl+V**. It is imported like a dropped photo, with the same head-crop choice and size budget. |
| Multi-person triage | **Analyze faces** and **Group by person** count the faces in each picture. **Multi-person** rejects every picture with two or more faces in one click, in a dataset and in the Bank's **Auto-reject**, and **Undo** restores them. Pictures analyzed earlier are counted on their next run. |
| Image Test Studio | Drop an image file or a previous result onto H3 references, the prompt or **Describe**. Earlier results stay in the grid when you change sampling settings, including tests without a LoRA. Each tile shows its settings; generation status sits directly above the bottom shortcuts. Compatible **Always LoRAs** also work without a selected dataset. |
| Image Bank | **Turn a folder of images into a varied training set.** Use **Analyze**, **Review** and **Create dataset** to work through the selection. Right-click an image to find similar images, or the grid to select a diverse or balanced set, search by description and apply quality-based rejection. Each tool exposes its settings before running. |
| H3 Image training | Train image LoRAs locally or on a rented GPU. Start from the sourced AI Toolkit rank-16 recipe or the rank-32 adaptation of DiffSynth's image recipe for Character, Style and Concept datasets. The default quantized cloud recipe starts its GPU search at an estimated **48 GB VRAM**; larger settings can need more. |
| Trainer maintenance | Update the configured **AI Toolkit** and its dependencies from the dataset, follow the log and refresh readiness automatically. Local jobs are protected during the update. |
| Civitai prompts | Search by image tag name, choose a suggestion and keep that filter across further pages or a model's gallery, with the original prompts available. |

H3 Image training, its Studio workspace and automatic trainer updates are member features. H3 model terms and the hardware requirements still apply. The in-app **What's new** panel and Guide describe the controls available in your installed version.

The member edition also includes these previously released tools:

| Area | Member capabilities |
|---|---|
| MOSS-Image | Train locally or in the cloud on image-and-caption datasets, then generate and compare LoRAs in Test Studio. Use Base or compatible SFT models, with sampler, scheduler, second-pass and finishing controls. The optional SFT distillation LoRA offers 4 steps up to 1 MP, 6 around 1536 px and 8 at 2048 px; output is limited to 4 MP. Image-edit training pairs are not supported for this family. |
| Krea 2 image tools | Optional **Krea2T prompt enhancer** with adjustable strength, plus a **2.25× two-stage upscale**: a 1.5× latent pass followed by a 1.5× image upscale and light refinement. Model and node preparation depend on the selected tool. |
| Training recipes | Edit learning rates, layer exclusions, caching and preview settings together. Saved presets and run snapshots keep the recipe for local and cloud training, with model-specific safeguards. |
| Suggested crops and recovery | Ask a local vision model to suggest a crop around the visible subject, adjust it before applying, then undo new dataset crops or restore their saved original. This does not recover edits discarded before crop history was available. |
| Remake one image | Render one Test Studio result again with a new seed without restarting the whole test. |

## Documentation

- [Getting started](docs/guide/getting-started.md) and [end-to-end workflow](docs/guide/workflow.md)
- [Task instructions](docs/guide/using-the-app.md), [dataset quality](docs/DATASET_GUIDE.md) and the full [LoRA training guide](docs/LORA_TRAINING_GUIDE.md)
- [Settings, models and paths](docs/guide/settings-reference.md), [external tools and API keys](docs/guide/installation.md#external-tools)
- [Troubleshooting](docs/guide/troubleshooting.md) and [known limitations](docs/guide/known-limitations.md)

The [documentation index](docs/README.md) includes development and plugin references.

## LoRA training FAQ

These are the questions that come up most in LoRA training threads, with what LDS does about each. Each question opens its full answer, and the [dataset guide](docs/DATASET_GUIDE.md) has the details.

### [How do I train a consistent character LoRA from one or a few photos?](docs/faq/character-lora-from-one-photo.md)

Create a **Character** dataset and set a reference photo. LDS proposes a shot catalog for the subject (face, bust, body and back framings from several angles) and generates the missing shots locally with Klein or Krea 2 Edit, which restages the reference while preserving identity. InsightFace similarity and score-based auto-triage help you reject shots where the face drifts, and the [Camera angles](bundled/camera_angles/) plugin adds new viewpoints. Your own photos work too: import them, then let [coverage](docs/DATASET_GUIDE.md#9-coverage--what-your-set-never-showed) name what the set never shows, such as profile views or a second outfit.

### [How many images do I need to train a LoRA?](docs/faq/how-many-images-to-train-a-lora.md)

About 25 varied images make a balanced character LoRA, and they beat 60 near-duplicates. Minimums depend on the family: 12 for Z-Image, 15 for Krea 2, FLUX.1 and FLUX.2 Klein, 20 for SDXL. Balance face, bust, body and back shots, because a set of close-ups gives a LoRA that falls apart on full-body prompts; the composition meter on the dataset page tracks that balance. See [how many images, and which ones](docs/DATASET_GUIDE.md#2-how-many-images-and-which-ones).

### [Tags or natural language captions? Where does the trigger word go?](docs/faq/lora-captions-tags-or-natural-language.md)

Match the caption style to the family: natural-language prose for Krea 2, FLUX.1, FLUX.2 Klein and Z-Image, booru tags for SDXL, either for Anima. LDS writes captions in that style with JoyCaption or a local vision model and puts the trigger word at the start of every caption on export. Describe what should vary (place, light, outfit, pose) and leave out what should stick to the trigger: per-trait appearance policies decide whether hair, makeup or glasses are described. See [captions](docs/DATASET_GUIDE.md#3-captions--the-make-or-break-step).

### [Which base model should I train my LoRA on?](docs/faq/which-base-model-for-a-lora.md)

Choose the family before captioning, because it sets the caption style, the image count and the settings. In short: Krea 2 has the highest realism ceiling, FLUX.1 the largest LoRA ecosystem, FLUX.2 Klein 4B trains on mid-range GPUs, Z-Image iterates fastest, SDXL suits booru-native checkpoints and Anima targets anime. Qwen-Image 2.1 is supported too. See the [family comparison](docs/DATASET_GUIDE.md#1-pick-your-model-family-first).

### [What steps, rank and learning rate should I use?](docs/faq/lora-steps-rank-learning-rate.md)

Start from the guided recipe for your family: LDS fills in the ai-toolkit settings and scales steps with the dataset, about 120 per image for a character LoRA, kept between 1,500 and 3,500, because a fixed 3,000 overcooks small sets. Raise the rank (48 to 64) only for a hard identity and a bigger dataset; a high rank on 15 images memorizes them. Advanced options stay editable, and a run can continue from any saved epoch. See the [settings cheat-sheet](docs/DATASET_GUIDE.md#4-settings-cheat-sheet).

### [Which LoRA trainer should I use? Do I need the command line?](docs/faq/which-lora-trainer.md)

LDS trains with [ai-toolkit](https://github.com/ostris/ai-toolkit). **Setup** installs it in one click on a PC with an NVIDIA GPU, or you select a copy you already have in **Settings → Local tools**. LDS then writes the training config: pick a recipe and start the run from the browser, with the queue and logs on the runs page. Datasets also export as standard ZIPs with `.txt` caption files, so the same set can feed kohya_ss, OneTrainer or another trainer.

### [How much VRAM do I need to train a LoRA?](docs/faq/lora-training-vram.md)

Importing, sorting and manual captioning need no GPU. Auto-captioning takes about 8 GB of VRAM and local generation about 16 GB. LoRA training needs 16 GB or more for Z-Image (quantized, low-VRAM mode) and SDXL, 16 to 24 GB for FLUX.2 Klein 4B (32 to 48 GB for 9B), 24 GB for Krea 2 at 1024 px (under 24 GB, train at 768 px only), about 24 GB for FLUX.1 and an estimated 10 GB for Anima, a 2B model. Short on VRAM? The [Cloud training](bundled/cloud_training/) plugin trains supported families on rented [vast.ai](https://cloud.vast.ai/?ref_id=683073) GPUs, and LDS itself can run on a rented GPU with [LDS Cloud](docs/guide/vast.md) or on a [RunPod GPU](docs/guide/runpod.md). See the [hardware tables](docs/guide/requirements.md).

### [How do I pick the best epoch or checkpoint?](docs/faq/pick-the-best-lora-checkpoint.md)

Open the run in Test Studio: it renders the checkpoints you pick at several strengths with the same seed and prompts, so the images differ only by checkpoint and strength. Vote and rank them, compare several LoRAs or stack them, and test several prompts in one launch. See [after training](docs/DATASET_GUIDE.md#6-after-training-pick-the-right-checkpoint).

### [Can I train a style or concept LoRA?](docs/faq/style-and-concept-loras.md)

Yes: **Style** and **Concept** datasets have their own workflows. Concept captions must be prose rather than booru tags, and concept steps grow more slowly with the image count (about 475 × √n, from 2,000 to 12,000). Style steps are about 50 per image, within limits set by the family. The guide explains how to [keep faces out of a concept](docs/DATASET_GUIDE.md#8-concept-loras-keeping-faces-out).

### [Can I train a video LoRA (Wan 2.2, LTX-2, MiniMax H3)?](docs/faq/video-lora-training.md)

Experimentally, with the [Video lane](bundled/video/) plugin (beta). It cuts clips to the frame counts each model accepts (4n+1 for Wan, 8n+1 for LTX), measures silence and audio level, shows burned-in subtitles and letterbox bars before training, and trains with ai-toolkit locally or on a rented GPU. Nine targets are offered across Wan 2.1, Wan 2.2, LTX-2, LTX-2.3 and MiniMax H3, but only Wan 2.2 14B has been through a finished run so far, filling 24 GB with CPU offload.

### [Do I need to know ComfyUI?](docs/faq/do-i-need-comfyui.md)

You need a ComfyUI install for local generation, not its node editor. LDS sends its own workflows for dataset shots, edits, upscaling and checkpoint tests, and Setup downloads the generation models. With Docker, the launcher can set up a fresh, isolated ComfyUI.

### [How do I upscale or restore images locally?](docs/faq/upscale-and-restore-images-locally.md)

Install [SeedVR2](bundled/seedvr2/) to restore and upscale with high-resolution tiling, or [Klein Improve](bundled/image_upscale/) to re-render detail from instructions (appearance and color can change). Both run on your local ComfyUI.

## Configuration & network access

Use **Settings** for normal configuration. Native installs bind to `127.0.0.1` by default. Read the [security policy](SECURITY.md#the-default-threat-model) before enabling network access; a protected connection also lets you use LDS from a phone or tablet.

Optional usage statistics are off by default. Update checks, requested model downloads, configured providers and scraping can contact external services. The [network and privacy guide](docs/guide/network-access.md) describes these connections, the data shared and public-access settings.

## Support the project

[![Support us on Patreon](https://img.shields.io/badge/Patreon-Support%20us-FF424D?style=for-the-badge&logo=patreon&logoColor=white)](https://www.patreon.com/c/Loraperfectgf) [![Join our Discord](https://img.shields.io/badge/Discord-Join%20us-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/RYmF7qMfdh) [![Sign up on Vast.ai](https://img.shields.io/badge/Vast.ai-Sign%20up-F7B32B?style=for-the-badge)](https://cloud.vast.ai/?ref_id=683073)

A [Patreon](https://www.patreon.com/c/Loraperfectgf) membership (LDS Member) funds development and includes new features, exclusive plugins and LDS updates. [GitHub Sponsors](https://github.com/sponsors/perfectgf) also supports development, API testing and rented test GPUs. Bug reports, contributions and sharing the project also help. For support, generate a diagnostic report under **Guide → Getting help**, then use [Discord](https://discord.gg/RYmF7qMfdh) or [GitHub issues](https://github.com/perfectgf/lora-dataset-studio/issues).

**Affiliate disclosure:** the project's [vast.ai links](https://cloud.vast.ai/?ref_id=683073) pay the project 3% of referred users' spending for the lifetime of their account, at no extra cost. Rentals use your own API key and are billed directly by vast.ai. This is separate from optional usage statistics.

## Legal & responsible use

Use material you have the rights and consent to train on. Non-consensual likeness use, impersonation, fraud, and sexual or exploitative content involving minors are prohibited. You remain responsible for datasets and outputs. See [responsible use](docs/responsible-use.md) for consent, privacy, copyright, platform terms and warranty details.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development and pull requests, and the [Code of Conduct](CODE_OF_CONDUCT.md) for community rules. Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

[PolyForm Noncommercial 1.0.0](LICENSE). Noncommercial use is permitted; commercial use requires separate permission from the licensor.
