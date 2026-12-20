# LoRA Dataset Studio V2

**A local AI studio with [16 plugins](#plugins) for creating images and videos, building datasets and training LoRAs.**

- **Turn one portrait into a dataset.** Dataset Forge generates new poses and outfits. LDS captions your picks.
- **Edit photos.** Use Camera angles for a new viewpoint, Remove Background for cutouts and SeedVR2 for upscaling.
- **Animate a still.** Video lane makes clips up to 15 seconds long. MoBack can turn a daytime shot into a night scene.
- **Reuse a character in new scenes.** Train a LoRA locally or with Cloud training. Compare and blend LoRAs on Canvas.

[**Install**](#setup--install) · [Watch the 7-minute demo](#character-lora-demo) · [Explore 81 tools](#what-it-does) · [GPU requirements](#minimum-requirements) · [Docs](docs/README.md) · [Discord](https://discord.gg/RYmF7qMfdh)

<table>
  <tr>
    <td width="33%" align="center" valign="top"><a href="docs/screenshots/02-workspace.png"><img src="docs/screenshots/02-workspace.png" alt="The same character in different poses, with captions and face scores" width="100%"></a><br><sub>Build a character dataset</sub></td>
    <td width="40%" align="center" valign="top"><a href="docs/screenshots/release/remove-background-editor.png"><img src="docs/screenshots/release/remove-background-editor.png" alt="A portrait cut out against a transparent background in the Remove Background plugin" width="100%"></a><br><sub>Remove a background</sub></td>
    <td width="27%" align="center" valign="top"><a href="docs/screenshots/video/video-studio-clips.png"><img src="docs/screenshots/video/video-studio-clips.png" alt="Generated video clips with prompts and playback controls" width="100%"></a><br><sub>Generate video clips</sub></td>
  </tr>
</table>

Already have thousands of photos? [Image Bank](#sort-a-big-folder-with-the-image-bank) groups similar shots, flags blurry images and helps you pick a balanced set. [Export the images and captions](#keep-control-of-your-files) as a training ZIP or train directly in LDS.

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

**No NVIDIA GPU?** **Setup** asks first where LDS runs: on this computer or in the cloud. In the cloud, **LDS Cloud** rents a GPU on [vast.ai](https://cloud.vast.ai/?ref_id=683073) for you (about $0.50 per hour), installs LDS there and opens it in your browser, with nothing heavy installed on your computer. Your settings and API keys follow you to the machine. The **LDS Cloud** page then starts, stops or destroys it: a stopped machine keeps its disk, which vast.ai still bills, and only destroying it ends every charge. See the [vast.ai guide](docs/guide/vast.md).

**Update LDS** from **Settings → Maintenance → Updates** and **plugins** from **Plugins → Updates**. Find [public releases on GitHub](https://github.com/perfectgf/lora-dataset-studio/releases). Member updates come through the linked Patreon service.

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

LDS runs in your browser. You can use a generated image as the first frame of a video or add it to a training dataset. For local generation, LDS sends ready-made workflows to [ComfyUI](https://github.com/comfyanonymous/ComfyUI) so you can work without building a node graph. Download models from **Setup** or the plugin's settings. See the [feature reference](docs/guide/features.md) for examples and limits.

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

Reject what would end up in the LoRA, remove watermarks and burned-in text, and caption in the style your model reads.

<p align="center"><a href="docs/screenshots/03-curate.png"><img src="docs/screenshots/03-curate.png" alt="LoRA dataset curation: keep, reject and crop training images" width="800"></a></p>

- **Curation grid**: keep or reject, crop, mirror, rotate, zoom, resize and multi-select, with non-destructive upscale candidates from Klein or SeedVR2.
- **Identity and composition checks**: InsightFace similarity, score-based auto-triage, framing badges and a live composition meter for characters.
- **Model-matched captions**: prose or booru tags chosen by target family, with leak checks for Concept and content-only rules for Style.
- **Appearance policy**: per trait, choose whether captions omit or describe hair, makeup and nails, facial hair and glasses.
- **Caption Lab and recovery**: find and replace, tag frequencies, targeted re-captioning, stoppable batches and recovery after a reload.
- **External caption round trip**: export image and `.txt` pairs, caption them in any tool, then re-import without duplicates or overwritten captions.
- **Dual long and short captions**: text-side augmentation for the local families that support it; both wordings stay editable.
- **Watermark review**: detect, review and edit masks, then crop, inpaint with LaMa or re-render with Klein; every edit keeps a backup of the original.

### Train without writing a config

Pick a recipe for Krea 2, FLUX.1, FLUX.2 Klein, Qwen-Image 2.1, Z-Image, SDXL or Anima. LDS fills in the [ai-toolkit](https://github.com/ostris/ai-toolkit) settings and scales the training steps with the size of your dataset, on your GPU or a rented one.

<p align="center"><a href="docs/screenshots/training/runs-hub.png"><img src="docs/screenshots/training/runs-hub.png" alt="LoRA training runs with ai-toolkit" width="800"></a></p>

- **Guided local training**: ai-toolkit underneath, starters per family, adaptive step policies, launch guards, a queue and advanced controls.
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

- **LoRA Canvas**: every dataset's lineage on one board: compare runs, generate from checkpoints and blend several of them.
- **Test Studio** compares checkpoints and strengths with a fixed seed, stacks LoRAs, and ranks results by votes or face similarity. With [Ideogram 4.6](docs/guide/using-the-app.md#generate-and-edit-with-ideogram-46), you can also create images with lettering, extend the frame, remix a picture or repaint a selected area.
- **Prompt batch**: tick several prompts and one launch renders them all with the same checkpoints, settings and seed.
- **Scenes**: run a bank's or a dataset's captions in order as one batch of prompts.
- **Gallery**: one feed of every image the app generated, across datasets, with filters, downloads and upscale.
- **Camera angles**: re-photograph a generated or dataset image from other camera positions, locally with Qwen-Image-Edit.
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
- **Encode only what you keep**: re-encoding is paid once, at promotion, for the clips you kept.
- **Fix a bad cut instead of rejecting it**: trim either bound, split a shot at the playhead, or draw a shot the detector missed.
- **Measure every shot**: one pass scores stillness, blur, black moments and frozen stretches; nothing is auto-rejected.
- **Sound measured, not assumed**: every shot gets its share of silence and its level, for the models that keep audio.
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
- **Find the shots that are secretly two shots**: flags the soft cuts that detection misses.
- **See which shots may be generated**: flags clips whose motion looks generated. A hint, not a verdict.

Dependencies vary by feature. Bank search ranks matches; it does not guarantee exclusions. Undo covers specific actions, and **Delete rejected** can remove source files after confirmation. Video and slider workflows are experimental. See the [feature reference](docs/guide/features.md), [requirements](docs/guide/requirements.md) and [known limitations](docs/guide/known-limitations.md) for the detailed behavior.

## Screenshots

Click a screenshot to view it at full size.

<table>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/bank/bank-analyze-and-overview.png"><img src="docs/screenshots/bank/bank-analyze-and-overview.png" alt="Image Bank analysis and dataset coverage" width="100%"></a><br><sub>Analysis and coverage</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/bank/bank-launch-all.png"><img src="docs/screenshots/bank/bank-launch-all.png" alt="Batch image analysis in the Image Bank" width="100%"></a><br><sub>Batch analysis</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/bank/find-text-launch.png"><img src="docs/screenshots/bank/find-text-launch.png" alt="Text detection on training images" width="100%"></a><br><sub>Text detection</sub></td>
  </tr>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/canvas/canvas-board.png"><img src="docs/screenshots/canvas/canvas-board.png" alt="LoRA Canvas: compare and blend LoRAs on a board" width="100%"></a><br><sub>LoRA Canvas</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/studio/civitai-prompt-browser.png"><img src="docs/screenshots/studio/civitai-prompt-browser.png" alt="Civitai prompt browser for LoRA tests" width="100%"></a><br><sub>Civitai prompts</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/release/camera-angles-picker.png"><img src="docs/screenshots/release/camera-angles-picker.png" alt="Camera angles: new viewpoints for a character dataset" width="100%"></a><br><sub>Camera angles</sub></td>
  </tr>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/generate/generate-variations.png"><img src="docs/screenshots/generate/generate-variations.png" alt="Image generation engines in LoRA Dataset Studio" width="100%"></a><br><sub>Image generation engines</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/studio/studio-grid.png"><img src="docs/screenshots/studio/studio-grid.png" alt="Test Studio comparing two LoRA checkpoints at four strengths" width="100%"></a><br><sub>Compare LoRA strengths</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/video/dlss5-compare.png"><img src="docs/screenshots/video/dlss5-compare.png" alt="DLSS 5 neural rendering before and after comparison" width="100%"></a><br><sub>DLSS 5 comparison</sub></td>
  </tr>
</table>

## Plugins

Open **Plugins → All** to browse the [plugin catalog](https://github.com/perfectgf/lora-dataset-studio-public-plugins). Choose **Install** on one plugin, or tick several and choose **Review selected** to install them with one restart. Open **Settings** on each plugin's card to prepare its tools and models. Get updates from **Plugins → Updates**.

| Plugin | What it does | Main requirements |
|---|---|---|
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

These plugins are delivered through the member catalog and require an active, linked **LDS Member**, **New Releases** or **Full Catalogue** membership. Their cards list the included features, dependencies and preparation steps. They are listed with the most installed first: Creative Library, Dataset Pilot, LoRA Manager and PiD 4K Upscale.

| Plugin | Available version | What it adds |
|---|---|---|
| Creative Library | **1.2.40** | Browse visual prompt libraries, save favorites and compose prompts from outfits, scenes, poses and lighting. Batch prompts or individual parts in Test Studio, and fill multi-subject scenes or templates. The **📚** beside each Photo shoot field opens the library on that field's entries: scenes, outfits, poses or expressions. Use the online library or import your own Sick Ollie packs. Put your character into a video shot by shot from a TikTok link or an Instagram Reel or video post, with three swap engines (H3 Ref2VA, Akatz V1.5, Viggle Remake) and a **Head only** option, and browse **Trending on TikTok** by topic or by words in titles for source clips. With Video 1.3.48.1 in the member edition, a character or face swap takes a whole video longer than 15 seconds, rendered in passes of up to five seconds that continue each other. The swap prepares its models on first use and analyzes the shots with a local vision model. |
| Dataset Pilot (Beta) | **1.7.2** | Prepare independent face datasets from selected references with saved multi-engine recipes, identity and quality checks, framing balance, profile review, optional watermark repair and JoyCaption. Resume interrupted work and fill missing shots within the original budget. Completion rounds favor engines that produced usable images; near-identical compositions are set aside. Follow each identity's progress and choose which dataset to view. A step waits by itself while a backup, a Bank copy or a training export is using the dataset. New recipes start with the local engines measured best that are ready on your computer (Krea, then Klein, then Qwen-Image 2.1 with Dataset Forge), and each new dataset starts with the recipe's target model, fidelity and caption settings. When every generated face misses the identity threshold, the batch says so with the best score and lists the removed images. |
| LoRA Manager | **1.9.1** | Manage and deploy training saves, import a `.safetensors` LoRA, merge weighted LoRAs, or bake LoRA/LoKr adapters into compatible base checkpoints, including H3 Image and fp8 or int8 bases. Manage merged files and ComfyUI copies; the merge engine runs on the CPU. |
| PiD 4K Upscale | **1.0.1** | Decode a Krea 2 Test Studio result at 4× size, about 4096 × 4096 for a square image, and keep it beside the original. Prepares its additional models when needed. |
| Angle Variations | **1.0.2** | Generate new dataset viewpoints with Qwen-Image 2.1 Turbo, from three-quarter and profile views to back, high and low angles. |
| Multi-subject | **1.1.3** | Place 2–8 people in one Krea 2 Test Studio image, each with their own LoRA, strength, description and drawn region. Its panel installs the Krea2 Regional nodes. |
| Prompt Writer | **1.0.2** | Type a few words, or nothing, and **Write** asks your local Ollama or LM Studio model for a complete Test Studio prompt that keeps the place, pose, clothing and light you typed. |
| Full Model Files | **1.0.1** | Prepare INT8 convrot and Turbo files automatically after a full Krea 2 model returns from cloud training. |
| Face Swap | **1.2.0** | Replace the head of a dataset picture with the head of the dataset's reference photo, from its tile or the lightbox: the picture keeps its caption and status, everything outside the head is unchanged, and Undo restores the original. In the Gallery, take the face from another render or an imported picture; the result arrives as a new picture beside the original. A Face Swap page works from the Gallery, a dataset, the Bank or a file, with a before and after view. On that page and in the Gallery viewer, choose **Face only** or **Face and hair**, size the zone with **head coverage** and render **1, 2 or 4** results to keep the best; dataset swaps apply the zone and head coverage you chose. Uses Klein 9B, the LanPaint sampler nodes and face scoring. |
| H3 Video Decoders | **1.0.0** | Prepare and select the optional Sol-H3 video decoder in FP16 or INT8, with verified downloads and ComfyUI compatibility checks. |
| Qwen Watermark Cleaner | **1.1.0** | Clean watermarks in datasets, the Bank and Video Test Studio reference pictures with Qwen-Image 2.1 or its 8-step Turbo engine, with model preparation included. |
| Regenerate 2K | **1.0.1** | Redraw a finished clip at 1080p or 2K while keeping its scene, motion and sound. Prepares its nodes and models; made for GPUs with 32 GB or more. |
| Remove Background Studio | **1.2.0** | Its own page, **✂️ Background Studio**: **Choose from LDS** picks pictures from the Gallery, a bank or a dataset, keeps the main subject or what a few words describe on a grey, white or black background, and **Download** saves the result. **Remove background** also sits on Video Test Studio reference pictures and on a dataset's **Reference photo** card, where **Apply** makes the cut-out the new reference; the previous photo stays in the dataset folder. Its own preparation installs BiRefNet and SAM 3.1 and reuses the files already in your ComfyUI. |
| Civitai Studio | **1.2.0** | Prepare editable LoRA or checkpoint drafts with up to 20 matching Gallery examples, resume uploads, publish video checkpoints and stamp posted images with their LoRA name and strength. Post a finished Test Studio clip to the page of its LoRA or model with its generation data; the posted copy leaves without its embedded workflow. Example uploads omit embedded prompts, metadata and workflows. |
| Art Sources | **1.0.3** | Search Danbooru, Pixiv and JoyReactor from Scrape and the Bank without an account. Each picture keeps its source page, and Danbooru tags can become its caption. |
| Video Frames | **1.1.0** | **Extract frames** adds sharp, well-exposed still frames from videos to a new or existing image dataset: the video files of a folder, or the clips you kept in a Video Bank, with a frame budget per video, optional face filters and a report per video. It decodes the videos itself: its video decoding is prepared once from its page, with nothing else to install. |
| Steppe Upscale | **1.4.0** | Upscale a finished picture to exactly twice or four times its size in one step from the Test Studio image viewer, without repainting it; the larger version arrives beside the original. **Upscale 2×** and **Upscale 4×** also sit under each reference picture of Video Test Studio and put the larger picture in its place. Prepares its nodes and models on first use; needs ComfyUI 0.15.0 or later. |
| Video Crop | **1.0.0** | Crop the top, bottom or sides of a finished Test Studio clip. The result keeps its sound, length and frame rate and arrives as a new clip beside the original. |
| Agent Connection | **1.1.0** | Connect an AI agent (Claude Code, Claude Desktop, Cursor, Codex or any MCP client) to LDS: it can build a dataset from a reference photo or a folder, sort it with LDS's face scores and the member curation tools (Auto-triage, Multi-person reject, Regenerate), caption and export it, then start and follow a training and a checkpoint test. Paid engines, rented GPUs and permanent deletion stay off until you allow them in the plugin's settings, and each of those calls must still confirm. Its page gives the connection to copy for each client. |
| Telegram Archive | **1.1.0** | Archive the photos and videos of your Telegram chats, groups and channels on your computer, one folder per chat. Each run downloads only what is new, skips files you already have and stops before the disk fills up. **Open in Bank** turns a chat into a Bank, and the **Files** tab browses, downloads or deletes what is archived. Needs your own free Telegram API key; the key and the Telegram session stay on your computer. |
| Image Adjust | **1.4.0** | **Adjust** in the Studio image viewer, also opened from the Gallery and the Canvas, edits a picture as you move its settings: light, color, detail and effects, crop and rotate, curves, HSL and color grading, with **Auto**, a histogram and looks you can save and paste. **Save** adds the adjusted picture to the Gallery next to the original, marked 🎚; the original is never changed. Runs on the processor, not the GPU, and prepares its image engine on first use (about 70 MB). |
| Video Editor | **1.2.0** | **Edit** on a finished clip of the Studio opens a video editor that fills the window, with the preview, the settings and the timeline side by side: join clips of the history in any order and trim each one to the frame on a timeline, with cuts or fades, a fade in and out from black, each clip's sound kept or muted, your own music, titles and a speed from 0.25× to 4× per clip. The edited video arrives as a new clip; the originals stay untouched. |
| Video Workflow | **1.0.0** | **Workflow** on a finished video clip of the Studio downloads the ComfyUI workflow that generated it, as a `.json` file ComfyUI opens. A smoothed, neural-rendered or cropped clip gives the workflow of the clip it was made from. |
| Cloud Session | **1.0.1** | On a machine rented with LDS Cloud, the header shows how long the machine has run since it last started and about what that running time has cost. The machine stops by itself when LDS has had nothing to do for 30 minutes (adjustable), after a two-minute countdown with **Keep running**; a stopped machine keeps everything. **Destroy this machine** offers LDS's full backup first, then ends every charge. |

## Latest member updates

> [!IMPORTANT]
> **The public edition is free; member features require an active LDS Member, New Releases or Full Catalogue subscription.** Updates reach [Patreon](https://www.patreon.com/c/Loraperfectgf) members first. Bug fixes also reach the public edition; exclusive features and plugins remain members-only. Link that membership in LDS to use them, including in an already installed version. Your files and datasets remain yours when membership ends.

The public core and public plugins are free under the [PolyForm Noncommercial license](LICENSE), and running them needs no account; optional usage statistics are off by default. External APIs and rented GPUs have their own charges. Public features keep working without a membership.

The [member edition](#latest-member-updates) also trains and tests **MOSS-Image** and **MiniMax H3-Image** LoRAs, with additional editing, refinement and workflow tools.

<table>
  <tr>
    <td width="33%" align="center"><a href="docs/screenshots/studio/photo-shoot.png"><img src="docs/screenshots/studio/photo-shoot.png" alt="Photo shoot set in LDS Studio: camera, backdrop and mannequin" width="100%"></a><br><sub>Photo shoot</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/watermark/flagged-gallery.png"><img src="docs/screenshots/watermark/flagged-gallery.png" alt="Every image the watermark scan flagged, each with its box" width="100%"></a><br><sub>See all flagged</sub></td>
    <td width="33%" align="center"><a href="docs/screenshots/studio/improved-beside-source.png"><img src="docs/screenshots/studio/improved-beside-source.png" alt="Improved picture next to its source in the Studio results" width="100%"></a><br><sub>Improved beside its source</sub></td>
  </tr>
</table>

The following improvements are available in the **2026.12.12.1 member update**. Install the member core from **Settings → Maintenance → Updates** and member plugins from **Plugins → Store / Updates**. The public GitHub download has its own release schedule.

| Area | What's new |
|---|---|
| LDS Studio | In the member edition, Test Studio is now called **LDS Studio**, at the same place in the menu. Its tabs, your history and your links do not change. |
| Photo shoot | The **📷 Photo shoot** mode, beside **Model family** in LDS Studio, opens a photo studio set: click the camera to pick the shot (close-up, full body, 3/4, profile, from behind, low or high angle), the backdrop to describe the background, and the mannequin to choose your characters by their face and describe their outfit, pose and expression. Drag to turn the view around the set, right-drag to move it and scroll to zoom; **Reset view** brings it back. With **Pose control** (Krea 2), the mannequin's pose guides the render through **Depth**, the default, or **OpenPose**, which follows the limbs more closely but can tighten the framing, change the outfit or lose some likeness; Setup or the set installs the pose pieces, and a posed Krea 2 shot keeps its pose under a sampling preset. **✨ Enhance** beside each field adds detail through the local model of the prompt's ✨ Enhance, and **📚** fills it from the Creative Library plugin. A character without a portrait gets one with **Generate portrait**, rendered by its own LoRA. The set writes the prompt for Krea 2 and H3 Image, and each checked character gets its own picture. |
| LoRA Canvas | With Canvas 1.1.1, which the member edition installs from the store, tick checkpoints of several model families, for example Krea 2, MOSS-Image and MiniMax H3-Image, and **Generate** renders them in one launch with the same prompt and seed, one family after the other. Each family after the first has its own card for its base model, CFG and steps. |
| Studio results | **✨ Upscale & improve** on an LDS Studio image puts the result in **Results** next to the image it came from, and still in the Gallery. **◐ Show source** flips between the improved picture and the original at the same zoom. |
| H3 Image workspace | **Create, Edit and Combine** have their own controls. Edit one source or combine up to **16 ordered references**, with a role for each image: in Combine, a **subject** picture keeps its person's face, hair and body, and a **style** picture gives that person its outfit, expression, setting and light. Edit and Combine work at the official **4 MP**, in the first picture's proportions. Import originals from the **Gallery**, filter by the main or additional LoRAs recorded on each image, and keep your selection as you change filters. |
| H3 sampling and finishing | H3 Image starts on the native **Euler** sampler, which kept the most real skin texture in side-by-side tests. The official **prompt enhancer** rewrites your prompt into the detailed description H3 was trained on; **✨ Prompt used** under each result shows the text it sent, and **As typed** sends your prompt unchanged. The enhancer uses the Qwen3.5 9B file that MOSS-Image installs, or a one-time download of about 10 GB. Use the native **6-step** recipe or prepare the optional pDMD adapter for **Turbo at 2, 3 or 4 steps**. Standard refinement supports one, two or three passes: **6, 12 or 18 total sampling steps**, with optional enlargement up to 2× within the size limit, sharpening and film grain. References and settings stay with each result. |
| Krea 2 Edit | Krea 2 Edit runs **Identity Edit v2**, the new version of its identity LoRA, for a closer likeness, sharper skin and textures, and more freedom to change pose, outfit and light. Its install button in **Setup** downloads it once from the LDS server (1.8 GB); the v1.2 file stays selectable in **Settings → Image engines**. Krea settings you never changed move to measured defaults, reference pull **3.0** and **11 steps**, for about 7 seconds more per image. A generation LoRA preset can name its own base model: a run that picks it loads that base for that run only, and stops with the file's name when it is not installed. |
| Generate variations | Klein variations start with the consistency LoRA off (Klein's other edits keep 0.5) and Krea 2 Edit grounds the reference at **512** instead of 768: in tests on three faces, these settings followed the shot cards best. Klein copies the reference's outfit or background less often, with a slightly looser likeness. Klein variations also start from a head crop of the reference photo: in our tests, half as many shots copied its outfit or background, with the same likeness. Values you set yourself stay. |
| Auto-triage | In a dataset that was never analyzed, the **🎯 Auto-triage** card runs **Analyze faces** itself. Once the scores are in, pick a score: **🗑 Delete** removes every scored image below it, files included, and **🔄 Regenerate** makes a new attempt of each generated one. Images you kept ✓ and images without a score are never touched. |
| Watermark review | **See all flagged**, on a Bank's **🚩 Watermarks** panel or next to **Review flagged** in a dataset, shows every image the scan flagged, not only the first 12, each with the box the cleaning will act on. More load as you scroll, a click opens the original, and the box stays in place on an image you turned or edited. |
| Captions | Bank and dataset caption passes keep the model's answer only, so a reasoning vision model no longer writes its thinking into your captions. Captions already stored with that reasoning are cleaned once at the next start, after a backup; one the model cut short is emptied so the next pass writes it again. A pass that stops early says where and why (**Captioning stopped at X/Y**), and **Restart** or **Update** refuses while a pass runs instead of ending it. |
| ComfyUI restart | **↻ Restart ComfyUI** in **Setup** and in **Fix missing ComfyUI nodes** restarts the ComfyUI that LDS started itself, for example to load a node pack you just installed. If renders are running or queued, LDS shows how many would be lost and restarts only once you confirm. |
| Preset library | In **Generate variations**, **📚 Preset library** (beta) lists shot presets prepared by LDS, with the cards they check and the engine and model they run on. **Import** downloads the files you do not have yet and adds the preset to your presets. |
| Dataset import | Paste a screenshot or a copied image into an open dataset with **Ctrl+V**. It is imported like a dropped photo, with the same head-crop choice and size budget. |
| Multi-person triage | **Analyze faces** and **Group by person** count the faces in each picture. **Multi-person** rejects every picture with two or more faces in one click, in a dataset and in the Bank's **Auto-reject**, and **Undo** restores them. Pictures analyzed earlier are counted on their next run. |
| Image Test Studio | Drop an image file or a previous result onto H3 references, the prompt or **Describe**. Earlier results stay in the grid when you change sampling settings, including tests without a LoRA. Each tile shows its settings; generation status sits directly above the bottom shortcuts. Compatible **Always LoRAs** also work without a selected dataset. |
| Image Bank | Clear **Analyze, Review and Create dataset** action groups. Right-click an image to find similar images, or the grid to select a diverse or balanced set, search by description and apply quality-based rejection. Each tool exposes its settings before running. |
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
