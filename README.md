# LoRA Dataset Studio V2

**Create and edit images, train your own LoRAs and make videos from your photos in one local AI studio.**

Build a training dataset from one portrait, remove the background from a photo or turn a still image into a video. Work in your browser with built-in tools and [16 public plugins](#plugins).

- **Try different looks with your LoRA.** Pick three outfits and two poses in [Creative Library](#member-plugins) to generate all six combinations in one batch.
- **Train a LoRA from your photos.** Generate missing views, caption the images and train with [AI Toolkit or Fizgig](#train-a-lora-with-ai-toolkit-or-fizgig). Compare saved versions side by side.
- **Replace a character in your video using one portrait.** With Character Swap in [Creative Library](#member-plugins), replace the whole character or just the head.

[**Install**](#setup--install) · [7-minute LoRA demo](#character-lora-demo) · [Patreon tutorials](#patreon-tutorials) · [What it does](#what-it-does) · [FAQ](#lora-training-faq) · [GPU requirements](#minimum-requirements) · [Docs](docs/README.md) · [Discord](https://discord.gg/RYmF7qMfdh)

<table>
  <tr>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/02-workspace.png"><img src="docs/screenshots/02-workspace.png" alt="Training images of the same character from different angles" width="100%"></a><br><sub>Build a dataset from one portrait</sub></td>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/release/remove-background-editor.png"><img src="docs/screenshots/release/remove-background-editor.png" alt="A person cut out of a photo in the Remove Background editor, on a transparent background" width="100%"></a><br><sub>Remove the background from a photo</sub></td>
  </tr>
</table>

## Plugins

Open **Plugins → All** to choose the tools you need. Each card lists the requirements. You can install several plugins in one go.

| I want to… | [16 public plugins](https://github.com/perfectgf/lora-dataset-studio-public-plugins) | [29 additional member plugins](#member-plugins) |
|---|---|---|
| Generate images from my photos | [Camera angles](bundled/camera_angles/), [360° Panorama](bundled/panorama_360/), [API image engines](bundled/api_engines/) | Creative Library, Multi-subject, Angle Variations, Prompt Writer |
| Edit or restore a picture | [Remove Background](bundled/remove_background/), [SeedVR2](bundled/seedvr2/), [Klein Improve](bundled/image_upscale/) | Studio Light, Face Swap, Image Adjust, Remove Background Studio, PiD 4K Upscale, Steppe Upscale, Qwen Watermark Cleaner |
| Build a dataset from photos or videos | [Dataset Forge](bundled/qwen_dataset/), [Web scraping](bundled/scrape/) | Dataset Pilot, Video Frames, Art Sources, Telegram Archive |
| Train, compare or merge models | [Cloud training](bundled/cloud_training/), [Canvas](bundled/canvas/), [Model tools](bundled/model_tools/), [Resource monitor](bundled/resource_monitor/) | LoRA Manager, Full Model Files, Cloud Session, Agent Connection |
| [Animate a photo](docs/faq/photo-to-video.md) or [replace a video background](docs/faq/replace-video-background.md) | [Video lane](bundled/video/), [MoBack](bundled/moback/) | Film Director, First-person POV, Video Studio, H3 Video Decoders, Video Crop, Video Upscale, Regenerate 2K, Video Workflow |
| Share a dataset, a LoRA or a video | [Publish to Hugging Face](bundled/hf_publish/), [Publish to Civitai](bundled/civitai_publish/) | Civitai Studio, RedGIFs |

## Train a LoRA with AI Toolkit or Fizgig

**Train on the same dataset and compare saved versions of your LoRA.** You can keep both trainers installed and choose one for each run. Compare the previews in **Runs** to see which version preserves the face and still follows your prompt.

The GitHub download supports [AI Toolkit](https://github.com/ostris/ai-toolkit). The [member update](#latest-member-updates) integrates both AI Toolkit and [Fizgig](https://github.com/shootthesound/Fizgig). Choose the trainer in your dataset’s **Training** tab. Local training is built in and needs no plugin.

**Start with settings for your model.** Members can choose from **60 LoRA training presets**. Filter by trainer and model, then review and adjust the settings before you start.

| Trainer | Published presets | How to reuse your own settings |
|---|---|---|
| AI Toolkit | 25 | Train in steps. Save your recipe under **My presets** and export or import it as a JSON file. |
| Fizgig | 35 | Train in epochs. Your browser remembers the settings for each dataset and model. |

[Compare AI Toolkit and Fizgig on your photos](docs/faq/which-lora-trainer.md) · [Training tutorials](#datasets-and-lora-training) · [Compare checkpoints side by side](#pick-the-best-checkpoint-with-evidence) · [Train on a rented GPU](#train-and-generate-in-the-cloud)

## Character LoRA demo

Watch a portrait become a [training dataset](#build-a-dataset-from-one-photo), then see how to train a LoRA and test it on new prompts.

https://github.com/user-attachments/assets/d51ff89c-34e9-41a9-b47d-08939a8c867b

People shown in the demo and screenshots are AI-generated.

> [!WARNING]
> **No affiliation with loradataset.com.** That website is not operated, endorsed, or supported by the LoRA Dataset Studio team. Any payments made to that service do not support this project. Use this repository and the links provided here to find our official downloads and community channels.

## What it does

The whole studio at a glance. Lines marked `member` need a [membership](#latest-member-updates). Everything else is free for noncommercial use, and the [plugin list](#plugins) has a few more add-ons.

**📷 Datasets**

- **Generate variations** builds a dataset from one photo with new angles, expressions and outfits, on your computer or through Gemini, ChatGPT or OpenRouter.
- **Image Bank** sorts a big folder. Search by description, group faces and spot duplicates, blurry shots and missing views.
- **Captions** follow the model you train, as sentences or tags. Compare them on one photo, then edit the whole set in batches.
- **Cleanup** crops, scores face similarity, finds similar images and removes watermarks or burned-in text.
- **Web scraping** imports pictures and clips from Reddit, Pexels or a gallery page.
- **Body** `member` generates 14 body shots from one front photo, even if the face is out of frame.
- **Dataset Pilot** `member` builds one face dataset per person from your references and resumes after a stop.
- **Video Frames, Art Sources and Telegram Archive** `member` collect images from your videos, art sites and Telegram chats.

**🧠 LoRA training & cloud**

- **AI Toolkit** trains characters, styles, concepts and sliders from your browser for Krea 2, FLUX.1, FLUX.2 Klein, Qwen-Image 2.1, Z-Image, SDXL and Anima.
- **Cloud training** rents a GPU, follows the run and brings your LoRAs home. It can also train a full Krea 2 model.
- **LDS Cloud** runs the whole studio on a rented GPU and brings your work back.
- **Checkpoint tests** compare saved versions with the same prompt and seed, at several strengths.
- **Canvas** puts all your runs on one board to compare and blend them. **Model tools** merges LoRAs into a checkpoint.
- **Fizgig, 60 presets and more models** `member` give you a second trainer, ready-made settings, and LoRAs for Ideogram 4.6, MOSS-Image and MiniMax H3-Image.
- **LoRA Manager** `member` combines LoRAs from different datasets, imports yours and bakes them into a checkpoint.

**🎨 Images & Studio**

- **Test Studio** generates with your LoRAs or a base model alone. Reuse prompts from Civitai’s top images and run several in one batch.
- **Ideogram 4.6** writes readable text in an image, repaints one area, extends the frame or draws variants.
- **Camera angles** shows your photo from another viewpoint. **360° Panorama** turns photos or a description into a place you can look around in.
- **Remove Background** cuts out your subject. **SeedVR2** and **Klein Improve** restore and upscale a picture.
- **Creative Library and Prompt Writer** `member` build a prompt from illustrated outfits, poses and scenes, or from a few words.
- **Photo shoot and Multi-subject** `member` let you pose a character in 3D, or put two to eight in one picture, each with its own LoRA.
- **MiniMax H3-Image** `member` creates or edits a picture, or combines up to 16 references.
- **Studio Light, Image Adjust, Face Swap and Steppe** `member` relight a picture, correct its colors, change the face or enlarge it up to four times.

**🎬 Film & video**

- **Video lane** turns a photo or a prompt into a clip of up to 15 seconds. Extend it or smooth the motion.
- **MoBack** changes the background and lighting of your clip without a mask.
- **Video datasets (beta)** cut footage into captioned clips to train a video LoRA, which is still experimental.
- **Character Swap** `member` replaces a character in your video, or just the head, using one portrait.
- **Film Director (beta)** `member` turns a story and cast photos into a storyboard, then a film with sound. Redo one shot without touching the others.
- **First-person POV (beta)** `member` shows your footage through your subject’s eyes.
- **Video Studio, Video Crop and Video Upscale** `member` trim, join and reframe clips, add titles and music, and double the resolution.

**🛠️ Everyday tools**

- **Gallery** keeps every image with the prompt and settings that made it.
- **Backup and export** save a dataset with its captions and runs, make a training ZIP or copy a LoRA to ComfyUI.
- **Publishing** sends a dataset to Hugging Face, or a model and its example images to Civitai.
- **Phone access** opens LDS on your phone or tablet through a protected connection.
- **Agent Connection** `member` lets Claude Code, Codex or another AI assistant build datasets, train and create images for you.
- **Civitai Studio and RedGIFs** `member` prepare a complete model page or post a finished clip.

Details and screenshots: [Images](#create-and-edit-images-from-your-own-photos) · [Datasets](#build-a-dataset-from-one-photo) · [Image Bank](#sort-a-big-folder-with-the-image-bank) · [Training](#train-without-writing-a-config) · [Video](#turn-a-photo-or-a-story-into-a-video) · [Export](#keep-control-of-your-files)

### Create and edit images from your own photos

**Change the camera angle without taking another photo.** Start with a portrait and generate a profile or a wider view. Change the outfit or lighting with Krea 2 Edit, remove the background, or restore detail with SeedVR2. Use the result as a new reference, a training image or the first frame of a video.

**Put your LoRA characters in one scene.** With the Multi-subject [member plugin](#member-plugins), draw a region for each of two to eight characters. Give each one a LoRA and a description. You can also pose and frame your character in 3D before generating a portrait in the member edition.

<table>
  <tr>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/release/camera-angles-picker.png"><img src="docs/screenshots/release/camera-angles-picker.png" alt="Choose a new angle for your photo" width="100%"></a><br><sub>Choose a new angle for your photo</sub></td>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/studio/photo-shoot.png"><img src="docs/screenshots/studio/photo-shoot.png" alt="Pose and frame a character in 3D" width="100%"></a><br><sub>Pose and frame a character in 3D</sub></td>
  </tr>
</table>

### Build a dataset from one photo

**Fill in the shots your dataset is missing.** Start with a reference photo or import a folder or ZIP. Pick the expressions, poses and viewpoints you need. Generate variations locally with Dataset Forge or through an image service, then keep the ones that match your subject. You can also build datasets for a style or a concept.

### Sort a big folder with the Image Bank

**Find near-duplicates and decide which photos to keep.** Search by description, group similar faces and spot blurry shots. Check the balance between close-ups, profiles and full-body shots before sending your selection to a dataset.

### Curate, caption and clean

Crop the images, review masks and compare automatic captions on one photo before applying them to the whole set. Edit captions individually or in batches and export your images with matching `.txt` files.

<table>
  <tr>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/bank/bank-overview.png"><img src="docs/screenshots/bank/bank-overview.png" alt="Find missing shots in a folder of photos" width="100%"></a><br><sub>Find missing shots in a folder of photos</sub></td>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/03-curate.png"><img src="docs/screenshots/03-curate.png" alt="Review the images your LoRA will learn from" width="100%"></a><br><sub>Review the images your LoRA will learn from</sub></td>
  </tr>
</table>

### Train without writing a config

Choose a [trainer and preset](#train-a-lora-with-ai-toolkit-or-fizgig), review the settings and start the run in your browser. You can train on your own GPU or send a supported job to a rented GPU. Follow the run and save intermediate versions along the way.

### Pick the best checkpoint with evidence

**See what changes between two versions of your LoRA.** In Test Studio (LDS Studio in the member edition), use the same prompt and seed for each checkpoint, try several strengths and compare the results side by side. Keep the version you prefer, combine LoRAs on Canvas or use your favorite in a new scene.

<table>
  <tr>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/training/runs-hub.png"><img src="docs/screenshots/training/runs-hub.png" alt="Follow your training runs" width="100%"></a><br><sub>Follow your training runs</sub></td>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/studio/studio-grid.png"><img src="docs/screenshots/studio/studio-grid.png" alt="Compare two checkpoints at four strengths" width="100%"></a><br><sub>Compare two checkpoints at four strengths</sub></td>
  </tr>
</table>

### Turn a photo or a story into a video

**[Turn your photo into a video](docs/faq/photo-to-video.md).** Set a portrait as the first frame and describe a movement. Video lane generates a MiniMax H3 clip up to 15 seconds long. You can extend the clip or smooth the motion.

**[Replace a video background without drawing a mask](docs/faq/replace-video-background.md).** Open your clip in MoBack, describe the new setting or add a background photo, then compare the result with your original.

**Make a short film from your story and character photos.** With Film Director, assign your cast, review the storyboard and render scenes with sound. Redo one shot without touching the others. Trim clips, add titles and music, then export the finished film with Video Studio. Both are [member plugins](#member-plugins). Choose a local writer to keep your script on your computer.

### Build video datasets (beta)

Cut footage into shots, check the framing, subtitles and sound, then caption the clips for a video LoRA. To train an image LoRA from the same footage, use the Video Frames member plugin to extract sharp stills. See [video model support and limits](docs/guide/features.md#video-bank-beta--first-release-read-the-limits).

### Keep control of your files

Back up a dataset with its captions and run history, export a training ZIP or copy your LoRA to ComfyUI. You can publish a dataset to Hugging Face, share a model with example images on Civitai or post a finished clip through the RedGIFs member plugin.

[Feature reference](docs/guide/features.md) · [Step-by-step guides](docs/guide/using-the-app.md)

## Screenshots

<table>
  <tr>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/curate/improve-compare.png"><img src="docs/screenshots/curate/improve-compare.png" alt="The same portrait before and after Klein Improve, side by side at the same scale" width="100%"></a><br><sub>Check an improved photo against the original</sub></td>
    <td width="50%" align="center" valign="top"><a href="docs/screenshots/canvas/canvas-board.png"><img src="docs/screenshots/canvas/canvas-board.png" alt="Training runs and saved LoRA checkpoints arranged on a Canvas board" width="100%"></a><br><sub>Compare and blend your LoRAs on Canvas</sub></td>
  </tr>
</table>

[More screenshots](docs/guide/features.md#a-quick-visual-tour)

## Patreon tutorials

In the **“I integrated”** series, I show you how to use these tools with your own photos, datasets and clips. Some tutorials use [member features](#latest-member-updates) or [member plugins](#member-plugins).

### Datasets and LoRA training

- [Train the same dataset with AI Toolkit or Fizgig and compare saved versions](https://www.patreon.com/Loraperfectgf/posts/i-integrated-two-178741770)
- [Start with settings for your model using 60 LoRA training presets](https://www.patreon.com/Loraperfectgf/posts/i-integrated-60-178817138)
- [Generate new camera angles from one photo](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179048915)
- [Extract sharp frames from your videos for a training dataset](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049305)
- [Find near-duplicates and decide which photos to keep](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178817286)
- [Restore your datasets and LoRAs on another machine with LDS Cloud](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049421)

### Photos and characters

- [Pose and frame your own characters in 3D](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049379)
- [Put your LoRA characters in one scene](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049152)
- [Change the lighting in an existing portrait](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178816551)
- [Edit just one part of a photo with masked inpainting](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178816933)
- [Refine a MOSS image at higher resolution in a second pass](https://www.patreon.com/Loraperfectgf/posts/i-integrated-two-179029303)
- [Describe a place or add photos of it, and look all around it](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179133338)

### Video and filmmaking

- [Turn your own story into a short film and redo a single shot](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179123344)
- [Plan scenes on a storyboard and check continuity across cuts](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178817201)
- [Replace a character in a video using one portrait](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178550269)
- [Turn your footage into a first-person video](https://www.patreon.com/Loraperfectgf/posts/i-integrated-pov-178817398)
- [Add or replace an object in a moving shot](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178817334)
- [Change a video background without drawing a mask](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178608838)
- [Preview a one-second sample before upscaling your video to twice its width and height](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179049341)

## Setup & install

1. Download `LoRA-Dataset-Studio-windows.zip` from the [latest release](https://github.com/perfectgf/lora-dataset-studio/releases/latest) and extract it into a new folder.
2. Double-click `start.bat`. It prepares Python and opens LDS in your browser.
3. Follow **Setup** to connect or install a [local trainer](#train-a-lora-with-ai-toolkit-or-fizgig) on an NVIDIA PC or prepare [ComfyUI](https://github.com/comfyanonymous/ComfyUI) for local generation. LDS supplies the workflows so you can generate and edit from the browser.

| Installation | Instructions |
|---|---|
| Git checkout or manual Python environment | [Native installation](docs/guide/installation.md#windows) |
| Linux or macOS | [`start.sh` launcher](docs/guide/installation.md#linux-and-macos) |
| Docker with an existing or fresh ComfyUI | [Docker guide](docs/guide/docker.md) |
| Docker without a GPU | [API-only setup](docs/guide/installation.md#docker-without-a-gpu) |
| Pinokio | [One-click installation](docs/guide/installation.md#pinokio) |
| Rented RunPod GPU | [RunPod guide](docs/guide/runpod.md) |
| Rent a GPU from inside LDS | [LDS Cloud](docs/guide/vast.md) |

### Train and generate in the cloud

**Train on a rented GPU** with [Cloud training](bundled/cloud_training/). Follow the run and bring the saved LoRAs back to your computer. Available models depend on the trainer. Cloud training with Fizgig requires an active membership.

**Run the whole studio on a rented GPU** with [LDS Cloud](docs/guide/vast.md). Send datasets from your computer and bring your work back. LDS copies your configured service keys to the rented machine. Your [vast.ai](https://cloud.vast.ai/?ref_id=683073) key stays on your computer. The Windows download includes LDS Cloud since version 2026.11.16.7. If it is missing from your menu, update LDS first in **Settings → Maintenance → Updates**.

Check [what the backup includes](docs/guide/vast.md#your-work-and-your-cloud-profile) before removing a machine. Older versions can omit videos and image banks. Download models you merged or added by hand. **Stop** keeps storage charges running. **Destroy** erases the disk and ends the rental.

### Minimum requirements

You can import, organize, crop, caption by hand and export on a computer without a GPU. For local generation and training, check the [hardware guide](docs/guide/requirements.md) before downloading models.

| What you want to do | Smallest NVIDIA card |
|---|---|
| Import, sort, crop, caption by hand, export | No GPU |
| Caption automatically | About 8 GB |
| Generate dataset shots locally | About 16 GB |
| Train Z-Image or SDXL | 16 GB |
| Train FLUX.2 Klein 4B | 16 to 24 GB (32 to 48 GB for 9B) |
| Train Krea 2 | 24 GB at 1024 px. Use 768 px below 24 GB |
| Train FLUX.1 | About 24 GB |
| Train Anima | About 10 GB, an estimate for this 2B model, not a measurement |

These estimates use a 24 GB reference card. Training below 16 GB has not been measured. The Windows launcher downloads Python 3.12 if needed. See [installation and dependencies](docs/guide/installation.md#external-tools) for other setups.

## Latest member updates

**The public core and the public plugins are free for noncommercial use.** You can run them without an account. [Patreon](https://www.patreon.com/c/Loraperfectgf) members receive updates first. Reserved features and plugins require an active, linked **LDS Member**, **New Releases** or **Full Catalogue** subscription. Your files stay yours when it ends.

Update LDS in **Settings → Maintenance → Updates** and plugins in **Plugins → Updates**. Open **What’s new** for the changes in your version, including trainer and model support. In the member edition you can also train and test MOSS-Image and MiniMax H3-Image LoRAs. Public downloads have their own [release history](https://github.com/perfectgf/lora-dataset-studio/releases).

For Git and Pinokio installations, updates fast-forward to a verified release. ZIP updates retain datasets, media, settings and history. Docker installations from the Windows ZIP use `update-docker.bat patreon` on the host for member updates. See the [installation guide](docs/guide/installation.md) or [migrate from V1](docs/guide/migrate-to-v2.md).

### Member plugins

The [plugin list](#plugins) groups the 29 additional plugins by task. Members also get expanded editions of five public plugins. For example, Camera angles lets you try Qwen and Ideogram on the same photo, and Canvas can compare model families in a single batch. Web scraping adds supported short-video sources, SeedVR2 can prepare tiled upscaling for portable ComfyUI on Windows, and Video lane brings in results from video extensions.

Check each plugin’s card before installing. Some features are experimental. External providers and rented GPUs charge separately. Model terms apply, including MiniMax H3 territory restrictions and noncommercial limits on Iris-360 and RMBG 3.0. Pexels requires explicit dataset/ML authorization.

## Documentation

Official links for **LoRA Dataset Studio (LDS) by perfectgf** · [GitHub repository](https://github.com/perfectgf/lora-dataset-studio) · [Guides and tutorials](https://perfectgf.github.io/lora-dataset-studio/)

- [Getting started](docs/guide/getting-started.md) and [end-to-end workflow](docs/guide/workflow.md)
- [Task instructions](docs/guide/using-the-app.md), [dataset quality](docs/DATASET_GUIDE.md) and the full [LoRA training guide](docs/LORA_TRAINING_GUIDE.md)
- [Settings, models and paths](docs/guide/settings-reference.md), [external tools and API keys](docs/guide/installation.md#external-tools)
- [Troubleshooting](docs/guide/troubleshooting.md) and [known limitations](docs/guide/known-limitations.md)
- [Plugin SDK and package guide](docs/plugins/README.md), [frequently asked questions](docs/faq/README.md) and [documentation index](docs/README.md)

## LoRA training FAQ

### [How do I train a consistent character LoRA from one or a few photos?](docs/faq/character-lora-from-one-photo.md)

Start a Character dataset and choose a reference photo. Generate the missing views, review face similarity and remove shots where the character changes. Include close-ups and full-body shots in different settings.

### [How many images do I need to train a LoRA?](docs/faq/how-many-images-to-train-a-lora.md)

For a character, start with around 25 varied images. The minimum depends on the model. Check your dataset for repeated poses and missing angles before adding more.

### [Tags or natural language captions? Where does the trigger word go?](docs/faq/lora-captions-tags-or-natural-language.md)

LDS suggests a caption style for your model and adds the trigger word on export. Describe what should vary between images, such as outfits and backgrounds.

### [Which base model should I train my LoRA on?](docs/faq/which-base-model-for-a-lora.md)

Choose the model you plan to generate with. Supported families include Krea 2, FLUX.1, FLUX.2 Klein, Qwen-Image 2.1, Z-Image, SDXL and Anima. Check the available variants in your trainer before preparing the dataset.

### [What steps, rank and learning rate should I use?](docs/faq/lora-steps-rank-learning-rate.md)

Start with a [preset for your trainer and model](#train-a-lora-with-ai-toolkit-or-fizgig). AI Toolkit can suggest a step count based on the dataset size. In Fizgig, choose how many passes to make through the dataset. Save previews along the way to see when the LoRA starts repeating your training images.

### [Which LoRA trainer should I use? Do I need the command line?](docs/faq/which-lora-trainer.md)

Train from your browser with AI Toolkit in the GitHub version or choose between AI Toolkit and Fizgig in the member update. On an NVIDIA PC with that update, **Setup → Train a LoRA locally** lets you install either or both in separate folders. Choose a compatible model, reuse your training settings and compare saved checkpoints on the same photos. Members can start with one of 60 published presets.

### [How much VRAM do I need to train a LoRA?](docs/faq/lora-training-vram.md)

Many image models start around 16 to 24 GB. See [minimum requirements by model](#minimum-requirements) and [cloud options](#train-and-generate-in-the-cloud).

### [How do I pick the best epoch or checkpoint?](docs/faq/pick-the-best-lora-checkpoint.md)

Test each saved version against prompts you did not use for training. Keep the seed fixed and compare likeness, details and how closely each result follows the prompt.

### [Can I train a style or concept LoRA?](docs/faq/style-and-concept-loras.md)

Yes. Choose **Style** or **Concept** when creating the dataset. LDS adjusts captions and training recommendations to match.

### [Can I train a video LoRA (Wan 2.2, LTX-2, MiniMax H3)?](docs/faq/video-lora-training.md)

Video training is experimental. Video lane prepares clips and trains supported models with AI Toolkit. The [video guide](docs/guide/features.md#video-bank-beta--first-release-read-the-limits) explains which runs have been tested.

### [Do I need to know ComfyUI?](docs/faq/do-i-need-comfyui.md)

LDS runs the workflows for you. Connect an existing ComfyUI installation or set one up for local generation.

### Can I generate images and videos without training a LoRA?

Yes. Use a reference photo to [generate new images](#create-and-edit-images-from-your-own-photos) with Krea 2 Edit, FLUX.2 Klein or Qwen-Image 2.1. You can also [turn an image into a video](#turn-a-photo-or-a-story-into-a-video) with MiniMax H3 or edit a clip you already have.

### [How do I turn a photo into a video locally?](docs/faq/photo-to-video.md)

In LoRA Dataset Studio, open **Test Studio → Video** with the free Video lane plugin. Add your photo as the first frame and describe the motion. MiniMax H3 runs through your local ComfyUI. A second photo can guide the last frame.

### [Can I replace the background of my video without drawing a mask?](docs/faq/replace-video-background.md)

Yes. The free MoBack plugin lets you change the background and lighting of a shot using a description or your own photos. Compare the edited section with your source before saving it.

### Can I make a short film from my script and character photos?

Yes. In the [Film Director member plugin](#member-plugins), assign a reference photo to each character and review the storyboard before rendering the scenes. If one shot breaks continuity, render just that shot again. See the [filmmaking tutorials](#video-and-filmmaking).

### Can I replace a character in my own video using one photo?

Open Character Swap in [Creative Library](#member-plugins), add your clip and a reference portrait, then choose whether to replace the head or the whole character. See the [Character Swap walkthrough](#video-and-filmmaking).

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
