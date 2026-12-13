const e=`# Using the app\r
\r
The workspace is a **guided flow**: each stage stays folded until the one\r
before it is done, and the progress rail on the left tells you where you are\r
and what's blocking the next step. You never have to guess what comes next —\r
this chapter just explains what each stage does and where the useful buttons\r
hide.\r
\r
The walkthrough below follows a **character** dataset end to end because it\r
exercises the most stages; **concept**, **style** and the **image bank** each\r
get their own section after it. The flow is the same for all of them — only the\r
captioning rules and a few guards change with the dataset kind.\r
\r
---\r
\r
## The character walkthrough (reference photo → trained LoRA)\r
\r
1. **Create the dataset** — Datasets → New. Pick **Character**, name it, set a\r
   **trigger word** (the token your prompts will use), and choose the **target\r
   model** (Z-Image / SDXL / Krea 2 / FLUX.1 / FLUX.2 Klein / Anima / Qwen-Image 2.1 — changes the caption\r
   style; you can change it later).\r
2. **Upload the reference photo.** The app head-crops it automatically; use the\r
   crop editor (or *Reset to auto*) if the framing is off. Up to 3 extra angles\r
   can be added for multi-view consistency. **✦ Edit** retouches the reference\r
   itself from a prompt ("plain studio-grey background", "add glasses") through\r
   **any engine that generates** — and shows you a Before/After to Keep or\r
   Discard. **Klein** and **Krea 2 Edit** run it on your own ComfyUI: free,\r
   private, and the sane choice when you expect to retry the prompt a few times;\r
   they appear only when your ComfyUI can actually run them, and say what is\r
   missing when it nearly can. **Nano Banana Pro, ChatGPT and OpenRouter** charge\r
   per edit, on the model set in *Settings › Image engines*. The engines differ in\r
   what else they look at: the API ones take the dataset's extra references *and*\r
   images you drop into the dialog, Klein takes the dataset's extra references,\r
   and Krea takes none of them — it reads **one image you add in the dialog\r
   itself**, because its spare slot was trained for a *different* subject\r
   (another person, or a scene to place yours in) rather than another angle of\r
   the same face. So: extra angles go on the reference card and strengthen\r
   identity everywhere; Krea's second image goes in the dialog and composes that\r
   one edit. The dialog says all of this before you press Generate.\r
3. **Generate variations** — pick an engine (Nano Banana Pro, ChatGPT,\r
   OpenRouter, or local Klein) and fire the **variation catalog**: 53 shots\r
   across expression, angle, lighting, framing, outfit and background, each\r
   wrapped in an identity guard so the face stays the same person.\r
4. **Import** your own photos too (drag & drop) — each is auto-cropped to the\r
   face on the way in.\r
5. **Auto-classify framing.** A local vision model tags every image\r
   **face / bust / body / back**; the badges feed the composition meter.\r
6. **Curate** — keep / reject / crop, guided by the live meter targeting\r
   **12 face · 6 bust · 6 body · 1 back**. Watch the face-similarity badges\r
   (green = strong match, orange = review) to drop off-identity shots before\r
   they poison training.\r
7. **Caption** — one click captions the kept set (prose or booru tags,\r
   matched to the target model). The **identity-leak check** flags any caption\r
   that describes a trait currently set to Omit (face/eyes/skin, and by default\r
   hair). ⚙️ Options lets you Describe hair, makeup, facial hair or glasses so\r
   they stay prompt-controllable. Fix every flagged caption. A find/replace +\r
   tag-frequency panel sweeps the whole set at once; its **💾 Write .txt\r
   files** button drops a kohya-style \`<image>.txt\` next to each kept image\r
   in the dataset folder (same format as the export ZIP) for external tools.\r
8. **Fix individual shots** — every generated tile has a ✏️ button: edit the\r
   exact prompt that made it and regenerate in place, without losing the rest.\r
9. **Train** — the pre-flight check runs the full checklist (count, balance,\r
   captions, leaks, duplicates). It no longer *blocks*: leaking captions and\r
   near-duplicates are editable right inside the confirm, and missing captions\r
   just ask you to **Start anyway** (captions stay strongly recommended). Steps\r
   are computed automatically; ⚙️ Advanced options exposes every knob (each with\r
   its own why/how) and a **Presets** row — apply a shipped ★ recipe (*Krea\r
   character*, *Concept*, *Style*) or save/import/export your own as a JSON.\r
   No GPU? **☁️ Train in cloud** rents one per run. Watch this run — and every\r
   other, cloud or local — from the **🏋️ Runs** tab, where you can retry a\r
   failed run (↻), continue a finished cloud run for more steps (▶), and download\r
   the LoRA.\r
10. **Pick the best checkpoint** — open the **Test Studio** from the dataset:\r
    grid-test checkpoint × strength, vote, rank by face similarity, and star ★\r
    the winning settings. The last checkpoint is almost never the best one.\r
    The **Steps** picker includes 1–5 alongside the usual presets: three values\r
    are visible at a time, with **− / +** to browse. Browsing keeps your selections;\r
    **Selected** lists all step counts that will run, including those off-screen.\r
11. **Export** — at any point, **Export ZIP** gives you the curated, captioned\r
    set as a standard ai-toolkit dataset. Nothing is locked in.\r
\r
## Retry a reference edit\r
\r
After an **✦ Edit** candidate appears, **Retry** repeats the exact prompt, selected\r
engine and temporary reference files used for that candidate. Use **Try another\r
prompt** only when you want to change the instruction. The candidate also names the\r
engine/API that actually returned it, so you can see which service produced the\r
image before you Keep or Discard it.\r
\r
## Test a run straight from Runs\r
\r
The **🏋️ Runs** hub is also a shortcut back to the right **Test Studio**. Every\r
active or recent run that still has a dataset shows **🧪 Test in Studio** beside\r
its actions. Click it to open Studio with that run’s dataset already selected —\r
there is no need to return to the library and find the dataset first. The button\r
is also available on a folded Recent dataset group, so you can start comparing\r
checkpoints without expanding its run history.\r
\r
## Using a full model you trained\r
\r
Training the **whole model** (rather than a LoRA adapter) produces something\r
different from a checkpoint, and **📦 Checkpoints & LoRAs** lists it in its own\r
**🧱 Full models** block for exactly that reason.\r
\r
A delivered run leaves up to two files, and they are not interchangeable:\r
\r
- the **full-precision master** (~26 GB). This is the only file you can train\r
  again or resume from. It is **never** sent to ComfyUI — 26 GB of a model folder\r
  to do a job the smaller file does better;\r
- the **fp8 twin** (~13 GB). This is the inference format: the file ComfyUI loads\r
  with **Load Diffusion Model**.\r
\r
If the run has a master but no twin, **✨ Quantize to fp8** makes one. It works\r
whether the master is on this computer or only in the run's private Hugging Face\r
repository — in the second case it is downloaded first, with progress, and the\r
transfer can be stopped and resumed. Once the twin exists, **→ Send to ComfyUI**\r
puts it where ComfyUI looks. On the same drive that is a hard link: instant, and\r
it costs no extra disk space.\r
\r
**🗑 Trash** moves one of those files to the app trash, so a mis-click on a file\r
that cost hours of GPU is recoverable.\r
\r
**A run whose model is only on Hugging Face is not a lost run.** It shows\r
**☁ on Hugging Face** on the board and in its card, and the app refuses to remove\r
it: doing so would discard the only record of where that model is.\r
\r
## Testing a full model\r
\r
Once the fp8 twin is in ComfyUI, the **Test Studio** lists it as a base and\r
**🧪 Test in Studio** opens straight onto it, with its own sample settings filled\r
in. That matters: a full model trained here is **undistilled**, so it wants a\r
real CFG and a real step count (CFG 4 / 25 steps for Krea 2). The family's\r
few-step Turbo defaults render a blurry sketch on it that reads as a failed\r
training.\r
\r
Open **Test Studio → Base model only**, choose the **Model family** and its\r
**Base model**, then enter a prompt or select a prompt batch. No trained dataset\r
or LoRA is required. CFG, steps, format, seed and images per configuration work\r
as usual. Images are saved in a **Test Studio · … (base model)** dataset; the\r
latest run for each family reopens when you return, including Stop and Resume.\r
Select a LoRA above whenever you want to test its effect or compare checkpoints.\r
\r
**MOSS-Image** is available in **Base model only**. It uses the SFT BF16 model,\r
Qwen3.5 9B INT8 text encoder and FLUX.2 VAE. Compatible files already present in\r
ComfyUI's model folders are reused. Download missing files from the Studio, and\r
use **Fix missing ComfyUI nodes → Install MOSS-Image loaders** when needed.\r
Let queued jobs finish, restart ComfyUI, then check the nodes again. A ComfyUI\r
version with Qwen3.5 support is required. The default is 50 steps, CFG 3,\r
Euler / sgm_uniform, shift 5 and negative-branch skipping at layer 22.\r
This integration generates images from text; MOSS LoRA testing and photo editing\r
are not exposed.\r
\r
## Image formats in the Test Studio\r
\r
The Studio renders 14 image formats. The usual five (9:16, 3:4, 1:1, 4:3, 16:9)\r
are one click away; **More formats** lists 9:20, 10:16, 2:3, 4:5, 5:4, 3:2,\r
16:10, 2:1 and 21:9. In a single-dataset test, every format is also a format\r
axis. Each model family gets sizes it can render: SDXL keeps its long side near\r
1024 px (times the resolution multiplier), Qwen-Image 2.1 stays on its 32-pixel\r
grid and MOSS-Image stops at 4 MP. The **Resolution** chips show the exact size\r
that will be generated.\r
\r
## Reuse the prompt of an image\r
\r
To reuse the prompt of a picture, drop it on the Test Studio prompt field. It can\r
be a Studio result dragged from the page, an image from the LDS output folders, a\r
PNG made by ComfyUI, A1111 or Forge (A1111/Forge JPEG and WebP files work too),\r
or a PNG from another tool that writes a plain \`prompt\` text. An LDS image gives\r
back the prompt typed in the Studio, without the trigger word; a ComfyUI image\r
gives the text that feeds its sampler's positive input. The new prompt replaces\r
the field at once and **Undo** beside the label brings your text back. When the\r
image carries no prompt, a short note says so and your prompt stays as it was.\r
The image is read on your machine only.\r
\r
## The generation queue\r
\r
Everything that renders locally goes through one queue: your ComfyUI runs a\r
single job at a time, whether it was asked for from a dataset, the Test Studio,\r
the Canvas or the Bank. So you do not have to wait for one thing to finish\r
before starting the next — launch an **✨ Upscale & improve** batch, then a\r
**⚡ Generate**, then a retry on a tile, and they line up and run in turn.\r
\r
The dock in the bottom-left corner is that queue. It appears only when there is\r
something in it, and shows, top to bottom: what the GPU is working on right now,\r
then what is waiting behind it, in the order it will be taken. Each line names\r
where the job came from and which dataset it belongs to, so two datasets feeding\r
the same queue are never confused for one another.\r
\r
Two buttons per line:\r
\r
- **↑** sends a waiting job to the front. Only the wait can be re-ordered — a\r
  job already on the GPU has nothing left to re-order, and says so.\r
- **✕** cancels that one job. This is not **⏹ Stop generation**, which ends a\r
  whole batch: cancelling here drops a single job and leaves its tile marked\r
  failed, and **Retry** on that tile queues it again.\r
\r
Some jobs cannot be cancelled from the dock, and say who owns them instead: a\r
watermark inpaint belongs to the 🧽 Clean watermarks pass, and a reference edit\r
to the ✦ Edit reference panel. Both are being waited on by the pass that started\r
them, and each has its own Stop where it lives. A **paused** line means ComfyUI\r
stopped answering — that one is resolved from the recovery banner at the top of\r
the screen, not from here.\r
\r
Two things still take the GPU exclusively and are not queued behind anything:\r
a training run, and a vision pass (captioning, framing, face analysis). While\r
one of those is running, new generations wait for it and the app says so.\r
\r
### When the queue waits for something that is not LDS\r
\r
Ollama shares your graphics card with ComfyUI, and only one of them can have it.\r
So before every generation LDS checks that the local Ollama is not holding a\r
model — and if one is loaded that LDS did not load itself, it waits rather than\r
evict somebody else's work. The dock says exactly what is in the way and, once\r
the wait passes a minute, how long it has been standing there.\r
\r
That wait usually ends on its own: Ollama drops an idle model after a few\r
minutes and the queue resumes with nobody touching anything. When it does not —\r
another app is captioning, a second LDS instance is running a batch, or the\r
runner in the Ollama slot never unloads at all — you have two answers, and\r
neither is "quit and come back":\r
\r
- **Unload it and continue** evicts the other model. Right when you know what it\r
  is and that it is idle; it is never done automatically, because LDS cannot\r
  tell your live work from a leftover.\r
- **Run anyway** shares the card instead: LDS starts generating next to the other\r
  model. Nothing of yours is unloaded. The cost is real — two loaded models on\r
  one card do not crash on Windows, they page, and generation can get much\r
  slower — so it asks once, in those words, and the guard comes back on its own\r
  after fifteen minutes.\r
\r
An Ollama URL the app cannot use at all (a typo, or an address with a path on the\r
end) is not treated as a busy card: captioning will tell you it cannot reach its\r
model, and image generation keeps running.\r
\r
## The Gallery (every image you generated)\r
\r
**🖼 Gallery** in the main menu is one feed of everything the app ever rendered —\r
Test Studio cells, Canvas previews, comparison runs and ✨ Upscale & improve\r
results — across every dataset at once, newest first. The per-checkpoint\r
galleries answer "what did this training produce"; this page answers "what did\r
I make".\r
\r
Narrow it from the row above the grid: one dataset, **Renders** or\r
**✨ Improved** only, or **👍 Liked** — the images you rated up in the Test\r
Studio. The count always names what the grid is actually showing. The feed\r
loads itself as you scroll towards its end; the **Load more** button at the\r
bottom states how many are left and still works as a plain button.\r
\r
Tap any image to open the viewer — the same one the Canvas uses, with\r
everything the picture was made from: seed (copyable), checkpoint, base model,\r
sampler, CFG, the always-on LoRAs it was generated with, and the full prompt.\r
The **‹ ›** buttons (or the ← → keys) walk the feed without closing it; tap\r
the picture to put the details away, double-tap to magnify.\r
\r
From the viewer you can also:\r
\r
- **⬇ Download** — the file lands under a name that still says which dataset,\r
  run, step and seed made it.\r
- **✨ Upscale & improve** — Klein (re-renders detail; sharper, but skin can\r
  shift) or SeedVR2 (upscales and keeps the look). **Klein opens a small\r
  window first**: the exact instruction it is about to send (editable in\r
  place, or switched off), the Klein model, a **LoRA preset** to chain and\r
  the **output size (MP)** — all app-wide, the same values Settings shows —\r
  then **✨ Generate** starts the pass and the finished picture appears right\r
  in that window. Close it early and nothing is lost: the result arrives at\r
  the top of this gallery as its own ✨ image. SeedVR2 has no dials, so it\r
  runs straight away. Either way the original is untouched.\r
- **↩ Use these improve settings** — on a ✨ result you like: the\r
  instruction, LoRA preset, strength, steps, output size and model that made\r
  THIS image become the app-wide improve settings again, so the next\r
  improves run the same way. Every new improvement records what it ran\r
  with; older images restore what they carry, and the toast names exactly\r
  which parts were applied.\r
\r
**Select** at the bottom turns on selection mode: tap the misses, then\r
**🗑 Delete** (files go to the recycle bin or the app Trash — and the rows\r
leave the Test Studio too, which the confirmation says before anything is\r
armed), or **⬇ ZIP** to download the picked images as one archive under their\r
lineage names.\r
\r
## Recover a paused Test Studio batch\r
\r
If ComfyUI drops while Test Studio is processing a batch, the affected tile says\r
**paused** and shows its paste-safe reason. The queue deliberately stops there:\r
it does **not** submit or start a later job, so nothing else runs against a\r
recovered or different ComfyUI state.\r
\r
First recover or restart ComfyUI. For a valid local portable install,\r
**Setup → ComfyUI → ▶ Start ComfyUI** uses the app's fixed local-safe profile.\r
It does not read, change or execute any \`.bat\` file; your existing launcher and\r
its settings stay untouched. Once ComfyUI is responding, **Cancel** the paused\r
batch and resume it from Studio. That makes the next prompt an explicit choice,\r
never an automatic continuation.\r
\r
## Generate and edit with Ideogram 4.6\r
\r
In the LDS Studio, choose the **Ideogram 4.6** model family. It runs Ideogram's open 4.6 Dev weights locally\r
in ComfyUI. It is built for type-heavy images whose words must be spelled\r
correctly, and for edits that change one thing in a picture and leave the rest.\r
\r
The **Image workspace** offers **Text to image** and **Edit image**. For text,\r
put the words to print in quotes, say where they sit, and give hex codes\r
instead of color names; two to four large words over a short line work best.\r
Text to image can also draw from reference images, and Edit image changes,\r
extends, reframes or remixes its picture (see the sections below).\r
\r
**Magic prompt** is on by default, as in ComfyUI's official templates: the\r
Qwen3-VL 8B text encoder, with Ideogram's magic prompt adapter, rewrites your\r
prompt into the JSON caption Ideogram 4.6 was trained on. **As typed** samples\r
your text exactly, for a literal copy, hex codes or a JSON caption you wrote.\r
Each result shows the caption it was sampled from under **Caption used**, with\r
**Copy caption**: paste it with As typed to sample the same caption again. The\r
rewriter samples too, so the same seed alone does not bring back the same\r
picture. **Magic prompt settings** sets its seed (empty follows the image's\r
seed), temperature (0 is greedy), top K, top P and maximum length.\r
\r
**Sampling** starts on the official 4.6 profile: 12 steps, euler, mu 1.25,\r
std 2.25 and alpha 0.25, with no CFG and no negative prompt. The seed and the\r
number of images come from the launch controls. **Format** sets the Text to\r
image size: 1, 2, 3 or 4 MP on a 32-pixel grid. 2 MP is the official size;\r
4 MP still keeps type crisp and takes longer.\r
\r
**Base model** chooses the build: **INT8** fits a 24 GB card, **BF16** suits an\r
80 GB card. Only installed builds are listed. The BF16 build is an optional\r
download of two files from the workspace's **Model build** section; its\r
diffusion model and text encoder always switch together.\r
\r
The first time, **Prepare Ideogram 4.6 for generation** downloads the missing\r
files. The diffusion model and the magic prompt adapter come from Ideogram's\r
gated Hugging Face repository: open it once, accept the terms, and set your\r
\`HF_TOKEN\` in Settings → API keys. The Qwen3-VL 8B text encoder of Qwen-Image\r
2.1 and the FLUX.2 VAE of MOSS-Image are reused when they are already\r
installed. Ideogram 4.6 needs ComfyUI 0.48.0 or newer: the panel names a\r
missing node, or the scheduler's missing \`alpha\` input, until ComfyUI is\r
updated. The weights are released under the\r
[Ideogram 4.6 non-commercial license](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/blob/main/model_licenses/LICENSE-IDEOGRAM-4-6-NON-COMMERCIAL).\r
\r
## Edit with Ideogram 4.6: references, snapback and mask\r
\r
In **Edit image**, import the picture to edit, drop it on the workspace, or\r
pick it **From Gallery**. Add reference images after it and reorder them with\r
the arrows; the first image is always the one being edited. The magic prompt\r
reads every image, and the model uses them all as references in that order.\r
Describe the change, not the whole picture, and say what must not move. One\r
change per run works better than three.\r
\r
**Reference size** keeps each image's size, the official choice, or resizes\r
every image to the megapixels you set, keeping its proportions. Images go on\r
the 32-pixel grid the model needs. The result follows the image being edited:\r
its own size with Keep size, the size you set with Resize. Format does not\r
apply to edits, except Reframe.\r
\r
**Snapback** compares the edit with the original and restores every pixel\r
that did not really change, so skin, hair and background stay as they were.\r
A pixel counts as changed when its blurred mean color moves by at least the\r
**change threshold** (15 of 255); **blur** smooths that comparison, **feather**\r
blends the changed areas into the original over that many pixels, and\r
**shade match** adjusts the edit's colors to the original around the change.\r
Switch Snapback off to keep the whole new render. To change one area only,\r
paint a mask: see [Inpaint with Ideogram 4.6](#inpaint-with-ideogram-4-6).\r
\r
## Inpaint with Ideogram 4.6\r
\r
In **Edit image**, **Paint mask** opens the repair brush on the image to edit.\r
Paint the area to change and describe what goes there. **Inpaint** is on as\r
soon as a mask is painted: only the painted area is regenerated, and every\r
pixel outside it comes back exactly as it was in the image you imported. The\r
model still sees the whole picture, so the new area matches its light,\r
perspective and colors, and a short fade inside the mask hides the seam.\r
\r
**Force** starts at 1: the area is drawn anew from its surroundings, which is\r
what adding a new object needs. Lower it to keep the area closer to what it\r
was: its layout and colors stay and only details move, and at mid values a\r
plain area such as a sky can come back almost unchanged. Snapback is not\r
needed while Inpaint is on, since nothing outside the mask moves.\r
\r
Choose **Snapback mask** instead to edit the whole picture as before, with\r
the painted areas always keeping the edit. **Clear** removes the mask.\r
\r
## Extend and reframe with Ideogram 4.6\r
\r
In **Edit image**, choose **Extend** to grow the frame of the image to edit.\r
**Margins** adds the pixels you set on the top, bottom, left and right; it\r
starts as a zoom out, with a quarter of the picture added on every side.\r
**To format** grows the picture to a shape in one direction only, and the\r
anchor grid says where the picture sits. Describe what fills the new space.\r
The model draws it with the picture as its reference, and every pixel of the\r
picture comes back exactly as it was, except a thin strip along each new side\r
where the new space blends in. The result has the new size, up to 8192 pixels\r
a side.\r
\r
Choose **Reframe** to recompose the picture to another shape: pick the shape\r
and its size in **Format**, as for Text to image; with a format axis, each\r
format gets its own reframe. The whole picture is kept: a shape narrower than\r
the picture shrinks it to fit, then the rest of the frame is drawn, and the\r
anchor grid says where the picture sits. Nothing is cropped; crop the result\r
afterwards for a tighter frame.\r
\r
## Remix with Ideogram 4.6\r
\r
In **Edit image**, choose **Remix** to draw variants of the whole image.\r
Describe the picture you want, often the prompt of the image itself, with any\r
change. **Strength** sets how far each variant moves: lower keeps the layout,\r
colors and shapes and changes the details, 0.6 (the default) keeps the\r
composition and redraws the rest, and near 1 the image is only a loose\r
starting point. The image starts the sampling without being a reference, so\r
the variants really differ; each seed gives another one. The result keeps the\r
size of the image, and only the first image is used.\r
\r
## Reference images in Ideogram 4.6 text to image\r
\r
In **Text to image**, **Reference images** takes up to 50 pictures of a\r
character, objects or a style. Import them, drop them on the workspace or pick\r
them **From Gallery**, and name them in the prompt ("the woman in image 1\r
reading on a train", "in the style of image 2"). The magic prompt reads them,\r
the model reads them as references, and the new picture is drawn on the canvas\r
set in Format. Images dropped on Text to image become references; to edit a\r
picture, switch to **Edit image** first.\r
\r
## Use LoRAs with Ideogram 4.6\r
\r
Ideogram 4.6 loads LoRAs made for Ideogram 4 (Civitai lists them under the\r
**Ideogram 4.0** base model; Ideogram 4.6 keeps its layer names). Put them in\r
ComfyUI's \`models/loras/ideogram46\` folder: the **LoRAs** section under the\r
Ideogram workspace lists them, in Text to image and Edit image alike. Tick a\r
LoRA to apply it to every image at its strength, or tick ⚖ to render each\r
image with and without it.\r
\r
A LoRA you test as a checkpoint works as in the other families: several\r
checkpoints, strength ladders and blends. Its trigger words go in front of\r
your prompt, and when the magic prompt rewrites the prompt, LDS puts back in\r
the caption every trigger the rewrite dropped, so the LoRA still reads its\r
words. A file that reads as another family is labeled, never refused:\r
ComfyUI decides what loads. The magic prompt adapter itself stays on the text\r
encoder and is never stacked with your LoRAs.\r
\r
## Concept datasets (an object or action, not a person)\r
\r
Pick **Concept** at creation and describe the concept in the required field —\r
the captioner needs to know exactly *what to omit*. What changes vs character:\r
\r
- **No reference photo.** Images come from **import** or the built-in\r
  **scraper** (paste a gallery URL or run a Reddit keyword search, tick the\r
  frames you want, they land straight in the dataset — deduplicated and\r
  quality-filtered). Already have a kohya-style dataset on disk (images +\r
  same-name \`.txt\` captions)? **⋯ More → 📂 Import from folder…** merges it in\r
  from a pasted folder path — captions attach, duplicates are skipped (a ZIP\r
  works too, via **📦 Import dataset**). On gallery sites (PornPics), a category/tag/search scan\r
  shows **the same previews the listing page does** — one per gallery, the shot\r
  that actually matches your keyword. Tick **Scan full albums** to pull every\r
  photo of each matched gallery instead, or paste a single \`/galleries/…\` URL\r
  to get that whole album. Sex.com works the same way for keyword searches\r
  (\`sex.com/en/pics?search=…\`) — every pin **is** a single matching image, so\r
  there is no album option to worry about. Civitai searches return **SFW\r
  results only** unless you add a Civitai API key in **Settings → Scraping &\r
  sources**.\r
\r
  > **Reddit says "wait N seconds" (429)?** By default Reddit scans share a\r
  > public client id (and its ~1000 requests / 10 min quota) with many other\r
  > people, so it can be exhausted before your first scan. Add your own free\r
  > client ID in **Settings → Scraping & sources** — a one-minute, step-by-step\r
  > guide is built into that page.\r
- **Captions invert**: they describe everything *except* the concept, so the\r
  concept is what binds to the trigger. The leak check watches for stray\r
  descriptions of it.\r
- **Person masking is off** (a person mask would erase the very thing you're\r
  teaching), and imports keep the full frame instead of head-cropping.\r
- **You can mask the faces instead** — the opposite polarity. *Advanced training\r
  options ▸ Mask faces* weighs the detected faces down in the loss so the concept\r
  learns the act, not the people demonstrating it, and you can preview exactly what\r
  it would cover before training. Off by default. See the dataset guide, §8.\r
\r
## Style datasets (a global aesthetic)\r
\r
Pick **Style** at creation. What changes:\r
\r
- **No trigger word** — the style tints every image once the LoRA is loaded.\r
- **Captions describe content only** (never the rendering), and they're\r
  optional; caption dropout rises so the style generalizes.\r
- **Step count switches to 50 per kept image**, rounded up to the hundred and\r
  clamped by family: 1,200 to 3,000 on FLUX.2 Klein, 2,000 to 3,000 on Krea 2\r
  Raw, 1,000 to 2,000 on Krea 2 Turbo and Z-Image Turbo, 1,500 to 3,000 otherwise.\r
\r
## Caption your images in another tool\r
\r
You are not locked into the captioners shipped here. The round trip is:\r
\r
1. **⬇ Export ZIP** from *Import & export*. The archive is a plain kohya layout —\r
   one folder of \`image.png\` + same-name \`image.txt\` pairs. If some kept images\r
   have no caption yet, the app asks before exporting instead of refusing:\r
   confirm and their \`.txt\` files come out empty, ready to be filled.\r
2. **Caption them wherever you like.** Any tool that writes a \`<image>.txt\`\r
   sidecar next to each image works — that is the convention this app reads,\r
   whatever the file names are and whatever folder depth you use.\r
3. **📦 Import dataset (ZIP)** (or **📂 Import from folder…**) with the same\r
   images and their new \`.txt\` files. Images already in the dataset are **not\r
   duplicated**: their caption lands on the row that already holds them, and the\r
   toast says how many were applied.\r
\r
Two things worth knowing before you start:\r
\r
- **A caption you already wrote here is never overwritten.** Re-importing only\r
  fills the empty ones; the toast reports the rest as *"kept the caption written\r
  here"*. Clear a caption in the app first if you want the external one to win.\r
- **Only the caption travels back.** Statuses, scores and framing stay as they\r
  are here — the returning archive is read as captions for images you already\r
  have, not as a replacement dataset.\r
\r
**A Style dataset asks louder, on purpose.** A Style LoRA learns everything its\r
captions do *not* name, so an empty \`.txt\` teaches it nothing; the export\r
confirmation says so before letting you through. Cancelling takes you straight\r
to the captions instead.\r
\r
*Requested by Qeeyana (Reddit).*\r
\r
## Krea and the shape of your reference photo\r
\r
**Krea 2 Edit now follows the framing of the selected shot card** during dataset\r
generation. The reference photo still anchors identity, but Krea's v1.2 Fit path\r
adapts it to the requested output: **1:1** for face cards and **3:4** for bust,\r
body and back cards. A square reference therefore no longer forces a full-body or\r
sitting card into a tight bust crop.\r
\r
This is deliberately limited to Krea dataset variations. The separate **Edit\r
reference** action keeps the source layout for a free-form edit, while Klein and\r
the API engines keep their existing, separate generation paths.\r
\r
You can still crop a reference when you want a different identity anchor or\r
composition, but you no longer need to crop it merely to give a selected body\r
card enough vertical room. Reference quality still matters for likeness; the\r
selected card now owns the output frame.\r
\r
## Your own shot catalog (JSON import)\r
\r
The workspace ships a built-in shot catalog per subject type (53 shots for a\r
human, ~59 for an animal, 55 for an anime character, and so on). If you want shots nobody wrote for you —\r
40 breed-specific poses for a dog, a product line's signature angles — you don't\r
have to type them one at a time. Open **📥 Shot catalog (JSON)** under the shot\r
grid.\r
\r
**Export first.** The exported file is the format, and the example an LLM needs:\r
\r
\`\`\`json\r
{\r
  "format": "lds-shots/1",\r
  "subject_type": "animal",\r
  "shots": [\r
    {\r
      "label": "Dog, zoomies on the lawn",\r
      "framing": "body",\r
      "prompt": "full body photo of the animal running fast across a lawn, side view, sunny day"\r
    }\r
  ],\r
  "examples": []\r
}\r
\`\`\`\r
\r
Then ask a chat assistant for more shots *in that exact shape*, and import the\r
file it gives you.\r
\r
Each shot needs three things:\r
\r
- **\`label\`** — a short name, max 80 characters, shown on the card. It must be\r
  unique: not a built-in label (of *any* subject type), and not one of your\r
  existing shots. The app refuses a collision and tells you which label is at\r
  fault — two shots sharing a label would make it resolve the wrong prompt the\r
  day you regenerate one.\r
- **\`framing\`** — exactly one of \`face\`, \`bust\`, \`body\`, \`back\`. Anything else is\r
  refused; it is never quietly remapped.\r
- **\`prompt\`** — the text sent to the image engine, max 500 characters.\r
\r
\`nsfw: true\` is optional and only has an effect when Klein is the only engine\r
checked. Everything under **\`examples\`** is ignored on import — that's how the\r
export can show you samples without them coming back as duplicates. Any other\r
field (including \`aspect\`) is ignored too, and the import summary says so: an\r
imported shot uses its framing's default aspect ratio.\r
\r
**Nothing is written until you confirm.** The app reads the file, lists what\r
would land and what it refuses (naming the entry and the reason), and waits. A\r
40-shot file whose 37th entry is broken never leaves 36 shots half-imported.\r
\r
Imported shots appear in their own **📥 Imported** group after the built-ins, one\r
set per subject type. They never replace a built-in, you can delete them one by\r
one or all at once, and they're stored with the app — not in the browser — so\r
they survive a cache wipe, show up on your phone and ride along in the backup.\r
\r
### Keeping a shot you wrote by hand\r
\r
The **✨ Custom shot** box below the grid is the quick way to add one shot: type a\r
prompt, pick a framing, Add. Those cards are stored **in your browser**, so\r
clearing its data takes them with it.\r
\r
Any card you want to keep, press **Keep** on it. It moves into the 📥 Imported\r
group and is saved with the app, exactly like an imported shot — surviving a\r
cache wipe, following you to another device, included in the backup. The card\r
keeps its identity, so a shot preset that had it selected still works. If its\r
label happens to clash with a built-in shot or with one you already imported, the\r
app says which label and refuses rather than creating a duplicate; rename the\r
card (remove it and add it again) and press **Keep** once more.\r
\r
*Feature requested by ashish.sinha (Discord).*\r
\r
## Back up everything\r
\r
The **💾 Back up everything** button on the Datasets library packs your whole\r
setup into a single file so you can move to a new machine — or recover from one\r
— without losing anything.\r
\r
- **What's inside**: every dataset (all images, captions, statuses, face and\r
  watermark states, references), its **training history** (which runs produced\r
  which version, the settings each used), plus your **settings** — engine\r
  choices, training defaults, cloud tuning, watermark preferences. It's a\r
  *logical* backup, one entry per dataset, not a raw disk dump.\r
- **Include trained LoRAs** (checkbox next to the button): also bundle the\r
  trained \`.safetensors\` files themselves. These are large — hundreds of MB per\r
  checkpoint — so it's **off by default**; the light training history above is\r
  always included, so a dataset comes back under **Trained** either way. Tick it\r
  when you want the finished LoRAs to travel too.\r
- **What's never inside**: your **API keys, Hugging Face token and scraping\r
  credentials**. They are deliberately left out so the file is safe to copy\r
  around; re-enter them once on the new install.\r
- **How it runs**: in the background. A library can be gigabytes, so you get a\r
  live "X / N datasets" progress bar and can keep working. When it's done, use\r
  **⬇ Download** to save the archive, or **📂 Open folder** to find it on disk.\r
- **Restoring**: hand the master archive to the same **📦 Import backup** button.\r
  It restores your settings (without overwriting keys you've already entered),\r
  rebuilds each dataset **and its training history** — so it lands back under\r
  **Trained** instead of "Not trained yet", with its runs in the Runs hub.\r
  Bundled LoRA files are re-deployed to ComfyUI when it's configured on the new\r
  machine; if it isn't, they're reported as skipped and the **Trained** status\r
  still stands (the run is what marks it trained, not the file on disk). Nothing\r
  is ever overwritten — a dataset whose name already exists comes back with a\r
  \`(restored)\` suffix — and you get an honest final report of what was restored,\r
  renamed or skipped. There is no size limit: LDS only checks that the drives\r
  receiving the backup have room for it, and tells you how much space is missing\r
  when they don't.\r
\r
## The image bank (triage a big folder)\r
\r
You exported 9 000 unsorted images from Telegram (or a scraper dumped a\r
mountain of files) and a dataset only needs the best 30–150 of them. The\r
**🗃️ Bank** tab is the triage funnel that gets you there — without ever\r
touching the folder itself.\r
\r
**Where things are on that screen.** A bank you open is laid out in three\r
parts, and knowing which is which saves reading the rest of this section twice:\r
\r
- a **top bar** with the bank's name, its counters, and the four actions that\r
  change what leaves the bank — **⚙ Passes**, **🚀 Launch all…**, **⬆ Promote…**\r
  and **🗑 Delete rejected from disk**;\r
- a **filter rail** down the left: the search, the exclude box, the subfolder\r
  picker, the person and style strips, and the chips. The six measured axes\r
  (Score, Framing, Medium, Angle, Resolution, Origin) sit behind **🎛 More\r
  filters** so the everyday ones stay on one screen. On a narrow window the rail\r
  becomes a drawer you open with **☰ Filters**, and it remembers whether you\r
  keep it open. On a wide window the rail stays put as you scroll the grid, so\r
  the chips are still there ten thousand images down;\r
- the **grid** filling the rest, with the selection actions directly above it.\r
\r
The analysis passes live **inside ⚙ Passes** rather than across the top of the\r
page: they are the step you run once per bank and then leave alone for days, and\r
they were taking up the third of the screen the images now use. All eight are\r
still there, and each still opens its own window with its own scope and counts —\r
only the door changed. On a bank with nothing scanned yet the panel opens by\r
itself, because there is nothing else to do first.\r
\r
The funnel itself:\r
\r
1. **Create a bank** — give it a name and paste the folder path. The app\r
   inventories every image in place (subfolders included). Nothing is copied,\r
   nothing is modified; rejecting an image is a reversible status, never a file\r
   deletion. HEIC/HEIF photos and AVIF images are inventoried too: the browser and\r
   the analysis passes cannot read them, so the app keeps a lossless PNG copy of\r
   each in its own data folder (never in yours), made the first time it is shown or\r
   analysed and replaced when the file changes. The folder stays LIVE: keep\r
   dropping images into it and they are\r
   picked up automatically the next time you OPEN the bank ("42 new image(s)\r
   found in the folder"), as undecided images ready for the next scan — your\r
   existing keep/reject decisions, scores and captions are never touched. The\r
   bank LIST does not re-check the folders by itself: on a big library that was\r
   a full inventory of every image on disk each time you walked past the page.\r
   It tells you how fresh its counts are, and **🔄 Rescan folders** checks them\r
   all on demand. A folder that went missing (unplugged drive, renamed folder)\r
   is still flagged from the list without any rescan. Files you removed from the folder are reported at the top\r
   of the bank, never deleted from it, so an unplugged drive can't wipe your\r
   triage. One bank holds up to **200,000 images**; past that the refresh adds\r
   as many as fit and tells you how many it left out, so nothing you already\r
   triaged stops working. That ceiling counts what is in the folder now — files\r
   you deleted from it don't count against it.\r
1bis. **🕸 Scrape the web into a bank** — you don't need a folder you prepared\r
   by hand. Unfold **🕸 Scrape the web into a bank** on the bank list, choose a\r
   destination (a **new bank**, or **add to an existing one**), then scan a\r
   gallery URL and pick images exactly as you would for a dataset. They are\r
   downloaded into that bank's own folder and inventoried on the spot.\r
\r
   Two things are worth knowing, because they are the whole point:\r
\r
   - **Nothing is filtered on the way in.** Scraping straight into a *dataset*\r
     applies training-grade gates (short side ≥ 768 px, ratio ≤ 3:1, perceptual\r
     de-duplication) *before* anything is stored. A bank is the step **before**\r
     that judgement: "too small", "near-duplicate" and "wrong framing" are\r
     verdicts its own passes produce, with thresholds you move. So the bank\r
     stores what it downloaded and lets you decide. If you already know what you\r
     are collecting, scraping straight into a dataset is still the shorter road.\r
   - **A second scrape resumes the same bank.** Pick *Add to an existing bank*\r
     and the new images join the pile — nothing is replaced, and no triage\r
     decision you already made is reset. Re-downloading the exact same file\r
     lands on the same name instead of piling up copies; that is file identity,\r
     not a duplicate verdict (the bank's own passes own that word).\r
\r
   The rest of the funnel is unchanged: scan, cull, promote into a dataset.\r
2. **🔎 Scan quality** — a background pass (CPU only, a few minutes even on\r
   thousands of images) scores every file: sharpness, noise, flat/empty\r
   frames, resolution — and groups **near-duplicates**. The flags follow the\r
   thresholds in *Settings → Captioning & quality*; because the raw scores are\r
   stored, tuning a threshold re-sorts the bank instantly, no rescan. The same\r
   pass also answers two questions the file itself lies about — see\r
   *Is this image really what it says it is?* below.\r
3. **Cull** — use the filter chips (🌫 Blurry, 📺 Noisy, ⬜ Flat, 📐 Small,\r
   🧇 Soft detail, 🎞 Black bars, ≈ Duplicates) to review the worst\r
   offenders first. **🧹 Auto-reject\r
   flagged…** clears whole categories in one click (your manual ✓/✕ are never\r
   flipped). The number beside each checkbox is what *that click* would reject —\r
   still-undecided images only, which is why it is usually smaller than the\r
   count on the matching filter chip: the chip shows every image carrying the\r
   flag, including the ones a previous auto-reject already threw away — and it\r
   counts them **inside whatever else you have filtered**, so it always states\r
   the size of the page it opens. (Each chip is measured with your other filters\r
   applied and its own value lifted, so picking one never blanks its\r
   neighbours, and a chip stays on offer even when it holds nothing under the\r
   current filter. The auto-reject number stays whole-bank on purpose: that pass\r
   runs over the bank, not over the view.) Run it\r
   twice and the second run legitimately says **0 to reject**: there is nothing\r
   left it is allowed to touch. A flag also warns when its pass never ran, and\r
   the panel says how many images have **never been scanned** — those are\r
   invisible to every quality flag until 🔎 Scan measures them, which is not the\r
   same thing as being clean. In the Duplicates view, resolve every group at\r
   once with **keep best** (highest resolution, then sharpest) or **keep\r
   first**, or pick the keeper by eye.\r
4. **👥 Group by person** — the face pass (needs the Quality tools from Setup)\r
   detects the dominant face of every remaining image and clusters the bank by\r
   person, *no reference photo needed*. Click a person card to see only them,\r
   select all, keep or reject. Embeddings are cached, so re-running after a\r
   cull is much faster.\r
5. **🏷️ Caption & 🔍 search** — caption the bank with the same engines your\r
   datasets use (JoyCaption / Ollama vision, your *Settings*). Hit **🏷️ Caption\r
   all** to describe every not-yet-captioned image, or select some first to\r
   caption just those. It runs in the background, frees the GPU like the other\r
   passes, and is Stop-able mid-run. The captions are plain descriptions (no\r
   trigger word, nothing omitted) whose real job is **search**: type into the\r
   🔍 box — \`red dress\`, \`sunset\`, a file name — and the grid filters to\r
   matching images, combinable with every other filter. It's the fast way to\r
   find shots in a 9 000-image dump.\r
   → **🧪 Caption Lab**, in the same 🏷️ Caption window, benches up to four\r
   configurations — engine, vision model, vocabulary register and length — on ONE\r
   image you pick, side by side, before you spend a pass on thousands. Nothing is\r
   written until you keep a result; **⚙️ Use for the next run** loads the winning\r
   configuration into the dials above (a bank picks its caption method per run rather\r
   than storing one, which is what that button means here). A bank caption can also be\r
   edited by hand from that window — what you write is stamped as yours, so a forced\r
   🔄 Re-caption spares it unless you tick the opt-out.\r
6. **⬆ Promote** — the kept images are **copied** into the dataset you choose\r
   through the normal import path: normalized to webp, near-duplicates already\r
   in the dataset skipped. Any bank caption **rides along**, so a captioned\r
   selection starts already captioned in the dataset. From there they get\r
   everything datasets have — captions, watermark cleaning, face scoring against\r
   a reference, training.\r
\r
Work the funnel in that order: quality first (cheap, catches the trash), then\r
subject, then selection. A promoted image keeps its ⬆ badge in the bank so you\r
always know what's been used where.\r
\r
**🎨 Curate down to the right subset.** Culling removes the bad shots; curation\r
picks the *good* subset — and it's most of what makes a LoRA good. Once **✨\r
Score** has run (the default CLIP semantic index), or the Bank's optional\r
**SigLIP 2 semantic index** is ready, the **Curate** row under the selection bar\r
offers two selectors that cost no extra inference:\r
\r
- **🎨 Pick diverse** — enter a number and it selects the images that best\r
  *cover the variety* of what you're looking at (varied angles, outfits, scenes),\r
  instead of that many near-identical frames. It's the antidote to a dump of\r
  4 000 shots of the same pose: ask for 60 and you get 60 that actually differ.\r
  **Skip the odd ones out** (the slider under the number) is why they are the\r
  *right* 60. "Most varied" is computed as "farthest from everything already\r
  picked", and the image that is farthest from everything in a collected bank is\r
  usually not a nice unusual shot of your subject — it's the meme, the screenshot,\r
  the botched frame, the one photo of somebody else. The slider discounts an image\r
  for being *alone in the bank*: at the default **50%** an image that resembles\r
  nothing else has to be far more interesting than a normal one to earn a slot,\r
  and at **100%** it is all but excluded. It never works the other way round —\r
  anything as typical as the median of the bank is left completely alone, so this\r
  cannot turn your 60 into 60 look-alikes. Set it to **0** for the pure-coverage\r
  behaviour the button had before this setting existed. On a very large bank the\r
  first click takes a few seconds (it reads every image's neighbourhood once);\r
  the button says *Sampling…* while it does.\r
- **⚖️ Balanced pick** — see [Pick a balanced set](#pick-a-balanced-set) below: the\r
  same sampling, but spread evenly over your **framings** instead of taken off\r
  the top of one ranking.\r
- **🎯 Similar to selected** — select **one** image as a reference, and it ranks\r
  everything by how much it looks like that image and selects the closest N — the\r
  fast way to pull one person or one look out of a mixed export.\r
\r
Both honour whatever filter and 🔍 search are active ("the 60 most diverse of\r
*this* subfolder"), and both just **select** — the images light up and you review\r
them with the same ✓ Keep / ✕ Reject / ⬆ Promote bar. Nothing is auto-kept or\r
deleted, so a selection you don't like costs one click to clear.\r
\r
**📐 Classify framing** tags every non-rejected image by *shot type* — face\r
close-up, bust, full body or back view — using the same detector the datasets\r
use. The result becomes a row of **📐 Framing** filter chips (compose with every\r
other filter and search), so balancing a character set's angles is a couple of\r
clicks. It's a GPU vision pass; add it to **🚀 Launch all** to have it run\r
overnight with the rest.\r
\r
**📊 Coverage advice** (idea by [@antonp](https://github.com/perfectgf/lora-dataset-studio))\r
is a read-only panel next to the Curate row. From what you've **kept** (or every\r
non-rejected image before you've kept anything), it says in plain sentences what\r
leans and what's thin for a good LoRA — *"70% face shots, add body/back"*,\r
*"person #1 is 60% of the set — one subject or a mix?"*, *"only 8 kept, most\r
families want 20+"*. It's **advice only** — nothing is kept or rejected — and\r
pure maths on data the passes already computed, so it costs no GPU. The\r
framing-balance line needs the 📐 Framing pass to have run; without it the panel\r
still covers person mix, style spread and resolution and hints to run framing.\r
\r
Those are all **labels**, and labels have a blind spot: they cannot tell two\r
hundred near-identical shots from two hundred different ones, and they say\r
nothing about outfits, lighting or camera angle. Two things you may already have\r
on disk can, so the panel also reads them when they exist:\r
\r
- **Visual spread**, from the Bank's selected semantic index. It reports\r
  the average similarity across the pool — *"91% average similarity — a set this\r
  repetitive teaches one look"*. The bands were calibrated by measuring real\r
  banks: an ordinary one sits near 65%, an image plus its nearest neighbours\r
  lands around 79-90% with CLIP. SigLIP 2 has its own score distribution, so LDS\r
  shows its measured similarity but deliberately gives it no *varied/alike* band\r
  until that engine has been calibrated on real Banks. Without the selected index\r
  it says **Not measured** — never "varied", because nothing looked.\r
- **Caption variety**, from the captions the 🏷️ pass wrote, read by the same\r
  lexicon the dataset Coverage panel uses. It reports which camera views,\r
  lightings, settings, outfits and expressions your captions mention and which\r
  they never do.\r
\r
Both limits are on the panel, not just here. The caption read looks at **words,\r
not pixels**: a profile shot the captioner never called a profile is invisible,\r
and *"not smiling"* still counts as a smile. A bank has no character/concept/style\r
kind the way a dataset does, so it is judged as a **character source** — the same\r
assumption the framing target and the person-mix advice already make.\r
\r
The advice becomes a gesture with **⚖️ Pick a balanced set…** at the bottom of\r
the panel — see [Pick a balanced set](#pick-a-balanced-set).\r
\r
**🗑 Delete rejected from disk** (next to Promote) is the one exception to the\r
"your source folder is never modified" rule, and it's opt-in. Once you're happy\r
with your triage, it removes every image you marked ✕ rejected from its source\r
folder — the actual files, not just the status. It asks you to type **DELETE**\r
first, and tells you where the files will go before you confirm: your OS trash\r
when [\`send2trash\`](https://pypi.org/project/Send2Trash/) is installed, the\r
app's own Trash otherwise (recoverable until you empty it from Settings), and a\r
permanent delete only when neither can take the file. Kept and undecided images\r
are never touched, and a file it can't remove (locked, read-only) is reported\r
and left alone rather than aborting the batch.\r
\r
It runs as a normal bank pass: the confirmation closes straight away and the\r
progress bar at the top of the bank counts the files as they go, with a **Stop**\r
that takes effect between files. Stopping is safe — whatever already left the\r
disk has left the bank too, and the rest are still marked ✕ for a second run.\r
\r
⚠️ A bank doesn't own its folder, so two banks can point at nested folders and\r
list the **same files**. That's harmless while you triage — decisions live on\r
the bank — but deleting from disk in one bank removes those files from the other\r
too, along with every decision you made on them there. The app says so when you\r
create such a bank, and the confirmation names the other bank and how many of\r
its files are about to disappear.\r
\r
**🚀 Launch all** does the whole funnel for you in one go. Tick which passes\r
run and how auto-reject behaves, hit Go, and walk away — it chains *scan →\r
auto-reject → score → find watermarks → group by person → classify framing →\r
(optional) caption* in that exact order. Two things make it safe to run overnight: a pass whose\r
tool isn't installed, or a moment when the GPU is busy with a training run, is\r
**skipped with a reason** instead of failing the whole run; and because\r
auto-reject runs *before* the heavy passes, scoring/watermarks/person only ever\r
process the survivors, never the images you just rejected. Captioning is the one\r
pass left **off by default** (it's the slowest GPU pass and a clean-up run\r
rarely needs a description on every shot). Stop it any time — and when you come\r
back, a saved report at the top of the bank tells you exactly what ran, what was\r
skipped and why, with the headline counts.\r
\r
## Read-only bank sources\r
\r
Enable **Read-only source** when creating an Image bank, or use the same\r
checkbox beside an existing bank's name. This is useful for a NAS or a folder\r
of original photos: **Delete rejected from disk** and web imports into the\r
source folder are refused by the server, even from an old browser tab.\r
Banks whose source folders overlap a protected bank are also blocked from\r
deleting or adding source files.\r
\r
You can still browse, scan, keep/reject, caption, crop or improve working copies,\r
and **Promote** images into datasets or new banks. These operations leave the\r
source files untouched. Removing a protected bank removes its LDS record and\r
working data; its source folder is preserved, including an imported bank's copy.\r
The protection setting belongs to that bank and is removed with its record.\r
\r
Existing banks keep their current behavior until you enable protection.\r
Turning it off requires confirmation. Wait for any running bank operation to\r
finish before changing protection; the app refuses a change while an overlapping\r
bank is busy too. This setting controls LDS bank operations; it does not change\r
filesystem permissions or prevent other programs from modifying the folder.\r
\r
## Choosing where a bank pass runs\r
\r
Every pass button in the bank ends in \`…\` and opens a **launch window** before\r
anything runs. The window is not a settings panel — it says three separate\r
things, and keeping them apart is the point.\r
\r
**This run — where it applies, and how big that is.** Five lines, and each one\r
quotes the number of images *that pass* would actually walk:\r
\r
| Line | What it means |\r
|---|---|\r
| Kept + undecided | What every pass has always run on. The default; picking it sends exactly the request the app sent before this window existed. |\r
| ✓ Kept only | The images you already decided to keep. |\r
| Undecided only | The ones you have not ruled on. |\r
| ✕ Unkept only (the bin) | Images you rejected. Nothing is deleted or un-rejected — but the run spends its time on shots you set aside, and the window says what that costs for this particular pass. |\r
| All three, the bin included | Everything. |\r
\r
If you have images **selected**, that becomes the first line and wins by\r
default — the pass runs on your selection, narrowed by what it still has to do.\r
It says *"up to N"*, never a bare N, because the server intersects your selection\r
with the pass's own pool and the run can only ever be shorter.\r
\r
Under those lines sits the **"do it again"** tick: *also re-measure images that\r
were already scanned*, *throw the cached embeddings away*, and so on. This is\r
where the old **Rescan all** and **Rescore all** buttons went. They were never\r
separate passes — they were this scope, wearing a button's clothes — so they now\r
sit next to the pool they re-run, unticked, with their price written next to\r
them.\r
\r
**Settings this pass reads.** Only what the *calculation* consumes, with where\r
each value lives. 🔎 Scan quality, for instance, reads exactly one of the twelve\r
🎚 filter thresholds (\`dup_distance\`), and it reads it for the duplicate grouping\r
at the end — not for the measuring.\r
\r
**Not decided here.** The knobs that only change how the grid is **sorted and\r
flagged**. Those re-apply the moment you save them, with no pass at all. The\r
sharpness, noise and aesthetic thresholds live here: nudging one costs you\r
nothing.\r
\r
Three passes **refuse a partial scope**, and the window shows the option greyed\r
out with the reason rather than hiding it: **✨ Score**, **👥 Group by person**\r
and **✂ Find crops & variants** each produce one numbering of the *whole* bank,\r
recomputed from scratch on every run. Handed a slice, they would number that\r
slice from 1 and land those ids on top of unrelated groups already saved.\r
\r
Two things the scope does **not** cover, stated in the windows that need it:\r
🔎 Scan's duplicate grouping always covers the whole bank (it works from stored\r
hashes and renumbers them together), and 🎨 Classify medium also runs chained\r
inside ✨ Score with the default scope.\r
\r
A run with **nothing to do** is refused before it starts, with the reason and a\r
suggestion — not launched and then reported as a success.\r
\r
**The two watermark cleaning levels take the same scope**, and they are the two\r
where it matters most: ✂ **Auto-crop** and 🧽 **Repaint** are the only actions on\r
this page that produce a new image file. Their windows list the same five lines,\r
with one difference — their pool is not a pile but *the flagged images carrying a\r
usable mark*, so a scope narrows that set and can never widen it. The count on\r
each line is the pool the level **walks**; ✂ then crops only the marks that sit\r
in a border band, which is the narrower number written on the button itself.\r
Both windows state what is reversible before you start: your own files are never\r
written to, the cleaned pixels live in the bank's own copy, and ↩ **Undo\r
cleaning** deletes those copies and re-flags the images. Undo is bank-wide rather\r
than per run, and two things are out of its reach — an image you already promoted\r
(that copy was written into the dataset) and an image whose source file changed\r
on disk since the clean.\r
\r
## When a folder is already one person\r
\r
Scraped material usually arrives sorted: one folder per person. **👤 Group by\r
person** does not know that, so it pays one face embedding per image to\r
rediscover what the folder name already said — thousands of inferences for an\r
answer you had before you started.\r
\r
Scope the grid to a folder with the **Subfolder** picker and the panel under it\r
offers **👤 Single person here**. One click groups every image of that folder as\r
one person, instantly, with no pass at all — and the next 👤 Group by person run\r
**skips those images entirely**. That skip is the saving: on a bank of 9 000\r
images where 8 000 sit in asserted folders, the pass embeds 1 000.\r
\r
It is a rule, not a stamp. It survives re-scans, and an image you drop into the\r
folder tomorrow joins the group the moment the bank sees it. It is also\r
reversible at any time — **↩ Not one person after all** dissolves the group and\r
puts the folder back in the way of normal clustering. Nothing is deleted either\r
way.\r
\r
**Check a sample (15 images)** is the honest counterweight. It picks about\r
fifteen images spread across the whole folder (not the first fifteen — those are\r
usually one shoot), embeds *only those*, and compares them at the same\r
similarity threshold the clustering uses. You get either *sample consistent\r
(14/15 same person)* or *2 different faces in the sample — check this folder*.\r
Two limits, stated plainly: fifteen images cannot prove a folder is clean, only\r
that the sample looked one way; and whatever it finds, **your assertion stands**\r
until you revoke it. It informs, it never overrules you.\r
\r
Images in the folder that the face machinery could not read — no face in frame,\r
a face too small or too turned — are listed as *worth a look*. They stay in the\r
group: "I could not see a face here" is not "this is someone else".\r
\r
### The app asks the question for you\r
\r
You should not have to guess which of your forty folders are worth declaring, so\r
the same sampling runs by itself and **suggests**. A folder it sampled and found\r
consistent gets a **👤?** next to its name in the Subfolder picker, and scoping\r
to it says *Looks like one person (15/15 of the 15 sampled) — assert?* next to\r
the button. A folder holding several people says so too, which is just as useful.\r
\r
**It suggests. It never asserts.** Confirming is always the same single click it\r
always was. This is deliberate: a wrong assertion made silently would corrupt\r
your person grouping with something you never said, and you would have no reason\r
to go looking for it.\r
\r
It runs in three places, and the difference is when you are asked:\r
\r
- **as the preflight of 👤 Group by person** — the default path, described in the\r
  next section. You are asked at launch time, before the expensive pass runs.\r
- **automatically at the end of 👤 Group by person** — free. That pass has just\r
  cached an embedding for every image, so sampling every folder adds no\r
  inference at all and no GPU time. The pass's line then ends with *N folder(s)\r
  look like a single person*.\r
- **on demand, with 🔎 Scan folders** — a secondary path now, for asking well\r
  before you launch anything. This one pays about fifteen embeddings per folder,\r
  so it says how many folders it will cover before you click, and covers the\r
  twenty biggest first when there are more. It tells you what it did not reach\r
  rather than leaving you to assume the rest are not one person.\r
\r
A suggestion expires when the folder changes. If images arrive or leave, the\r
verdict no longer describes what is in front of you, so it is dropped and the\r
folder goes back into the queue instead of advising you from stale evidence.\r
\r
## Checking your folders before the person pass\r
\r
Everything above used to be reachable only from the Subfolder panel — and the\r
first thing anyone does with a fresh bank is press **🚀 Launch all**, so they\r
never opened it and paid the full face pass over forty folders that each held\r
one person. A saving the default path walks past is not a saving.\r
\r
So the sampling now runs **as the preamble of the pass itself**. Press **👥 Group\r
by person**, or **🚀 Launch all** with the person pass ticked, and before\r
anything expensive starts the bank samples about fifteen images in each\r
subfolder it has not been told about, then asks you once:\r
\r
> **12 folders look like a single person** — treat each as one person and skip\r
> their full analysis.\r
\r
Those twelve are **already ticked**. One click on **👤 Group 12 folders & analyze\r
the rest** confirms them and starts the pass you asked for; untick any you\r
disagree with; **👥 Analyze everything anyway** is right there and states its own\r
cost. It is still an offer, never a decision — a wrong grouping made silently is\r
one you would have no reason to go looking for.\r
\r
Four things the dialog always tells you:\r
\r
- **what the check costs, against what it saves** — *Checking 12 folders (~15\r
  images each — 180 in all, up to 720 where faces are hard to find), against the\r
  7 316 this pass would embed.*\r
- **what ticking the boxes spares** — *3 412 images are grouped instantly and\r
  skipped by the pass.*\r
- **why a folder is not offered** — *3 different faces in the sample — analyzed\r
  in full*. A doubtful folder is never quietly ticked.\r
- **what it did not reach.** The preflight covers up to 200 folders in one go.\r
  Beyond that it says *N folders were not checked (biggest first) — they get the\r
  full analysis*, because silence there would read as "the rest are not one\r
  person".\r
\r
### When the sampled images have no face in them\r
\r
Scraped folders are full of crops, backs, distant shots and blur. A sample of\r
fifteen can land entirely on those, and until recently that ended the folder's\r
story: *only 0 of 15 sampled images had a usable face — analyzed in full*. On a\r
3 546-image folder that meant fifteen embeddings spent for no answer at all, and\r
then the whole pass anyway — exactly the cost the check exists to avoid.\r
\r
A draw that cannot be read is now **replaced**. The check keeps drawing new\r
images — never one it has already tried, still spread across the whole folder —\r
until it has about fifteen images with a usable face, or until it runs out of\r
**budget**. That budget is the point, because "keep drawing" without one is the\r
full pass by the back door. It is the smaller of two numbers, per folder:\r
\r
- **at most 60 images** — fifteen usable faces at a hit rate of one in four,\r
  which is the worst rate still worth chasing;\r
- **at most a quarter of the folder** — so a small folder is never nearly\r
  analysed in full just to be described. Folders of 60 images or fewer keep the\r
  single draw they have always had.\r
\r
That cap is also why the check can never quietly become expensive: a quarter of\r
a folder is a quarter of what analysing it would cost, and the dialog prints the\r
ceiling next to the typical cost before you start.\r
\r
Three ways it can end, and each says which one it is:\r
\r
- **enough usable faces** — the verdict you already know: *15/15 of 30 sampled\r
  images look like the same person.*\r
- **the budget ran out with a few** — *looks like one person, on thin evidence —\r
  only 6 usable faces in 60 images tried.* It is still offered and still\r
  pre-ticked, because the bar for an offer has always been two agreeing faces and\r
  six is more evidence than two, not less — but the row says what it rests on so\r
  you can weigh it.\r
- **almost nothing readable** — *no readable face in 60 images tried across the\r
  folder — crops, backs or blur.* This is not the check failing; it is what the\r
  folder is. **The full pass will not do better on those images**: the preflight,\r
  the folder check and the pass all drive the same detector at the same\r
  thresholds, and the check writes its answers into the pass's own embedding\r
  cache, so the pass reads them straight back rather than looking again. Grouping\r
  by face simply has little to grip in that folder, and much of it will stay\r
  ungrouped whatever you run.\r
\r
If there is nothing to ask — a bank with no subfolders, or one whose folders you\r
have already declared — no dialog appears at all and the pass starts straight\r
away. And whatever you accept here is an **ordinary assertion**: it survives\r
re-scans, adopts images that land in the folder later, and **↩ Not one person\r
after all** undoes it exactly as if you had clicked it by hand.\r
\r
While the check is running you can stop it with **👥 Analyze everything anyway**;\r
it lets the sampling go and launches the full pass.\r
\r
## Pick a balanced set\r
\r
Advice is only half the gesture, so **📊 Coverage advice** ends with **⚖️ Pick a\r
balanced set…** (the same button sits in the **Curate** row). It answers a\r
question no per-image score can ask: *does my set cover what I want to be able to\r
generate?*\r
\r
Ask **🎨 Pick diverse** for 20 images out of a bank that is 47% full body, 35%\r
bust, 12% face and 6% back views, and you get roughly those proportions — on a\r
synthetic reproduction of exactly that shape it returned **0 face shots and 0\r
back views**. The LoRA then renders one shot type well and the rest badly, and\r
nothing ever said so. **⚖️ Balanced pick** returns **5 face, 5 bust, 5 body, 5\r
back** out of the same pool, each bucket filled with the *same* most-varied\r
sampling — and the same **Skip the odd ones out** guard — that 🎨 Pick diverse\r
uses.\r
\r
- **Balance on** — **Framing** by default. It is the axis that carries real\r
  information: on a one-subject bank, person groups are sparse and split into\r
  many small, arbitrary clusters, so balancing on them spreads a selection over\r
  noise. **Framing × person** is there for a dump that genuinely holds several\r
  subjects.\r
- **When an axis can't be satisfied**, it says so instead of quietly filling the\r
  gap: *"Only 3 back images exist in this filter — an even split wanted 15"*. The\r
  freed picks go to the buckets that have room, so asking for 60 still gives you\r
  60 — the deficit is reported as a number, never hidden. If even that isn't\r
  enough, it says how many you actually got and why.\r
- **The result is always stated** — *"Selected 60 of 60 requested, spread over\r
  framing: 15 face, 15 bust, 15 body, 15 back"* — as text, per bucket, next to\r
  what each bucket had available. There is no chart you have to read.\r
- **An unlabelled bank is the normal state**, not an error. Nothing has a framing\r
  until the 📐 Framing pass has run, so the button says which pass is missing and\r
  how many images it would bring in, rather than returning an empty or misleading\r
  selection. 🎨 Pick diverse keeps working without it.\r
\r
Like the other selectors it honours the current filter and search, and it only\r
**selects** — nothing is kept, rejected or deleted.\r
\r
## Is this image really what it says it is?\r
\r
Two things a file will happily lie about, both measured by the ordinary\r
**🔎 Scan quality** pass — plain CPU work, no extra install, no GPU.\r
\r
**Its size.** An image enlarged from 512 px to 2048 px still *reports* 2048, so\r
it walks into a dataset as a high-resolution shot and the LoRA learns\r
interpolated mush. The scan measures how far real detail actually goes and says\r
it in pixels on the image's details line: *"2048 px stored · ~512 px of real\r
detail"*. The worst offenders sit behind the **🧇 Soft detail** filter chip,\r
and *Settings → Captioning & quality → Real-detail minimum* moves the bar.\r
\r
Treat it exactly like the sharpness score: **a shortlist, not a verdict.** A\r
photo with motion blur, a portrait with the background thrown out of focus, and\r
a heavily denoised phone shot all genuinely lack fine detail and all read the\r
same way as an enlargement — which is fine for choosing training images (a LoRA\r
learns as little from either), but it is not proof the image was ever resized.\r
Look before you mass-reject. Two honest limits: a *nearest-neighbour* enlargement\r
is invisible to it (blocky pixels are real high-frequency detail), and large\r
enlargements are under-stated, so the pixel figure ranks images rather than\r
recovering the original file's size.\r
\r
**Where it came from.** The scan reads the file's own metadata and sorts the\r
bank with the **🔎 Origin** chips:\r
\r
- **🤖 AI** — the file still carries generation metadata: a ComfyUI workflow\r
  in the PNG, A1111-style \`parameters\`, or the C2PA/XMP "generated" marker the\r
  commercial generators write. Certain when present.\r
- **📷 Camera** — the file still carries camera EXIF (make, model, exposure).\r
  Strong evidence it was actually photographed.\r
- **❔ Unknown** — nothing left to read. **This is the normal answer**, not a\r
  failure: scrapers, chat apps and social networks strip metadata on sight (on a\r
  36 000-image Telegram export, *every single file* landed here). It is not\r
  evidence the image is a real photo, and it is not evidence it is AI — it is\r
  the absence of evidence, which is why it is its own answer instead of being\r
  quietly folded into "not AI".\r
\r
On an image whose metadata is gone, the details line may add a *hint* when the\r
dimensions are a standard generator size (1024×1024, 832×1216, 896×1152…) and\r
there is no camera EXIF. It says it is a hint; plenty of crops and downloads\r
land on round numbers too.\r
\r
Two smaller facts come free with the same pass: **🎞 Black bars** flags flat\r
letterbox/pillarbox padding (video screenshots, stills padded into a square,\r
which survive a training crop), and the **JPEG quality** of the last save is\r
shown as-is — a low figure means the file has been through a re-encoding\r
pipeline, but it is far too common to be worth a filter.\r
\r
A bank you already scanned picks all of this up on its next **🔎 Scan** — the\r
pass re-visits the images that predate these measurements on its own. You do not\r
need a full rescan.\r
\r
## Sort a bank by medium and by head angle\r
\r
Two more ways to slice a big dump, both built on passes you have already paid\r
for.\r
\r
### 🎨 Medium — what the picture is *made of*\r
\r
**🎨 Classify medium** sorts every scored image into **📷 Photo**, **🅰 Anime**,\r
**🧊 3D render**, **🖌 Illustration** — or **❔ Unsure**. It reads the CLIP\r
embedding the **✨ Score** pass already computed, so it looks at no image twice,\r
downloads nothing, and never touches the GPU. On a 23 000-image bank it finishes\r
in seconds. An image ✨ Score has not reached has no embedding and stays\r
unclassified; the row says how many.\r
\r
**You no longer have to ask for it.** Because it costs nothing beyond what\r
✨ Score already paid, it now runs **automatically at the end of every ✨ Score\r
pass**, and the pass's own line reports it (\`· 🎨 Medium: 812 classified\`). If\r
the CLIP text encoder is missing, the line says *skipped* and names the reason\r
rather than staying quiet. The **🎨 Classify medium** button is still there: it\r
is how you re-run the pass on its own, and how you re-classify images that\r
already carry a verdict — something the automatic run never does, so a verdict\r
you are looking at is never rewritten behind your back.\r
\r
This is **not** the same question as **🔎 Origin** above. Origin reads the\r
*file's metadata* and answers "who made this file". Medium reads *the picture*\r
and answers "what does it look like". A photorealistic AI portrait is 🤖 AI and\r
📷 Photo at the same time; a scanned manga page is ❔ Unknown and 🅰 Anime.\r
Neither is evidence for the other.\r
\r
**What it is worth, measured.** On a real 23 532-image bank, against 167 images\r
labelled by hand:\r
\r
- photograph verdicts were right **90 out of 90** times;\r
- both real anime drawings in the sample were found;\r
- every 3D render and illustration in the sample came back **Unsure**.\r
\r
That last line is the honest shape of this feature. The bar for a non-photo\r
verdict is deliberately six times higher than for a photograph, because the\r
model reads a picture's *subject* as much as its medium: a photo of somebody\r
**cosplaying** an anime character scores as anime. At a lower bar the "anime"\r
pile filled with cosplay photographs and the "3D render" pile with advertising\r
banners. So the pass answers **Unsure** rather than guessing, and the row prints\r
how big that pile is instead of hiding it. Sort by **🎨 Medium confidence ↑** to\r
put the images it nearly could not call in front of you.\r
\r
### ⤢ Angle — where the head is pointing\r
\r
The **🎭 Person groups** pass estimates a head pose while it works. The **⤢**\r
chips turn that into **😐 Frontal** (turned less than 20°), **◑ Three-quarter**\r
(20–60°), **👤 Profile** (more than 60°) and **🔙 From behind**.\r
\r
Two limits worth knowing before you trust a count:\r
\r
- **Profile is under-counted.** A head turned far enough that one eye disappears\r
  often defeats the face detector outright, and an image with no detected face\r
  has no angle at all. The profiles you see are the ones that were still\r
  detectable.\r
- **From behind needs two passes.** It is the crossing of "no face found" with\r
  "the **📐 Framing** pass called it a back view" — because *no face* on its own\r
  is also what a landscape with nobody in it looks like. Without the framing\r
  pass this bucket stays empty rather than claiming a person is there.\r
\r
**If your bank was scanned before this shipped**, its faces have no angle: older\r
builds measured the pose, used it once and threw it away, and the number is not\r
recoverable from what was stored. The ⤢ row then offers to measure them, tells\r
you how many there are and roughly how long it will take on your machine, and\r
does nothing until you click. It re-runs the face detector on those images only,\r
writes nothing but the angle, and leaves your person groups exactly as they are.\r
\r
## Set the bank filters from a sentence\r
\r
At the top of **Triage**, **🗣 Describe the set you want** takes a plain request —\r
\`an amateur photo set, least polished first\` — and moves the bank's own controls:\r
medium, quality flags, resolution tier, sort. The chip counters below then say,\r
measured, how many images that lands on.\r
\r
The model never looks at your images and never chooses any. It reads the sentence\r
and nothing else, so a wrong reading costs you one glance at chips you can edit,\r
not a silent selection you would have to trust. Everything it proposes lands in the\r
same filters a click would set, and clearing them is the same gesture as always.\r
\r
It answers over what your bank has actually measured. The real per-value counts go\r
to the model with the request, so it cannot reach for a bucket that holds nothing.\r
\r
**It says when it cannot.** Asking for what is *in* the pictures — \`women\r
outdoors\` — has nowhere to land while captions cover a small fraction of a bank\r
and framing almost none of it. That part of the request comes back as *not\r
expressible here* rather than as a filter that would return a few thousand\r
convincing, unrelated images.\r
\r
**It will not turn an exclusion into a search.** The ranker returns *more* of a\r
negated thing, not less (\`a woman without a bikini\` measured 60% bikinis against a\r
10.1% baseline), so \`without a watermark\` is reported back to you instead of being\r
quietly sent. To guarantee an absence, use the word-exclude box.\r
\r
## Choose CLIP or SigLIP 2 for Bank semantics\r
\r
Each Bank has its own **Semantic engine** choice in **① Analyze**:\r
\r
- **CLIP** is the compatible default. Its index is the embedding cache already\r
  produced by **✨ Score**, so every existing Bank behaves exactly as before.\r
- **SigLIP 2** is optional. Install the pinned model once in **Setup ▸ Quality\r
  tools**, select it on the Bank, then explicitly build that Bank's semantic\r
  index. Selecting it never starts a scan or downloads a model by itself.\r
\r
The selected engine powers **Find by text**, **Similar to selected**, **Pick\r
diverse**, **Balanced pick**, visual spread/coverage and **Find crops &\r
variants**. The calibrated aesthetic head, NSFW score, visual-style groups and\r
**🎨 Medium** remain on CLIP regardless of this choice.\r
\r
CLIP and SigLIP 2 use separate, model-versioned caches and separate **same-shot\r
group partitions**. Switching swaps the visible partition but keeps both, so\r
returning to an engine restores its grouping instead of erasing completed work.\r
Both partitions and their exact cache entries travel with the existing analysis\r
snapshot on Bank → Dataset, Dataset → Bank and Bank → Bank copies; a changed\r
image fails the fingerprint check and is re-indexed instead of receiving stale\r
analysis.\r
\r
The SigLIP 2 index is resumable and stoppable like Score: completed entries are\r
written atomically, and a later launch pays only for missing, failed or changed\r
images. **Reindex SigLIP 2** rebuilds that cache only; it never touches Score.\r
\r
## Find bank images by describing them\r
\r
Under **Curate**, **🔤 Find by text…** ranks images by how close they are to a\r
phrase you type — \`brunette outdoors, wide shot\`, \`red dress against a white\r
wall\`, \`close-up, harsh flash\`. It reads the Bank's selected semantic index:\r
the existing **✨ Score** cache for CLIP, or the separate index you explicitly\r
built for SigLIP 2. A search itself performs no image inference; searching while\r
a LoRA trains is fine.\r
\r
**It is a ranking, not a filter.** Every image scores *something* against every\r
phrase, so a result list always comes back full. The panel therefore reports the\r
similarity of the best and of the last result, and tells you how far apart they\r
are — *"all about equally close"*, *"the last ones are noticeably looser"*, or\r
*"the tail is much weaker than the top"*. That spread is the useful signal: it\r
says whether you can trust the bottom of the list.\r
\r
**Do not read those numbers as percentages, and do not compare engines by their\r
raw values.** The following measurements are specifically for the default CLIP\r
ViT-L/14 \`openai\` space, on a real bank (48 images from 8 unrelated datasets):\r
\r
| | Range |\r
|---|---|\r
| Top-1 results verified correct by eye | **0.177 – 0.233** |\r
| Guaranteed-unrelated image/phrase pairs | median **0.112**, up to **0.197** |\r
\r
So 0.22 is not "22% of a match" — it is roughly as good as this model ever gets.\r
\r
**And this is why there is no similarity slider.** Look at the two rows again:\r
the unrelated *ceiling* (0.197) is **higher** than two genuinely correct answers\r
(0.177 and 0.178). The distributions overlap, so no cut-off separates "relevant"\r
from "unrelated" — anything below ~0.20 lets false positives through, anything\r
above ~0.18 throws away true matches. A threshold control would be a knob on a\r
boundary that does not exist, so the app gives you a result *count* instead and\r
shows the ranking honestly.\r
\r
The app never compares your scores against those figures either. It measures\r
what a *typical* image of **your** bank scores for **your** phrase, and describes\r
the results relative to that — which is the only version of the question that\r
survives a different bank.\r
\r
**On a bank that is mostly one subject** — the normal case here — expect the\r
ranking to flatten. Images of the same person score 0.60–0.89 against *each\r
other*, far above any text score, and a query's ability to discriminate\r
compresses by 30–70%. The summary will say *"barely above what any image here\r
scores — the order is a hint at best"* when that happens. Believe it: at that\r
point the first result is not meaningfully better than the tenth.\r
\r
It searches **inside the current filter**, exactly like 🎨 Pick diverse and 🎯\r
Similar to selected. So "wide shots, in this subfolder, among the undecided" is\r
just a filter plus a phrase; nothing needs a second search grammar. Results land\r
as a normal selection you review with ✓ Keep / ✕ Reject / ⬆ Promote — nothing is\r
kept or deleted for you. **Clear search** returns to the full grid.\r
\r
**Images missing from the selected index cannot be found by any phrase.** Rather\r
than letting them vanish, the summary counts them. Run **✨ Score** for CLIP, or\r
complete the explicit **SigLIP 2 index**, to include them.\r
\r
### What it is good at, and what it is not\r
\r
The default CLIP engine reads a picture as a whole. It is reliable for **subjects, styles, framing,\r
setting, materials and colour**, and unreliable for three things in particular:\r
\r
| Ask for | What you actually get | Measured |\r
|---|---|---|\r
| **Counting** — "two people" | Photos of people, any number. | On a two-person image, "two people" beat "one person" by **0.001** — pure noise. It separates "one" from "several" at best. |\r
| **Negation** — "without glasses" | *More* glasses, not fewer. | On a photo of an astronaut **wearing** a helmet: "with a helmet" **0.212**, "without a helmet" **0.217**, plain "an astronaut" **0.219**. The negation scored **higher** than the affirmation. |\r
| **Spatial relations** — "to the left of" | Both objects, in any arrangement. | — |\r
\r
The negation case is the one to remember, because it fails *silently and\r
backwards*: CLIP does not penalise "without", it simply ignores the word. Someone\r
searching \`woman without glasses\` gets women **wearing** glasses and has no way\r
to tell the search misfired. The same measurement on a 7,316-image bank: \`a\r
photo of a woman without a bikini\` returned **60% bikinis**, against a 10%\r
base rate — the query did not miss, it inverted. See **Push down** below.\r
\r
These are properties of the model, not bugs to report. Describe what *is* in the\r
frame rather than what is absent, check counting and left/right by eye — and for\r
the negation case, use the **Push down** field described next, because typing\r
"without" will never work.\r
\r
### Push down what you do not want\r
\r
The panel has a second field, **Push down**, for the trait you are trying to get\r
away from: \`hat\`, \`sunglasses\`, \`blonde hair\`. You can also write it inline in\r
the query with a leading dash — \`a woman in a car -hat\` means the same thing.\r
Typing a query that starts negating something ("a woman without a hat") offers\r
you the field instead, rather than letting the search fail quietly.\r
\r
It does **not** filter. The excluded phrase is encoded exactly like the positive\r
one and *subtracted* from each image's score, so images carrying that trait sink\r
in the ranking. They are still in the pool and one can still surface if it is\r
otherwise the best answer. If you need a guaranteed absence, that is a tag\r
filter's job, not this one.\r
\r
**How hard** offers Gentle / Normal / Strong. The default, Normal, was measured\r
over 7,316 real bank images that carry both a CLIP embedding and a written\r
description, across 19 query/exclusion pairs, counting the top 60:\r
\r
| How hard | Top 60 still carrying the unwanted trait | Top 60 still on-topic |\r
|---|---|---|\r
| off | 23.0% | 89.7% |\r
| Gentle | 11.9% | 89.5% |\r
| **Normal** | **7.6%** | **87.7%** |\r
| Strong | 3.8% | 79.8% |\r
\r
Pushing harder always removes more of the trait — what you pay for it is\r
relevance, and that stays essentially flat up to Normal (2 points) then drops\r
off a cliff (10 points at Strong, 25 past it). That is why Normal is the default\r
and why Strong is described as a trade rather than as "better".\r
\r
**Some pairs cannot be separated at all,** and the app says so instead of\r
pretending. Excluding \`a bikini\` from \`a woman at the beach\` barely moved: at\r
every usable strength two thirds of the results still had a bikini, because in\r
this model's eyes a beach photo largely *is* a bikini photo — and by the strength\r
that finally bit, the beach was gone too. After each search the summary reports\r
what actually happened on *your* bank: how many results the push-down brought in\r
that would not have been there, and how strongly the returned set still matches\r
the unwanted phrase compared with a typical image of the bank. When it changed\r
nothing, it says that too.\r
\r
One last caveat, seen in the same measurement: a result can be right on the broad\r
trait and wrong on the detail. A generic indoor query returned a genuinely indoor\r
shot that was not the *kind* of indoor scene the wording implied. Text search\r
brings the likeliest images to the front; the final call stays yours.\r
\r
### Why the first search takes a moment\r
\r
The text encoder is the other half of the selected image/text model. Loading the\r
default CLIP encoder costs about **ten seconds** on the CPU; SigLIP 2 also has a\r
one-time model load. The app keeps the chosen encoder warm after the first\r
search, then releases it when you close the panel or after the idle window.\r
Every phrase is cached under that engine's model key, so CLIP and SigLIP 2 text\r
vectors can never be mixed and re-typing one is free even after a restart.\r
\r
On a memory-tight machine you can set \`bank_scoring.text_search_idle_minutes\` to\r
\`0\`: nothing is ever kept warm, and each new phrase pays the ten seconds instead.\r
\r
## Choose who captions a bank, and which pile\r
\r
The 🏷️ **Caption** pass in ① Analyze has its own **Caption options** row, and\r
every control on it applies to **that run only** — your Settings stay the\r
default and are never rewritten from here.\r
\r
**Which pile gets captioned.** Three choices, and rejected images are in none of\r
them:\r
\r
- **Kept + undecided** — the default, and exactly what the pass always did.\r
- **✓ Kept only** — caption what you have already chosen, and nothing else. This\r
  is the cheap one: on a 20 000-image dump where you kept 300, it is 300 vision\r
  calls instead of 20 000.\r
- **Undecided only** — the opposite errand. Captions feed the 🔍 search and the\r
  🏷️ tag chips, so captioning the undecided pile is how you get *tools* to\r
  triage it with.\r
\r
Each option carries its own count, and the button quotes the number it is really\r
about to write. That number is **not** the size of the pile: images that already\r
have a caption are skipped, so a bank of 4 000 kept images can honestly offer\r
"Caption 12 kept". When everything in a pile already has a caption the button\r
says so and goes inert.\r
\r
**A selection wins.** Select images first and the scope select greys out: the\r
pass captions your selection, and the button switches to counting it. The server\r
would otherwise *intersect* the two, and "Caption 12 selected" could quietly\r
write 4.\r
\r
**Which engine, and which model.** Two more selects on the same row:\r
\r
- **Caption engine** — *Auto* is a chain, not a coin flip: JoyCaption drafts and\r
  Ollama covers whatever it missed. Forcing *JoyCaption only* removes the Ollama\r
  half rather than picking one of two.\r
- **Caption vision model** — any Ollama model you have pulled. It is only used\r
  when the engine can reach Ollama, and it is greyed out otherwise. A model\r
  configured elsewhere stays selectable even if it is not in the live list.\r
\r
This last one matters more than it looks. A captioner that describes plainly\r
visible things in evasive terms produces captions that are about something\r
slightly *other* than your images — and a LoRA trained on those learns to look\r
away too, with nothing in the output to reveal it. The captions read perfectly\r
well. That is the problem. If you caption NSFW material, pair the **Explicit**\r
register with an uncensored (abliterated) model; the app warns you when the\r
model it is about to use does not look like one.\r
\r
You can change the model between runs on the same bank. 🏷️ **Caption** never\r
rewrites anything: it only fills images that have no caption yet, so a second run\r
with a different model captions the rest, not the ones already done. To redo the\r
ones already done, see the next section.\r
\r
## Redo the captions of a bank with a different model\r
\r
🏷️ **Caption** skips images that already have a caption — which is what you want\r
until the day it isn't. Once a bank is fully captioned that button reaches zero\r
images and goes inert, and on a bank you captioned with a model you have since\r
decided was a poor one, "nothing left to caption" is the wrong answer.\r
\r
🔄 **Re-caption**, at the end of the **Caption options** row, is that answer. It\r
runs the same pass with the same engine, model, register and length you picked on\r
that row, on the pile the scope select names — and it **overwrites** the captions\r
that are already there.\r
\r
**It keeps the captions you wrote yourself.** Every caption now records who wrote\r
it — JoyCaption, Ollama, or you. "You" means: typed or corrected in a dataset's\r
caption box, changed by a find/replace across a dataset, or brought back as \`.txt\`\r
sidecars from another tool. That record travels with the text through\r
**Import to bank**, bank-to-bank copies, promotion back to a dataset, and backup\r
restores, so a caption you wrote in a dataset three steps ago is still recognised\r
as yours here. Re-caption skips those rows, exactly as the person pass skips a\r
subfolder you declared to hold one person.\r
\r
**It tells you three numbers before you click, and never merges two of them.**\r
The button quotes what it will rewrite (the pile, minus what it spares). The amber\r
line under the row breaks the rest apart: how many captions it *keeps* because you\r
wrote them, how many it overwrites **whose author was never recorded**, and how\r
many a model wrote. The confirmation repeats them. None is an estimate; they all\r
come from the same count the pass itself uses, so the figure on the button is the\r
number of images that change.\r
\r
**"Origin never recorded" is the one to read carefully.** Captions written before\r
the app started keeping track carry no author, and there is no way to work one out\r
after the fact. Those are re-captioned — sparing them would make this button do\r
nothing at all on any bank that already exists — so if you hand-wrote captions in\r
an older version, they are in that count. It is stated separately from the\r
machine-written ones for exactly that reason.\r
\r
**If you do want your own captions redone**, tick **"Also rewrite the N caption(s)\r
I wrote"** next to the button. It only appears when there is something to protect,\r
it is never pre-ticked, and the confirmation names it again.\r
\r
**There is still no undo.** The bank's ↩ Undo covers keep/reject decisions only;\r
it has never covered captions, and this change does not add one.\r
\r
**It works by pile, never on a selection.** With images selected the button goes\r
inert and says why: a selection can cover pages that were never loaded, so the\r
app cannot count how many of them already have a caption — and it will not run a\r
destructive pass on a number it cannot state. Clear the selection to re-caption a\r
pile. 🏷️ **Caption** still honours selections as it always did.\r
\r
## Review a bank one image at a time\r
\r
Filter chips and bulk actions clear the obvious trash, but the last call —\r
*is this shot good enough for the LoRA?* — is made one image at a time, and\r
squinting at a 140-pixel thumbnail is not how you make it. **▶ Review one by\r
one** (above the grid) opens the images of the **current filter** full size, one\r
after the other:\r
\r
- **✓ Keep**, **✕ Reject**, **⏭ Skip** — each one saves and jumps straight to the\r
  next image. The keyboard is the point: **K** keep, **R** reject, **S** skip,\r
  **←/→** move without deciding, **Esc** to leave. A few hundred images go by in\r
  minutes.\r
- **⏭ Skip** decides nothing (the image stays undecided) but is not shown again\r
  in that run — it's "not now", not "no".\r
- **🎲 Random order** walks what's left in shuffled order instead of folder\r
  order. On a scraped dump of 3 000 photos, sequential order means 200\r
  near-identical frames in a row; random gives you a representative sample from\r
  the first click. Ticking or unticking it mid-run only re-orders what you have\r
  **not** seen yet — nothing you already judged comes back.\r
- Under the image, the facts the passes already computed (resolution, sharpness,\r
  aesthetic score, NSFW, quality flags, person and duplicate groups) so you can\r
  call it without leaving the lightbox.\r
- The counter is honest — *12 / 340* over the snapshot taken when you opened the\r
  review, so a decision that drops the image out of the filter can't make the\r
  run skip images or loop. Each decision is saved on the spot: close after fifty\r
  of them and all fifty are there.\r
\r
The ▶ button on a tile starts the same review **at that image**. A plain click\r
on a tile still selects it for the bulk ✓/✕/⬆ bar, so both ways of working stay.\r
\r
## Compare the copies of a duplicate group\r
\r
The **≈ Duplicates** and **✂ Same shot** filters replace the grid with one card\r
per unresolved group, and those cards used to offer three ways to settle a\r
group: *Resolve ALL — keep best*, *keep first*, or clicking one of the\r
thumbnails. The first two are verdicts you take on trust; the third asks you to\r
tell two copies of the same shot apart in a 96-pixel stamp. **⤢ Compare** — on\r
the group's card, or *⤢ Compare & pick* at the top for the whole list — opens\r
those same copies at a size where the choice can actually be made.\r
\r
- **Side by side** puts every copy of the group on screen at once, each as big\r
  as the screen allows. This is the view that settles *framing* — which one is\r
  cropped, which one has the shoulder in it.\r
- **⛶ Full screen** (**F**) shows one copy filling the frame, and **← →** flips\r
  between them *in the same frame*. That is the view that settles *detail*: the\r
  difference lands on the same pixels instead of asking your eye to carry it\r
  across a gap.\r
- **Under each copy, the numbers that separate them** — resolution, sharpness,\r
  aesthetic score, file weight — with the group's best value **lit**. The copy\r
  with nothing lit is the one that loses on everything. When two copies have the\r
  same dimensions *and* the same weight they are marked **≡ same file as 2**:\r
  they are the identical file, so keeping either keeps the same pixels.\r
- The cursor **opens on the copy the app elected** (the BEST badge), so **K**\r
  is "yes, that one" and moving off it is a deliberate disagreement. The badge's\r
  tooltip says what it wins on — or admits that nothing measured separates the\r
  copies and the tie-break was import order.\r
\r
The keyboard is the same grammar as ▶ Review, at the level this screen decides\r
at: **K** keeps the copy under the cursor and rejects the rest of its group,\r
**R** rejects only that copy and moves to the next (which is how a group of five\r
is worked down one obvious loser at a time), **S** skips the group without\r
deciding, **Esc** leaves. What is this screen's own: **← →** move between the\r
copies of a group, **1**-**9** jump straight to one, **⇧← ⇧→** move between\r
groups, **B** puts the cursor back on the app's pick, **F** switches the layout.\r
\r
A skipped group stays unresolved and is not shown again *in that run* — it is\r
"not now", not "no". When the walk runs out, the run refills itself from what is\r
still unresolved, so a bank with 300 duplicate groups is worked through without\r
going back to the list. Every verdict is saved on the spot, and the losers are\r
**rejected**, never deleted: the ✕ Rejected filter brings any of them back.\r
\r
## Say "these are not duplicates"\r
\r
Both grouping passes answer a question about pixels, and both are sometimes\r
wrong in the one direction you could not correct: a burst of frames, a series\r
shot on a tripod, two crops that a threshold called one picture. Every verdict\r
on offer ended in a rejection — *keep best*, *keep first*, a manual pick — and\r
**⏭ Skip** writes nothing at all, so the group came back on the next run, and the\r
one after that. The only ways out were to reject a photo you wanted, or to keep\r
saying "not now" forever.\r
\r
**≠ Not duplicates** (on the group's card, or **N** in ⤢ Compare) is the missing\r
answer. It keeps **every** copy, rejects nothing, and the group stops being\r
proposed.\r
\r
- **It decides nothing about the images.** They keep whatever status they had,\r
  kept or undecided, and they stay in every other filter. The claim is about the\r
  *relation* between two pictures, not about either one of them.\r
- **It survives a re-group**, which is the whole reason it works. Both passes\r
  renumber the entire bank from scratch on every run, so a verdict remembered as\r
  "group #7" would quietly apply to a different set of images next time. What is\r
  stored is the **pairs**: *this photo and that photo are not the same shot*.\r
  That sentence means the same thing before and after any renumbering.\r
- So a re-group that **splits** the group leaves it answered, and one that\r
  **adds a copy** asks you again — with the new copy on screen. A new member is\r
  a new question, and you were never asked about it.\r
- One answer covers **both stages**: ≠ on a ≈ Duplicates group also settles the\r
  ✂ Same shot group holding the same images. It is a fact about the pictures,\r
  not about which algorithm found them.\r
- **The way back is a line above the list** — *≠ N groups marked not duplicates\r
  — Put them back* — and it stays visible when marking the last group has\r
  emptied the panel, because an undo that vanishes with the thing it undoes is\r
  not an undo. Re-running *Keep best* on a group by name also overrides it: naming\r
  a group is ruling on it again, and you are allowed to change your mind.\r
\r
**One limit, stated plainly:** ≠ records a decision about every *pair* in the\r
group, so a group of 80 copies costs 3 160 of them. Above 80 it is refused, with\r
the reason — a group that size means the duplicate distance is too loose, and the\r
fix is the 🎚 threshold, not 3 000 stored verdicts.\r
\r
## Promote a shortlist into a new bank\r
\r
**⬆ Promote…** has two destinations, and picking the right one saves you a mess.\r
\r
- **📁 An existing dataset** — the end of the funnel. The images are normalized\r
  to webp, deduplicated against what the dataset already holds, and become\r
  training material.\r
- **🗃 A new image bank** — for when you are not there yet. A 9 000-image dump,\r
  200 candidates isolated out of it, and you want to keep working on those 200\r
  apart: give the new bank a name and the selection lands in it, **un-triaged**,\r
  with every bank tool available again (scan, dedup, framing, captions, review).\r
  Nothing is committed to training.\r
\r
With images selected in the grid, those are the ones that go; with nothing\r
selected, every **kept** image does.\r
\r
Either way this is a **copy**. Banks never share their files, deliberately: the\r
app rewrites images in place (a re-crop, a watermark clean), so two banks reading\r
one file would stop being two banks at the first edit. The dialog therefore\r
states, before you click, **how many megabytes** the copy costs — a measured\r
figure for that exact selection, not an average. For photographs it is usually a\r
footnote; the line is there for the day a bank holds something heavier.\r
\r
Your source bank is untouched by all this. It keeps every image, now marked ⬆\r
promoted, and your original folder is never written to — the copies live in the\r
app's own data folder, and deleting the new bank takes them with it.\r
\r
If the copy cannot be written — a full disk, a drive pulled out — the new bank is\r
**discarded** rather than left holding half the shortlist and looking finished.\r
You are told what happened and nothing has changed.\r
## Undo the last bulk decision\r
\r
A bank lets you mark hundreds of images with one click: select the whole filter\r
and press ✕, apply an auto-reject at a threshold, collapse every duplicate group,\r
or run 🚀 Launch all. That is the point of a bank — and it is also the click you\r
most want back when the threshold was wrong or the filter was not the one you\r
thought.\r
\r
After any of those, an **↩ Undo** bar appears above the grid saying what\r
happened and how many images it moved. Press it and every one of those images\r
goes back to exactly what it was: its previous ✓/✕/undecided state *and* the\r
reason it carried. Images the action never touched are not touched here either —\r
if you had already kept a photo by hand and the bulk reject flipped it, undo puts\r
it back to **kept**, not to undecided.\r
\r
The bar does not disappear on a timer, and it survives a page reload: the\r
decision it takes back lives in the app's database, not in your browser tab. It\r
stays until you use it, dismiss it, or run another bulk action.\r
\r
**Its limits, stated plainly.**\r
\r
- **One step.** Only the most recent bulk action is remembered. Run a second one\r
  and it replaces the first — this is a net under the click you just made, not a\r
  history of your session.\r
- **Until the app restarts.** The memory is in the running app. Restart it and\r
  the offer is gone; the decisions themselves are safely saved, as always.\r
- **It never over-claims.** If some of the images have left the bank since (a\r
  re-scan noticed the files were gone), or if you changed some of them yourself\r
  in the meantime — in ▶ Review, or in another tab — those are *not* overwritten.\r
  The result tells you exactly how many it restored out of how many, how many\r
  are gone, and names the ones a newer decision now owns.\r
\r
**What is deliberately NOT offered.** Two bank actions have no undo, because a\r
half-working one would be worse than none:\r
\r
- **🗑 Delete rejected** sends your source files to the recycle bin and drops\r
  their rows with everything the passes had computed about them. Files in the\r
  recycle bin are yours to restore, from your file manager — the app cannot do\r
  it for you, and it will not pretend otherwise. This action also withdraws any\r
  pending ↩ offer, since the images it pointed at are the ones just removed.\r
- **⬆ Promote** copies images into a dataset (or a new bank) through the normal\r
  import path. Un-promoting would mean deleting images in a dataset you may have\r
  already captioned, cropped or trained on. Delete them there if you want them\r
  gone.\r
\r
The 🔄 rotate button needs no undo entry: turn the other way and the image is\r
byte-for-byte the original again.\r
## Find more images like this one — by attribute, not by look\r
\r
**Select an image** in a captioned bank and its tags are already there: beside\r
the gallery on desktop, or in the filter bar on a phone. Tick \`woman\`, \`red\`,\r
\`dress\` or \`balcony\` and the grid narrows to the images whose captions mention\r
them. No extra click, no badge to find.\r
\r
**Select several and the row counts.** Each chip carries how many of your\r
selected images cite it — \`red dress 7 / 12\` means 7 of the 12 captioned images\r
you picked mention it. That is deliberately *not* an intersection: keeping only\r
the tags every single image shares would print 12 next to each survivor (a number\r
that says nothing) and usually leave you with one word. What you want to know is\r
that a tag describes over half of what you selected.\r
\r
The row is honest about what it did **not** count, on its own lines:\r
\r
- images in your selection with **no caption yet** — named, not folded into the\r
  denominator, so \`7 / 12\` always means 7 of 12 images that had something to say;\r
- images whose caption held **no word worth filtering on** (\`a photo of her\`) —\r
  a different problem with a different fix;\r
- a selection **too large to read in one request**, which says how many images it\r
  left out rather than quietly shrinking the total.\r
\r
Tick a chip and the row **holds still** while the filter runs, even though\r
filtering clears the selection — it keeps showing the tags of the selection you\r
filtered *from*.\r
\r
The 🏷️ **badge on a tile** is still there, in the bottom-right corner next to ▶\r
and ⛶ where the tile's actions live. It reads one image's tags *without*\r
selecting it. On an image with no caption — or a caption with no word worth\r
filtering on — the badge stays visible and greyed, and its tooltip says which of\r
the two it is: a feature that silently disappears is indistinguishable from one\r
that was never built.\r
\r
This is the readable cousin of **🎯 Similar to selected**, and the difference is\r
worth knowing because they fail differently:\r
\r
| | 🎯 Similar to selected | 🏷️ Tags of this image |\r
|---|---|---|\r
| Matches on | the whole look (the selected CLIP or SigLIP 2 index) | words *you* ticked |\r
| Works without captions | yes | no |\r
| Tells you *why* it matched | no | yes — the chips you ticked |\r
\r
Details that decide what you get:\r
\r
- **Several chips mean AND.** Ticking \`red\` and \`dress\` shows images mentioning\r
  both, so every extra chip narrows further. The line under the chips says so\r
  while the filter is active.\r
- **Chips are matched as whole words**, in captions *and* file names. \`car\` will\r
  not bring back \`scarf\`. (The 🚫 exclude box below is looser — it matches\r
  anywhere — because a word you type by hand is often a fragment on purpose.)\r
- **Booru captions keep their tags whole** (\`red dress\` stays one chip); prose\r
  captions are cut into words, so \`golden hour\` becomes two chips and ticking\r
  both means "captions with both words", not "captions about golden hour".\r
- **It only sees what a captioner wrote.** An attribute nobody put in words is\r
  invisible here, however plain it is in the picture. Caption more of the bank\r
  (🏷️ Caption all) and the chips get better.\r
- It composes with every other filter, and it travels with them — **Select all\r
  in filter**, **▶ Review** and the curation picks all work on what you can see.\r
\r
## Hide images you have already handled\r
\r
The bank's 🔍 search box narrows the grid *to* a word. Next to it, the 🚫\r
**Exclude words** box does the opposite: it hides every image whose **caption or\r
file name** contains what you type. That turns a captioned bank into a checklist\r
— *what have I not tagged yet?* — instead of a list you have to keep re-reading.\r
\r
- **Several words at once**, comma-separated: \`logo, watermark, screenshot\` hides\r
  anything mentioning any of them.\r
- **It composes with everything else** — the search box included. Searching\r
  \`dress\` while excluding \`red\` gives you the dresses that are not red, and the\r
  filter chips, subfolder, resolution tier and framing all still apply.\r
- **It travels with the filter**: **Select all in filter**, **▶ Review one by\r
  one** and the curation picks (🎨 diverse, ⚖️ balanced, similar) all work on the\r
  visible set, so an image you hid is never handed back to you by a pick.\r
\r
Two limits worth knowing:\r
\r
- **It matches anywhere in the text**, like the search box — so \`car\` also hides\r
  \`scarf\`. Type the longer word when that matters.\r
- **Images with no caption are never hidden.** They have nothing to match, and\r
  hiding them would remove exactly the images a checklist is looking for.\r
\r
Unlike the sort, the exclude box is **not remembered** between visits: an order\r
you can see in a menu is a habit, but images missing from a grid for a reason you\r
set last week reads as data loss.\r
\r
## Sort a grid to review faster\r
\r
Filters answer *which images*; sorting answers *which one first*. Both grids\r
have a **Sort** control, and it changes nothing but the order — the same images\r
match, the counts stay put, and every bulk action keeps operating on exactly\r
what the filters left.\r
\r
In a **bank** (View ▸ Sort, next to the tile size) you can order by *anything the\r
passes measured*, either way. The menu is grouped by the pass that produces the\r
figure, so a greyed-out section also tells you which pass to run:\r
\r
- **📁 File** — **Resolution ↓ / ↑** (megapixels, so a 900×900 outranks a wider\r
  1200×300) and **File size ↓ / ↑** (bytes on disk — the one figure no filter\r
  chip exposes).\r
- **✨ Score** — **Aesthetic ↓ / ↑** (the 1–10 rating; ↓ puts your keepers on the\r
  first page, ↑ puts the duds there, which is usually the faster way to prune)\r
  and **NSFW likelihood ↓ / ↑**.\r
- **🔎 Scan quality** — **Sharpness** (↑ brings the blurry misses to you),\r
  **Noise**, **Contrast** (↑ = the flattest, near-empty frames first), **Detail**\r
  (↑ = the enlargements pretending to be big images), **Letterbox bars** and\r
  **JPEG quality**.\r
- **🎭 Faces** — **Face confidence ↓ / ↑**, the detection score: ↑ surfaces the\r
  tiny, turned or half-hidden faces.\r
\r
A chip and a sort answer different questions. A chip only ranks the images that\r
*cross* its threshold, so "the noisiest of the ones I am keeping" — all of them\r
below the threshold — is a question only the sort can answer, and no chip ranks\r
the other way round at all.\r
\r
**The bank remembers the order you chose, per bank.** Reopen it tomorrow and it\r
opens the way you were reviewing it; other banks keep their own. Pick **Default**\r
to forget the preference.\r
\r
In a **dataset** (above the grid, next to the decision chips) there are two\r
kinds of entry, and they answer different questions:\r
\r
- **Face similarity ↓ / ↑** — the ArcFace cosine against your reference photo\r
  computed by **🎭 Analyze faces**. ↓ is "who looks most like my subject", ↑ is\r
  the shortlist to cut. This *ranks* the whole grid.\r
- **Shot type** — face, then bust, then body, then back, in the order the\r
  composition bar counts them. This *groups*: it ranks nothing, it puts every\r
  shot of one kind in a single run so you can compare like with like. A grid in\r
  arrival order interleaves the four kinds, which is the wrong arrangement for\r
  the question you are actually asking — *do I have too many of these, not\r
  enough of those, and which of these near-identical ones do I keep?* The shot\r
  type is the one the **📐 Classify framing** pass wrote (and the one the shot\r
  card carried, for a generated image).\r
- **Shot type, then face similarity ↓** — the same grouping, with the closest to\r
  your reference at the head of each kind. This is the order for curating: walk\r
  down a run and the ones to cut are at its end.\r
\r
Two things worth knowing:\r
\r
- **Images a pass never reached always go last**, in both directions. An\r
  un-analysed image has no score — putting it first would bury the very images\r
  you asked to see.\r
- **A sort you have no data for is greyed out** and says which pass to run,\r
  rather than pretending to reorder. Run the pass, and it lights up.\r
\r
In a bank the ordering is done by the database over the *whole* filter, not just\r
the page you can see — so **Select all in filter** and **▶ Review one by one**\r
walk the same order you are looking at.\r
\r
## Move through a dataset without closing the image\r
\r
Open any dataset image full screen (the 🔍 on its tile) and you can walk the\r
whole grid from there: **⟨** and **⟩** on the left and right edges of the picture,\r
or the **←** and **→** keys. **Esc** closes, as before.\r
\r
The badge next to the image's name — **12 / 340** — is the part worth reading. It\r
counts *the images the grid is showing you*, so:\r
\r
- **The arrows follow your filters and your sort.** Chip the grid down to "34\r
  awaiting ✓/✕", sort by face similarity, and ⟩ walks those 34 in that order.\r
  Change a filter and the badge changes with it. They never step onto an image\r
  the grid is currently hiding — if they did, you would have no way to notice.\r
- **They cross pages.** A dataset over 500 images is paged, and ⟩ turns the page\r
  under the overlay: close the lightbox and you are on the page holding the\r
  image you were just looking at, not where you started.\r
- **They stop at the ends.** There is no wrap-around: on the first image ⟨ goes\r
  grey and says *"You are on the first of the 340 images shown here"*, and the\r
  same at the other end. On a wall of near-identical shots, a loop that silently\r
  restarts makes "have I seen everything?" unanswerable.\r
\r
What does **not** travel with you: the 100 % zoom, an open **⧉ Compare with\r
original** pane, and an improvement running on the image you left. Each image is\r
inspected from a clean slate — a pane captioned *original* is always the parent\r
of the picture in front of you, never of the previous one.\r
\r
Navigating is a *read*, so it keeps working while a generation, a captioning\r
pass or a watermark scan holds the dataset — the same rule as opening an image\r
and ticking a selection. Only the edits in the bar (crop, mirror, rotate,\r
improve) wait for the pass.\r
\r
The rescue pairs in **Curation** are the one place with no arrows: there you are\r
judging one pair, not walking a list.\r
\r
## Keep or reject a dataset image without leaving the picture\r
\r
The full-screen view is where you can actually *see* whether a hand is right or\r
an eye is mush — so that is where the verdict belongs. The bar under the image\r
carries the same three buttons as the Bank's **▶ Review**, on the same keys:\r
\r
- **✓ Keep** — \`K\`\r
- **✕ Reject** — \`R\`\r
- **⏭ Skip** — \`S\` (or **→**)\r
\r
**Keep and Reject move you on** as soon as the verdict is saved, so a folder of\r
300 pictures is worked through with one hand on the keyboard and never a return\r
trip to the grid. **Skip is nothing but "next"**: the image keeps whatever it\r
already had, undecided included. **←** goes back the same way — navigation only,\r
it decides nothing.\r
\r
It is the *same* verdict as the ✓ / ✕ on the tile behind the overlay, not a\r
second one: only kept images are captioned, exported and trained on, and the\r
grid, the counters and the ⬇ Export all read that one status. The chip beside\r
the image's name says which one it is carrying right now — **✓ kept**,\r
**✕ rejected** or **· undecided** — so you can tell a landed decision from a\r
missed keystroke.\r
\r
Two things it deliberately does not do. **Nothing is deleted**: a reject is a\r
status, the file stays on disk and ✓ takes it back. And **the verdict is sent\r
before you move** — on a slow disk the buttons grey out for a moment rather than\r
walking on with a decision still in flight.\r
\r
At the end of the list there is nowhere to advance to, so the picture stays in\r
front of you wearing its new chip; the ⟩ arrow already says which end that is.\r
\r
## Inspect an image on a phone\r
\r
Below a phone-sized window the lightbox changes shape, and it is the same\r
picture, the same actions and the same keys — only their arrangement moves.\r
\r
- **The image takes the screen.** In a side-by-side comparison, both panes do.\r
- **Every action moves behind one button**, the **☰ Actions** pill floating at\r
  the bottom of the picture: compare with the original, compare with the\r
  reference, crop, mirror, rotate left and right, improve, upscale, the Klein\r
  instruction with its editor and its model, and the links to Settings. Nothing\r
  is dropped and nothing is renamed — it is the same list, in the same order,\r
  in a panel instead of a strip.\r
- **The panel is a drawer, not a new screen.** It covers the bottom of the\r
  picture and leaves the top of it visible, so you can see what you are about to\r
  rotate. **Esc** peels one layer: it closes the panel first, and the lightbox\r
  only once the panel is closed. **Done** and the pill itself close it too.\r
- **Asking to compare closes the drawer**, because a comparison is a request to\r
  *look* at something. The edits (rotate, mirror, improve) leave it open — those\r
  get chained.\r
- **⟨ / ⟩ and the ← → keys still walk the grid**, and moving to another image\r
  closes the panel with the picture it belonged to.\r
\r
Why it changed: at 400 px the old bar was not a bar. Crop, Mirror, two Rotates,\r
two Improve buttons and the Klein note each took a full-width row, and with the\r
Klein instruction editor unfolded the photo itself was left **96 px tall** —\r
about 11 % of the screen. Side-by-side comparison, where size is the entire\r
point, gave each pane **144 px**. Measured again after the change, on the same\r
screen: **538 px** for a single image whatever the editor is doing, and **354 px\r
per pane** in comparison.\r
\r
On a desktop none of this applies: the actions stay in the bottom bar, or in the\r
side rail beside a portrait photo, which already spends width the image cannot\r
use.\r
\r
## Compare an improved image with the original\r
\r
Two things in the app never overwrite an image — they add a **candidate** next\r
to it, and leave the choice to you:\r
\r
- **✨ Upscale & improve** in the dataset lightbox (a manual Klein pass, 2 MP by\r
  default);\r
- the automatic **small-image rescue** of scraped images under 768 px.\r
\r
Open that candidate full screen and it now carries **⧉ Compare with original**.\r
The view splits in two named panes — *Original* and *Improved* (or *Klein\r
rescue*) — **side by side on a wide screen, stacked on a phone**, where width is\r
the scarce axis and two half-width thumbnails would prove nothing.\r
\r
Both panes are the same size and both images are fitted inside them, so they are\r
shown at **the same scale and the same framing** even though the candidate has\r
more pixels. That matters: an improve pass rescales to a megapixel budget, and\r
two images displayed at different scales cannot be compared honestly.\r
\r
**Zoom is off inside the comparison**, and the hint under the image says so. At\r
100 % a 2 MP result and a 0.5 MP original cover different parts of the subject —\r
that is not a comparison. Leave the comparison (⊟) and the usual click-for-100 %\r
inspection is back, on whichever image you are looking at.\r
\r
When you **✓ Keep** a completed **✨ Upscale & improve** candidate, LDS keeps\r
both files but returns its original to **Undecided** automatically — so the\r
improved image is the one selected for training. This happens in the lightbox\r
and with bulk **✓ Keep**, even if you selected both tiles. Nothing is deleted:\r
you can still compare them, and can mark the original **Keep** again later if\r
you deliberately want to train on both.\r
\r
If the original was deleted, rejected and purged, or simply never recorded (very\r
old rows), there is no button — a short amber note says why instead, so a\r
missing control can't be mistaken for a bug. Everything else in the lightbox —\r
✂ Crop, ⇄ Mirror, ✨ Upscale & improve — is unchanged and still acts on the\r
image you opened.\r
\r
## Compare an image with the dataset reference photo\r
\r
⧉ *Compare with original* only exists on the two kinds of candidate above. The\r
question you actually ask of an ordinary generated variation is a different one\r
— **is this still the same person?** — and its answer is the reference photo,\r
which lives in another panel and is therefore never on screen beside the image\r
you are judging.\r
\r
Open any image in the dataset full screen and it now carries\r
**◐ Compare with reference**. Same split view, same named panes — *Reference*\r
and *This image* — side by side on a wide screen, stacked on a phone. It works\r
on **every** image, generated or imported, not only on improve candidates.\r
\r
**Each pane fits its own image**, and that is the honest thing to do here: the\r
reference is a square head crop and the image beside it may be a full-body plan,\r
so there is no shared scale to promise. The hint under the panes says\r
*different framings* rather than *same scale* — that promise belongs to the\r
comparison against the original, where both images really are two renderings of\r
one shot.\r
\r
The two comparisons are **exclusive**: pressing one leaves the other, because\r
two pairs of panes at once are four thumbnails and prove nothing. On an improved\r
image both buttons are there and you can flip between the two questions; on a\r
plain variation only ◐ *Compare with reference* is.\r
\r
A dataset with **no reference photo yet** shows no button and no warning — the\r
reference panel already asks you for one, and a second nudge here would be noise\r
on a screen that cannot act on it. Zoom is off inside this comparison too; leave\r
it (⊟) for the usual click-for-100 % inspection.\r
\r
## Tune the Bank filter thresholds\r
\r
The filter chips (🌫 Blurry, 📐 Small, ≈ Duplicates…) are verdicts, and every\r
verdict comes from a number. Those numbers used to live only in\r
*Settings ▸ Captioning & quality*, three screens away from the bank you were\r
triaging. They are now also under the chips themselves: open **🎚 Filter\r
thresholds** above the grid.\r
\r
It is the **same setting in both places** — one value, seen twice — so anything\r
you change here applies to **every bank**, and the panel says so at the top.\r
\r
The twelve knobs are grouped by the question they answer: **Image quality**,\r
**Duplicates**, **Size & framing**, **Content**, **Style**. The first two are\r
open by default; the rest fold away, and a folded group tells you how many of\r
its values you have moved off the default.\r
\r
Three things each control tells you that a bare number cannot:\r
\r
- **Which way catches more.** "Stricter" is not a direction. *Duplicate\r
  distance* is a distance in hash bits — **raise** it to catch more\r
  near-duplicates. *Semantic duplicate similarity* is a similarity — **lower**\r
  it to catch more. They sit side by side and they move opposite ways, so each\r
  field spells its own direction out in a sentence next to the input.\r
- **When it takes effect.** Eight of them re-sort the bank the moment you save,\r
  because the scan stores raw measurements and the verdicts are recomputed on\r
  every read — no rescan, ever. The other four are baked into stored groups by a\r
  pass, so they carry a button that re-runs that pass on the spot. Re-grouping\r
  duplicates is cheap: it walks the stored hashes and decodes nothing.\r
- **How many images it would touch.** As you change a read-time value, the panel\r
  asks the server how many images that number *would* flag and shows\r
  \`1 240 → 3 019 images flagged\` before you save anything. Nothing is written\r
  until you press **Save**.\r
\r
Every field has **↺ Reset to default** (it only appears when the value is not\r
the default), and the header carries **↺ Reset all to defaults**. The defaults\r
come from the server, so they are always the real shipped values.\r
\r
### What editing an image costs it\r
\r
Crop, ✂ Mirror, ↺ Rotate and the watermark cleaners **overwrite** the file the\r
trainer will later copy verbatim, so whatever they discard is discarded for good.\r
They all follow one rule: **keep the file's format and re-encode it without losing\r
pixels.** A PNG stays a PNG, a WebP is rewritten losslessly (crop it ten times and the tenth\r
is identical to the first), and the file keeps a name that matches what is inside\r
it. JPEG is the exception nobody can fix — it has no lossless mode — so a JPEG is\r
re-saved at the highest practical quality with no chroma subsampling rather than\r
converted to something heavier to protect pixels that were already lossy.\r
\r
Two honest caveats:\r
\r
- **A large crop still resamples.** A box longer than 1024 px is normalised *down*\r
  to a 1024 px long side, and only the *encoding* is lossless — that downscale\r
  never can be. A box at or under 1024 px is a pure cut, so it is lossless end to\r
  end, as is the watermark **✂ auto-crop**, which only cuts and never resizes.\r
- **Files get bigger.** A cropped photo that used to weigh ~200 KB now weighs\r
  ~950 KB. That is the price of not throwing pixels away. Thumbnails and the\r
  copies uploaded to a generation API are unaffected: they stay small on purpose.\r
\r
### A crop is never enlarged\r
\r
A crop used to be stretched *up* to a 1024 px long side as well: select 240×180\r
and the file stored was 1024×768. That enlargement invented no detail — shrinking\r
such a file back recovers the real crop almost exactly — and since the encoder\r
went lossless it cost roughly **6× the bytes** for nothing. A crop now keeps its\r
own size, and only comes *down* to 1024 px.\r
\r
Two consequences worth stating plainly:\r
\r
- **Your dataset can end up mixing image sizes.** That is fine — training buckets\r
  images by size — but a tile cropped out of a small area really does carry less\r
  detail than a native shot of the same framing, and it always did; it just used\r
  to look like 1024 px.\r
- **The composition meter says so.** The old ⚠ *Upscaled* line is now\r
  ⚠ *Under training resolution*. It fires on the same measurement and means the\r
  same thing it always meant: this framing bucket is filled by cropping far into\r
  photos rather than by native shots — add native shots for it. (Images imported\r
  with the automatic head-crop *are* still enlarged to 1024, so both shapes land\r
  under the same warning.)\r
\r
Images you cropped **before** this changed keep the pixels they have — nothing is\r
re-processed retroactively, and re-cropping an already-degraded file cannot bring\r
back what the old encoder removed.\r
\r
## Why a ↻ re-run button is greyed out\r
\r
A bank runs **one pass at a time**. While a ✨ Score, a 🔎 Quality scan or a\r
🚀 Launch all is walking it, the ↻ buttons in this panel are disabled — and each\r
one says which pass is holding the bank and how far it has got, for example\r
*✨ Score pass is running on this bank — 137 / 412*. Wait for it to land, or\r
press **Stop** in the ⏳ progress bar at the top of the bank; the buttons come\r
back by themselves the moment the bank is free.\r
\r
When a re-run does start, the button reports what the pass produced right where\r
you pressed it: **\`Done — 12 duplicate groups · 34 images (was 9 · 26)\`**. If\r
your new value groups exactly the same images it says so — *unchanged* — rather\r
than leaving you unable to tell a no-op from a pass that never ran.\r
\r
## Rotate a sideways image\r
\r
Scraped folders and phone exports are full of shots lying on their side. Both\r
places you meet an image can turn it a quarter turn, and neither charges you for\r
it. (Asked for by 1Tomber, GitHub issue #17.)\r
\r
**In a dataset**, open the image (click its tile) and use **↺ Rotate left** /\r
**↻ Rotate right** in the bar under the picture, next to ⇄ Mirror. The file\r
keeps its name, its caption, its status and its format — a PNG stays a PNG, a\r
WEBP stays a WEBP. Four turns bring you back to exactly where you started:\r
measured on the shipped encoder, a PNG and a WEBP come back **byte-identical**\r
after going all the way round, so a mis-click costs nothing. The one exception\r
is a JPEG, which the format itself forces to be re-encoded on every save: at the\r
quality LDS writes (95, no chroma subsampling) that is around 46 dB PSNR — far\r
below anything visible, and it barely grows with more turns — but it is not\r
free, so it is worth knowing. Datasets normally hold WEBP, so this mostly\r
concerns files restored from an old backup.\r
\r
Rotation is deliberately **not** part of ✂ Crop, even though that is where you\r
might look for it first. Cropping can **resample** the image (a box longer than\r
1024 px is scaled down to a 1024 px long side), and resampling costs detail no matter how\r
carefully the result is then saved. A quarter turn resamples nothing at all: it\r
just moves existing pixels to new coordinates. Sending it through the crop lane\r
would make it pay a price it does not owe.\r
\r
**In a bank**, your own folder is never written to — so a bank rotation does not\r
touch your files at all. The turn is remembered against the image and applied to\r
what the app shows you and to what it copies when you **⬆ Promote**; your\r
original keeps its exact bytes, whatever you do. Select the images and use\r
**↺ Rotate left** / **↻ Rotate right** in the selection bar to fix a whole\r
sideways batch at once, or turn one image without leaving **▶ Review** with the\r
↺ / ↻ buttons (keyboard: \`[\` and \`]\`). Rotating in Review never decides\r
anything — the image stays under your cursor so you can judge it once it is the\r
right way up.\r
\r
One caveat worth stating: the analysis passes (👤 Subject, ✨ Score, 📐 Framing)\r
still read the original file, so turning an image does **not** re-run them. Turn\r
first, then run the passes if you want them to see it upright.\r
\r
## Crop and upscale inside a bank\r
\r
A bank is where the filtering and the curation happen, but reframing or\r
upscaling a shot used to mean leaving it: promote into a dataset, edit there,\r
export into a **new** bank, and start curating again. Both edits now happen in\r
the bank itself, so the loop is *curate → edit → re-analyse → promote*, in one\r
place. (Asked for by nofaceman on Discord, backed by mr.arrow.)\r
\r
**✂ Crop** is per image, in **▶ Review** — the only place a bank shows a picture\r
big enough to draw a box on. Open Review (or press ▶ on a tile), then click\r
**✂ Crop** or press \`C\`. Drag the box, or snap it to a ratio, and confirm.\r
Cropping decides nothing: the image stays under your cursor so you can judge it\r
once it is framed properly.\r
\r
**Nothing is resampled here**, and that is the one real difference from the crop\r
inside a dataset. A dataset crop scales a box longer than 1024 px down to a\r
1024 px long side, because a dataset image is training material and that is its size. A bank\r
sits *upstream* of that choice — shrinking here would pick your training\r
resolution before you have even picked a dataset, and would do it silently. So a\r
bank crop is a pure cut: it keeps the pixels inside the box, and the dataset\r
still decides the size when it imports.\r
\r
**✨ Upscale & improve** is a pass, on the **✂ Edits** panel (⚙ Passes). It takes\r
the same kept / undecided / unkept / selection scope as everything else, which\r
matters more here than anywhere: this one spends GPU-minutes **per image**. Pick\r
the engine on the panel — **Klein** re-renders detail from a prompt (sharper, and\r
skin and colour can shift) or **SeedVR2** resolves detail and leaves the original\r
look alone — then launch. It runs in the background with a progress bar, and ⏹\r
Stop ends it between two images, keeping everything already done. Unlike the\r
dataset version, there is no candidate to validate: a bank *is* the review, so\r
the result replaces what the bank shows.\r
\r
**Your own files are never written to.** Both edits land in a copy the app keeps\r
next to the bank, exactly like the watermark cleaning. **↩ Revert** on the ✂\r
Edits panel throws those copies away — for the selection, or for the whole bank —\r
and gives you back the image it started from, including any rotation the edit had\r
absorbed. In ▶ Review, **Revert all edits** does it for the image on screen.\r
\r
**↩ Undo last edit** goes back just one step: after a manual crop and an upscale,\r
it removes the upscale and keeps your crop. Repeat to undo earlier edits. The\r
Edits panel offers the same action for the selection or for each edited image.\r
In Review, **Compare before / after** shows the input of the last edit beside\r
the current result, including the cropped input of an upscale.\r
\r
History is saved for new edits from this update onward; previous versions already\r
discarded by older releases cannot be recovered. Retained versions use disk space\r
until undone or fully reverted. Missing or changed previous files are reported\r
and left unchanged when undoing.\r
\r
Two consequences worth knowing. First, an edit **clears every measurement taken\r
from the old pixels**, so ✨ Score, 📐 Framing and the rest pass over those images\r
again — which is the point: a sharpness score read off the shot before you cropped\r
it describes an image the bank no longer holds. Second, ✨ Upscale & improve does\r
not re-run on an image it has already improved; **↩ Undo last edit** lets you try\r
again without losing the crop underneath. **↩ Revert** also remains available.\r
\r
## Repaint one detail without regenerating the image\r
\r
Two people asked for this from opposite directions on the same week: one wanted\r
the watermark remover pointed at a necklace and some skin blemishes, the other\r
wanted to fix a small glitch in a fresh picture without regenerating the whole\r
thing. Same hole.\r
\r
The app already had the hard part. **🧽 Clean** repaints exactly the box you draw\r
and leaves every pixel outside it **byte-identical** — but its instruction was\r
frozen on "reconstruct a clean, natural image", so it could only ever be aimed at\r
a watermark. **✦ Edit**, the other lane, takes any instruction but re-renders the\r
**whole** image, which drifts outside the area you cared about.\r
\r
**✦ Repair** is the first lane with both. Open the image (click its tile) and press\r
**✦ Repair** in the action bar. Draw the zone, type what should be there —\r
*"remove the necklace"* — and press **✦ Repair** again. Only that zone is\r
repainted. Everything outside it comes back exactly as it was, to the byte.\r
\r
**Two shapes, one button.** Inside that dialog you choose how to point at the\r
area:\r
\r
- **▭ Box** — drag a rectangle. The app crops a square around it and works on\r
  that crop, so it is quick and its memory use does not depend on how large the\r
  photo is. Right for a mark in a corner.\r
- **🖌 Brush** — paint over the thing itself, with a size slider, an eraser and\r
  Clear. The model sees your paint plus a generous ring of context around it —\r
  a localized touch-up travels as a native-resolution crop, and only a paint\r
  job that spans most of the frame sends the whole (size-capped) picture.\r
  Right for jewelry, glasses, straps — anything a rectangle would only enclose\r
  by taking a lot of its surroundings with it. Pixels you did not paint are\r
  copied from your file either way.\r
\r
**Selection tools beside the brush.** In 🖌 Brush mode, four shapes fill the\r
area in one gesture: the **lasso** (trace around it; it closes when you let go),\r
the **polygonal lasso** (click each corner, then click the first point,\r
double-click or press Enter to close it), the **rectangle** and the **ellipse**\r
(drag; hold Shift for a square or a circle). With **⌫ Erase** on, a shape\r
removes from the area instead. What leaves is the same mask as a painted one.\r
The Photoshop shortcuts work in Brush mode: **B** brush, **L** lasso,\r
**Shift+L** polygonal lasso, **M** rectangle, **Shift+M** ellipse, **E**\r
eraser, **[** and **]** brush size. **Esc** drops a polygon you are drawing;\r
with nothing in progress it closes the dialog. Keys typed in the description\r
field stay in the field.\r
\r
Both work under a finger, so this is usable from a phone. The brush was\r
contributed by OneCodingDude on GitHub.\r
\r
**The brush needs one small install.** The masked pass runs on **LanPaint**, a\r
training-free inpainting sampler (a ~1 MB ComfyUI node pack, no Python\r
dependencies): Klein is an edit model, not an inpaint-trained one, and\r
conditioning it like one is what used to hand back a smeary patch — reported by\r
charlesangus on GitHub, and exactly what LanPaint exists to fix. Setup ▸ the\r
**LanPaint sampler** row installs it; restart ComfyUI afterwards so it loads.\r
Your paint is also grown by a few pixels before the model sees it, so the\r
edges of the removed thing get rebuilt instead of leaving a halo — and the\r
best prompts describe **what should be behind** (*"bare skin"*, *"plain\r
wall"*) rather than naming what to remove.\r
\r
The 🚩 button next to it opens the same editor from the other intention — you\r
spotted a watermark the scan missed. Same screen, same zones; what differs is\r
whether you press 🧽 Clean or ✦ Repair once you are there.\r
\r
A few things worth knowing:\r
\r
- **It says nothing about watermarks.** A repair does not flag, clear or stamp\r
  anything: the image keeps whatever watermark state it had. It is an edit you\r
  asked for, not a verdict.\r
- **Your original is preserved first.** The master is copied aside *before*\r
  anything is written, so a repair that fails costs you nothing — the file is\r
  left exactly as it was.\r
- **An empty description is refused**, on purpose. Falling back to the watermark\r
  sentence would repaint your zone with an intention you never expressed.\r
- **↩ Undo puts the previous image back**, one step deep, so trying another\r
  description costs nothing — which is the normal way to use this: look, not\r
  right, change the sentence, go again. The dialog stays open after a repair for\r
  exactly that. The undo is consumed once used, and it never reaches the\r
  write-once original kept for ↩ Undo cleaning — undoing a repair must not throw\r
  away a watermark clean you made earlier and still want.\r
- It runs on Klein through ComfyUI, one round-trip per repair.\r
\r
**On a picture you just generated, too.** Open a generated image full size — on\r
the Canvas, or from a checkpoint gallery — and press **✦ Repair** next to ⬇ and\r
✨. Same gesture, same guarantee: a stray finger or an unwanted object no longer\r
means throwing away the render you liked and rolling the dice again.\r
\r
## Clean the watermarks a bank found\r
\r
**🚩 Find watermarks** flags the images carrying an overlaid logo, URL or\r
@username. Removing them used to mean promoting the watermark into a dataset\r
first and cleaning it there; the bank now does it itself, in **two steps you\r
launch by hand** — cheapest and safest first:\r
\r
1. **✂ Auto-crop** cuts off the marks sitting in a border strip. No model, no\r
   GPU, no invented pixel: it simply trims the band up to the mark, and only\r
   when the image stays big enough to train on. Anything it can't crop that way\r
   is left flagged, on purpose.\r
2. **🧽 Inpaint** repaints what's left. **LaMa** (fast, non-generative) repaints\r
   the marked zones and leaves marks *on the subject* flagged. **Klein** (slower,\r
   via ComfyUI) works in two steps: the zones the scan found are **erased** on the\r
   photo, and then the **whole photo** is re-rendered with the instruction to\r
   remove the watermarks. The erasing is what stops the model handing the mark\r
   back; the whole-photo pass is what also clears the marks the scan *missed* — a\r
   mark tiled across the picture, one on the subject, one the detector boxed in\r
   the wrong place. The price is an image whose every pixel is regenerated. Each\r
   engine says what to install when it isn't ready, and the button stays off\r
   rather than failing mid-pass.\r
\r
   **It is a generative pass, not a mask, so read the result.** Measured on the\r
   shipped settings: a photo tiled wall-to-wall with a mark came back with all\r
   twelve zones gone and looking clean — the case that was hopeless before,\r
   because there was no unmarked area to copy from. A photo carrying seven\r
   distinct logos came back with all seven gone. What can still survive is a mark\r
   **nobody found**: nothing erased that one, so the model is free to keep it.\r
\r
   **Why the erasing matters, in one measured example.** Run without it, the same\r
   photo came back with a round logo *redrawn* as a plausible **moon in the sky**\r
   — the model reinterpreting a mark it could still see rather than deleting it.\r
   A re-run of 🚩 Find watermarks sees nothing wrong with an image like that (a\r
   moon is not a watermark), so it would stay marked *cleaned* and no later step\r
   would catch it. Erasing the zones first removed every trace of that. It is\r
   still worth a look at the picture.\r
\r
   **Three dials, right there under the engine.** Picking Klein reveals the\r
   **prompt it is actually sent** (\`remove watermark\` by default, editable, with\r
   *Reset to default* to get it back), the **processing size** the photo travels\r
   at (1 – 4 MP, default 2 — higher means finer regenerated detail and more VRAM\r
   and time, and a photo already smaller than the setting is never enlarged), and\r
   **what size the cleaned file is written at**: back at your file's own\r
   dimensions, as before, or at the render's size — in which case **the file\r
   changes dimensions**. The dataset's Clean bar offers exactly the same three,\r
   and they are one stored choice, so setting them on either side arms both.\r
   Every clean also writes the prompt, size and write-back mode it used to\r
   🪵 Server log, so you can tell afterwards what actually ran.\r
\r
Each step shows how many images it still has to work on and how many it has\r
already handled, so you can see where the funnel stands. **Your source files are\r
never modified** — a cleaned image is a copy the app keeps beside the bank's\r
thumbnails. That copy is what the grid shows, and what **⬆ Promote** sends to\r
the dataset, so a cleaned bank produces a clean dataset. **↩ Undo cleaning**\r
just deletes those copies and flags the images again, and **👁 Before / after**\r
flips a sample between the cleaned version and your untouched original.\r
\r
If a bank was scanned by an older version, its flagged images carry no recorded\r
mark position; the panel says so and one more **🚩 Find watermarks** run makes\r
them cleanable.\r
\r
### The 🚩 launch window: sample, threshold, and the result in place\r
\r
**🚩 Find watermarks opens the same kind of window as 🔤 Find text now, on\r
both surfaces** — the dataset button used to fire straight from the click.\r
*Try on a sample first* judges only the first N images of the scope\r
(deterministic — a re-run re-judges the same ones), so on a huge bank you can\r
check the flags before paying for the whole scan. When the dedicated detector\r
is installed, the *Detector threshold* slider edits the stored score an image\r
needs to be flagged — lower flags fainter marks at the cost of false flags —\r
one value, both surfaces (the vision route carries no score, and the window\r
says so instead of showing a dead slider). And the flagged pages appear below\r
the dials with their boxes drawn on them, filling in live while the scan\r
runs. The strip shows the **watermark-family** pages; pages flagged by 🔤\r
Find text live in that pass's own window — the same page-level split **What\r
to clean** repaints by.\r
\r
### Who decided an image is watermarked\r
\r
**🚩 Find watermarks** can run two ways, and the panel says which one produced\r
the verdicts you are looking at ("Judged 1 240 by the detector, 300 by the vision\r
model") and which one a new run would use.\r
\r
- **The vision model** — the way that has always worked. It asks the local vision\r
  model, in words, whether the picture carries a mark, once per image. About\r
  1.7 seconds each, so about fifteen hours on a 30 000-image bank.\r
- **The watermark detector** — an optional extra (Setup ▸ Quality tools). A small\r
  classifier scores each image in about **0.14 second**, and a second model marks\r
  where the logo sits so the two cleaning steps still have a box to work on. It\r
  needs no Ollama at all.\r
\r
Install nothing and nothing changes. Install the extra and it takes over on its\r
own; there is no switch to flip. What it costs is ~0.9 GB of weights, downloaded\r
once into the same Python the **✨ Score** pass already uses.\r
\r
**How good is it, measured.** On 110 images pulled from a real bank and labelled\r
by eye — half of them hard on purpose: faint corner logos, semi-transparent\r
handles across the subject, an \`OnlyFans.com/…\` line barely a few pixels tall, and\r
clean photos containing legitimate signage — the detector at its default setting\r
flagged **none of the 55 clean images** and **54 of the 55 marked ones**. The\r
vision model, on the exact same 110, flagged one clean image and missed one marked\r
one. So the detector is not a downgrade in judgement; the gain you actually buy is\r
the ten-fold speed-up. Neither is a verdict: both are a review flag, and both leave\r
your source files untouched.\r
\r
The one image the detector missed was a \`MET-ART.com\` line in a bottom corner\r
scoring 0.929, just under the 0.94 cut — and the highest-scoring clean image sat\r
at 0.939. The two overlap by about a hundredth, which is why the cut is a\r
**setting** (Settings ▸ Captioning & quality ▸ *Watermark detector sensitivity*)\r
and not a constant.\r
\r
Images flagged **without** a position — the detector was sure there is a mark but\r
could not place it — stay flagged and are counted separately in the pass's report.\r
Draw a zone on them with **🚩 Edit mask** below, or leave them as a filter.\r
\r
## Erase burned-in text — bubbles, subtitles, captions\r
\r
A comic page carries its dialogue, a screencap its subtitle, a meme its\r
caption — and a LoRA trained on them learns the lettering along with the\r
subject. **🔤 Find text** reads that text and feeds the exact same cleaning\r
funnel as the watermarks: every block of text becomes a zone in the image's\r
mask, the image is flagged, and **🧽 Inpaint** repaints the zones. One funnel,\r
one ↩ Undo, one mask editor — a text zone behaves exactly like a zone you drew\r
by hand. **✂ Auto-crop never touches them**, on purpose: cropping a speech\r
bubble out of the middle of a page is not a thing.\r
\r
The reading is done by the same OCR engine as the Video bank's **🔳 Safe\r
zone** pass (one Setup install serves both — *Burned-in text*, a small\r
Apache-2.0 package that works offline). It runs on the **CPU only**, never the\r
GPU, so it can scan a bank while a training run owns the card. Regular\r
lettering is found whatever the script — Latin, Korean, Japanese, Chinese\r
dialogue, subtitles and captions are all boxes to it. **Heavily stylised\r
lettering can escape it**: a calligraphic sound-effect with thick outlines is\r
drawn more than written, and the detector can miss it entirely (measured on a\r
real page — no threshold recovers it). Those get the hand mask in **🚩 Edit\r
mask**, like any zone the machine missed.\r
\r
**How the repaint treats these zones.** A text zone is not handed to the\r
repaint model as a rectangle any more — that is what used to eat balloon\r
outlines. The clean now runs an outline-safe filler first: every letter is a\r
small closed ink shape *inside* the zone, so anything drawn **across** the\r
zone's edge (the balloon outline, the art) is preserved by construction; the\r
letters are then erased with the bubble's own background colour —\r
including the faint JPEG haze around them — or rebuilt by a local\r
inpaint when the background is graded. Only lettering sitting on busy art\r
still goes to the repaint model, and it gets letter-sized boxes, never the\r
whole rectangle. Pages cleaned before this shipped can be upgraded:\r
**↩ Undo cleaning**, then Clean again.\r
\r
What it does *not* do, said plainly:\r
\r
- it reads **positions, not words** — no transcript of your images is stored\r
  anywhere, the boxes are all that is kept;\r
- the mask holds at most **32 zones per image**; a text-heavy page that\r
  produces more keeps the 32 biggest blocks and the pass's report says how\r
  many were left out (draw those in **🚩 Edit mask** if they matter);\r
- images you **dismissed** stay dismissed — this pass never re-flags a row you\r
  already ruled on, exactly like a watermark re-scan;\r
- a **🚩 Find watermarks** run afterwards will not undo it: text zones survive\r
  the scan, and a watermark box found on the same image joins them.\r
\r
**Try it on a sample before paying for the whole bank.** The launch window\r
carries two dials. *Try on a sample first* reads only the first N images of\r
the scope (deterministic — a re-read hits the same pages), so on a 9 000-page\r
bank you can judge the result on twenty before committing to the rest.\r
*Sensitivity* is the OCR confidence a line needs to become a zone — lower\r
catches fainter or more stylised lettering at the cost of false zones. It is\r
stored (one value, both surfaces), and the zones are always yours to edit\r
afterwards in **🚩 Edit mask**.\r
\r
**The result shows up in the same window.** Launching does not close it: the\r
flagged pages appear below the dials with every zone drawn on them, filling\r
in live while the scan runs — on both surfaces (the strip shows the first\r
pages and says how many are flagged in total, and each tile opens the\r
full-size page).\r
Judge the zones, adjust the two dials, re-run — all without leaving the\r
window; a zone that landed wrong is fixed by hand in **▶ Review** /\r
**🚩 Edit mask** as before. Close it whenever you are done looking.\r
\r
**Clean text and watermarks separately.** Once Find text has flagged\r
something, the repaint level grows a **What to clean** switch — *Both*,\r
*🔤 Text*, *🚩 Marks* — next to the LaMa/Klein engine toggle (the bank's\r
Watermarks panel and the dataset's Clean row both carry it, and the Clean\r
button's count follows the choice). The split is **by page**: a page carrying\r
both a watermark and text counts as text and is repainted whole — its zones\r
live in one mask, so one page is never split between two runs. With no\r
text-flagged page the switch stays hidden, because all three choices would\r
mean the same thing.\r
\r
It works on both surfaces, at full parity — a bank's Watermarks panel\r
carries the **🔤 Find text** card next to 🚩 Find, and a dataset's curation\r
row carries the same button next to its watermark scan. Both open the same\r
launch window: the sample dial, the Sensitivity slider (one stored value,\r
whichever side you move it from), the measured count of what the run will\r
actually read, and the flagged-pages strip.\r
\r
## Fix a watermark mask — or mark one the scan missed\r
\r
The detector draws **one** box, and it is a guess: it can miss a second logo,\r
swallow half the face, or land beside the mark. Open **▶ Review**, walk to the\r
image and press **🚩 Edit mask** (shortcut \`M\`) — the same zone editor the\r
datasets use, on the bank image, right there.\r
\r
It also opens on an image the scan flagged **nothing** on, where the button reads\r
**🚩 Mark a watermark** instead. This is the answer to a miss: the detector is a\r
classifier, and a mark tiled across a whole stock photo can score under any\r
sensitivity you set. **The zones you draw become the flag**, so the cleaning\r
steps below can act on an image the scan cleared. It works the same way in a\r
dataset, from the image viewer.\r
\r
Drawing on an image you had **dismissed** as a false positive takes that ruling\r
back. The one image that refuses is one already **cleaned** — its pixels have\r
been replaced, so a zone drawn now would describe a picture that no longer\r
exists; use **↩ Undo cleaning** first.\r
\r
- **+ Add zone**, then drag on the photo to draw a rectangle over the mark. Up\r
  to 32 zones; drag a zone to move it, its corners to resize.\r
- **Delete zone** removes the selected one, **Reset to detected** throws your\r
  zones away and puts the detector's box back.\r
- Every edit saves as you draw. If a save fails it says so and offers a retry —\r
  the zones on screen are never silently unsaved.\r
\r
What the two cleaning steps then do with your mask:\r
\r
- **🧽 Inpaint acts on the zones you drew** — all of them, including a zone\r
  sitting on the subject, which is precisely what a hand mask is for. **On\r
  LaMa** they are exactly what gets repainted, and nothing else is touched. **On\r
  Klein** they are erased from the photo first and then the whole picture is\r
  re-rendered, so your zones decide what is guaranteed to go, while the pass also\r
  clears marks you did not draw — and everything else is re-rendered with them.\r
  Drawing zones therefore buys precision on LaMa, and on Klein it buys certainty\r
  about the marks you pointed at.\r
- **✂ Auto-crop skips a hand-masked image.** A crop can only cut one border\r
  band; it cannot express several zones or a mark on the subject, so cropping\r
  the old box would remove pixels you did not point at.\r
- **An empty mask cleans nothing.** Delete every zone and you have said "there\r
  is nothing to repaint here": neither step touches that image, and the panel\r
  says how many are in that state instead of leaving them looking unhandled.\r
\r
A flagged image an older scan left *without* a box becomes cleanable as soon as\r
you draw the zones yourself — that drawing is the missing information. And as\r
everywhere else in a bank, **your own file is never modified**: cleaning writes\r
a separate copy. A rotated image is shown unrotated here, because the whole\r
watermark lane works on your original file, which the ↻ turn never changed.\r
\r
## Reject every flagged image at once\r
\r
In a dataset, **🧽 Find watermarks** flags the kept images that carry an overlaid\r
mark. The recommended way through the pile is **🔍 Review flagged**, one image at\r
a time — the detector is a review flag, not a verdict, and it *does* flag clean\r
images sometimes. When you would rather drop the whole pile and move on,\r
**✕ Reject all flagged (N)** does exactly that.\r
\r
Four things worth knowing before you click it:\r
\r
- **The number is the number.** \`N\` is what the button will really reject, not\r
  how many are flagged. Small-image rescue pairs are excluded (the server refuses\r
  a batch containing one, so including them would reject *nothing*) and failed\r
  rows are excluded (the server skips them). If the two differ, the row says so\r
  in plain text rather than showing you the bigger figure.\r
- **Nothing is deleted.** Rejected images stay on disk and simply leave the\r
  training set. To bring any of them back: **Show ▸ Rejected** in the grid,\r
  select, then **✓ Keep**.\r
- **It clears the watermark flags.** That is the one thing rejecting destroys:\r
  after the click, 🔍 Review flagged is empty and nothing records which images\r
  had been flagged. Re-run 🧽 Find watermarks to flag them again.\r
- **Stop is available while a scan runs.** The ⏹ Stop button in the progress\r
  banner ends the scan at the next image; everything already judged is kept, and\r
  running 🧽 Find watermarks again finishes the rest.\r
\r
Which engine does the flagging is a setting — **Settings ▸ Captioning & quality ▸\r
Watermark detection** — and it applies to datasets and banks alike. *Auto* uses\r
the optional watermark detector when it is installed and the vision model\r
otherwise, which is what the app has always done. Pin *Watermark detector*\r
without the extra installed and the scan still runs, on the vision model, and\r
says so with the link to install it. Only the detector can flag an image\r
**without a position**; those are counted apart, 🧽 Clean leaves them alone, and\r
you can draw the zone in 🔍 Review flagged. Images you dismissed as false\r
positives are skipped by every later scan — **⟲ Rescan incl. dismissed** is the\r
only way to have them judged again, which is what you want after changing engine.\r
\r
## A bank and a dataset never share files\r
\r
A dataset and an image bank can hand images to each other in both directions,\r
and both directions **copy**. That is not an implementation detail — it is the\r
rule the whole flow rests on:\r
\r
The files generated for **ai-toolkit are not LDS's dataset registry**. At launch,\r
LDS freezes a disposable training export (kept images, captions and a freshly\r
generated job config) from its own Dataset rows. Bank/Dataset identity, analysis\r
history and comparisons stay in LDS's database plus its SHA-bound snapshot/cache\r
sidecars; they are not reconstructed from an old ai-toolkit config file.\r
\r
- **Bank → dataset** (**⬆ Promote…**) writes new files into the dataset.\r
- **Dataset → bank** (**🗃 Import to bank**, on the dataset) copies the dataset's\r
  kept images into a folder of the bank's own. Both choices retain the\r
  Dataset-owned captions, keep/reject curation, framing, watermark and\r
  provenance. Its dialog defaults to **Reuse compatible final-file analysis**;\r
  **Start fresh analysis** skips only reuse of prior analysis, not that metadata.\r
  The AI **Face**, **Score** and **SigLIP 2 semantic** results are not reused after\r
  normalization or another transformation because they are no longer proved.\r
\r
Neither ever *points* at the other's files. The reason is that the two containers\r
have opposite contracts. A dataset **owns** its images; a bank merely **points**\r
at a live folder it does not own — which is exactly why 🗑 **Delete rejected** is\r
allowed to remove files from it. Put a bank on a dataset's folder and that button\r
stops deleting your rejects and starts deleting the dataset's training images.\r
\r
So the app refuses it. If you paste a dataset's image folder into **➕ Create\r
bank** — or into **📦 Move folder…** for an existing bank — you get a refusal\r
that names the dataset and points you at **🗃 Import to bank** instead. The check\r
looks through the disguises: a subfolder of the dataset, the folder *containing*\r
all datasets, a different letter case, forward slashes instead of backslashes,\r
and symlinks or Windows junctions that resolve to the same place.\r
\r
**If you already have such a bank** (it was possible before this check existed),\r
nothing is repaired or deleted behind your back. Opening it shows a red banner\r
naming the dataset, and 🗑 Delete rejected is refused on that bank — everything\r
else keeps working, so you can finish triaging. When you are ready, either\r
**📦 Move folder…** to point the bank at a folder of its own, or remove the bank\r
(removing a bank never touches files).\r
\r
The dataset's own folder is shown at the top of the dataset, with a **⧉ Copy**\r
button, so you never have to go hunting for it in a file manager — which is how\r
this trap was found in the first place.\r
\r
## Move a bank folder to another disk\r
\r
A bank points at a folder *in place*, but nothing it computes lives in that\r
folder: the quality scores, duplicate groups, face clusters, captions and every\r
keep/reject decision are stored against the image row, and each row remembers\r
its file *relative* to the bank's folder. So moving a 30 000-image bank to\r
another drive costs nothing — you just have to tell the app where it went.\r
\r
You can do this in either order. **📦 Move folder…** sits in the bank's header\r
next to its path (and **📦** on the bank's card in the list), so you can open it\r
before touching anything to see what the app will ask for; it also appears inside\r
the warning shown once the app notices the folder is gone, if you moved first.\r
Paste or browse to the new folder\r
and press **🔍 Check this folder**. Nothing is written yet: the app walks the\r
candidate folder and tells you how many of *this bank's* images are in there and\r
how many are not. Paste it however you like — Windows' *Copy as path* wraps the\r
path in quotes, and a trailing \`\\\` or forward slashes are equally fine; the field\r
then shows the folder the app actually resolved, so what you confirm is what it\r
will use.\r
\r
- **All of them found** → confirm, and the bank is repointed with every score\r
  and decision intact.\r
- **Some found, some missing** → you can still confirm. Nothing is deleted:\r
  rows whose file didn't come along keep their analysis and simply read as\r
  missing until the file comes back.\r
- **None found** → refused. That folder is a *different* folder, not a moved\r
  one — the usual cause is picking the parent of the folder you moved.\r
\r
The app never deletes a row on its own, and an analysis pass run while the files\r
are away no longer degrades them either: a file that is *absent* is not a file\r
that is *broken*, so the pass stops and tells you the folder appears to have\r
moved instead of marking thousands of images unusable.\r
\r
## Make Score use a GPU Python you already have\r
\r
Open a bank, then **⚙ Passes → Manage Score Python…**. The button stays available\r
when packages are missing, the interpreter uses the CPU, or CUDA is detected.\r
Changing Python is disabled while a pass is active.\r
\r
The **✨ Score** pass (aesthetic · NSFW · style) normally uses the dedicated\r
environment prepared by Setup. It carries **CPU-only PyTorch** to keep the first\r
install small. You can select another Python that already has the required\r
packages, such as a ComfyUI, ai-toolkit or conda environment. An environment that\r
works for another app can still fail when running Score's calculations.\r
\r
The dialog shows **Python used for Score** and the **Managed environment** as\r
separate paths. Check the first one when diagnosing an error: that is the\r
interpreter Score actually uses, including any fallback from an empty setting.\r
\r
Discovery checks the interpreters the app knows about, package by package:\r
\r
- **CUDA detected · calculation not tested** — the required modules import and\r
  PyTorch reports CUDA availability. This does not prove that cuDNN, attention\r
  or a model calculation works.\r
- **Missing packages** — a required import or class is unavailable. Score needs\r
  \`torch\`, \`open_clip\`, \`transformers\`, \`timm\`, \`numpy\` and Pillow. The row names\r
  the missing dependency and cannot be selected until it passes discovery.\r
- **CPU only** — the required imports are present, but CUDA is not available in\r
  that interpreter. A CPU calculation has not been verified by discovery either.\r
- **No answer** — the interpreter could not be checked, for example because its\r
  environment moved or did not respond.\r
\r
**Test calculation** is a separate button on each usable interpreter. It runs a\r
small convolution and attention calculation on the detected device and reports\r
its result separately from discovery. It downloads no models and starts no Bank\r
pass or training. A failure reports a bounded diagnostic; if another task is\r
using the runtime, the check can be deferred. A passed check verifies those small\r
operations, not every model or a complete scoring pass. Opening the dialog,\r
checking imports or selecting a Python never starts this calculation automatically.\r
\r
**Setup → Quality tools → Bank scoring → Reinstall** repairs the managed\r
environment even when Score uses an external Python. It preserves that external\r
selection and never installs into it. After a repair, click **↻ Check again** in\r
the picker, then **Use managed environment** if you want Score to use the\r
repaired environment. You do not need to clear the Python setting first.\r
\r
**Back to the app default** clears the explicit selection. For Score, an empty\r
\`bank_scoring.python\` falls back to the Python running the app; it does not\r
explicitly select the managed environment. Use the dedicated managed button for\r
that choice.\r
\r
**The app never installs packages into an external environment.** When an\r
external Python is missing a package, the dialog shows the command you can run\r
yourself. Afterwards, use **↻ Check again** to refresh discovery. Diagnostic\r
results are cleared when discovery refreshes so an old result does not describe\r
a repaired or changed environment.\r
\r
**Not listed?** Enter an interpreter or its environment folder, then click\r
**Check it**. Venvs, conda/miniconda environments, portable Python bundles and\r
paths on other disks are supported, including spaces, accents and Windows\r
“Copy as path” quotes. Checking a path adds it to the list; it does not select it.\r
\r
**No NVIDIA card?** CPU interpreters can still be selected to reuse packages\r
already installed. The dialog does not suggest a CUDA speed-up in that case.\r
\r
## Build the SigLIP 2 index on a GPU Python you already have\r
\r
Open **Bank → ⚙ Passes → Semantic engine → Manage SigLIP 2 Python…**. This\r
management action stays visible independently of CUDA detection, installed\r
packages and the selected semantic engine. During a pass or semantic operation,\r
it remains visible but disabled.\r
\r
The dialog has the same effective-path display, **Use managed environment**\r
choice and explicit **Test calculation** as Score. CUDA detection alone does not\r
verify the runtime, and the small calculation does not build or verify a Bank's\r
semantic index. Building that index remains a separate action.\r
\r
**The dependency list is SigLIP 2's, not Score's.** It checks PyTorch, NumPy,\r
Pillow and a Transformers build carrying \`Siglip2Model\`. It does not require\r
\`open_clip\` or \`timm\`. An interpreter missing a required import or class is\r
refused for selection, with the missing dependency named.\r
\r
**Borrowing an interpreter downloads nothing.** The pinned SigLIP 2 checkpoint\r
lives in the app's data folder, not inside the interpreter. Selecting a different\r
Python does not move or duplicate those weights.\r
\r
**Setup → Quality tools → SigLIP 2 → Reinstall** repairs the managed Bank\r
environment and preserves an existing external SigLIP 2 selection. Afterwards,\r
refresh discovery and choose **Use managed environment** explicitly to run the\r
index there. Repairing that environment does not change Score's Python selection.\r
\r
**Back to the app default** clears \`bank_semantic.python\`, which then inherits\r
\`bank_scoring.python\` or the app Python. That inherited Python can be external;\r
clearing the setting is not the same as choosing the managed environment. Score\r
and SigLIP 2 have separate explicit settings, but this fallback links them while\r
the SigLIP 2 setting is empty.\r
\r
## Run the watermark detector on a GPU Python you already have\r
\r
The **🚩 Find** scan is the third pass with the same story. Installing the\r
watermark detector (Setup ▸ Quality tools) builds it a small environment with\r
**CPU-only PyTorch** — the same deliberate default as Score — and *pins* that\r
environment as the detector's interpreter. On a machine with a card the scan\r
therefore ran on the CPU, silently, however good the GPU sitting idle next to\r
it was.\r
\r
Two things changed:\r
\r
- **The Bank's 🚩 Watermarks panel now says it.** When the fast detector is\r
  installed but its Python cannot reach CUDA on a machine that has a card, an\r
  amber note names the situation and offers **⚡ Use a GPU Python I already\r
  have**, opening the shared interpreter picker. The pass summary also\r
  reports which device the scan *actually* ran on — "(detector on GPU, …)" or\r
  "(detector on CPU, …)" — read back from the scan itself, not from a guess.\r
- **The picker speaks the detector's own dependency list.** It never imports\r
  \`open_clip\`, \`timm\` or even NumPy, so the ComfyUI interpreter Score refuses\r
  is usually perfect here. What it *does* need is a **Transformers carrying\r
  both halves of the cascade** — the SigLIP classifier and the Grounding-DINO\r
  locator (4.40 or newer). Both classes are really looked for, not assumed\r
  from the package name, and an interpreter missing either is refused with the\r
  exact repair command.\r
\r
**Borrowing an interpreter downloads nothing.** The detector's pinned weights\r
live under the app's models folder, not inside the interpreter. And as\r
everywhere in this dialog family, nothing is ever installed into an\r
environment the app did not build — **Back to the app default** reverts the\r
choice at any time, after which the scan falls back to Score's interpreter and\r
then the app's own, exactly as before.\r
\r
Each pass has its own explicit interpreter setting. Clearing a setting with\r
**Back to the app default** restores its documented fallback; SigLIP 2 and the\r
watermark detector can therefore inherit Score’s interpreter. Use **Use managed\r
environment** to select the app-managed Python explicitly.\r
\r
## Stopping Score, and what a relaunch costs\r
\r
**✨ Score** always covers the whole bank — but it only *computes* what it does\r
not already have. Every image it scores is written to a cache next to the bank\r
(the CLIP embedding plus the aesthetic and NSFW numbers), and a relaunch reads\r
that cache and pays only for the rest. On a bank that is fully scored, the pass\r
does not even load the model: it goes straight to the grouping.\r
\r
So **Stop is safe**, and it is now safe in the database too. When you stop a run,\r
the scores it had already computed are written to your images before the pass\r
ends — that work was paid for, and it used to reach the cache and never reach a\r
single row. The line at the end of the pass says exactly what happened: how many\r
images were scored, how many remain, and how many were reused instead of\r
recomputed.\r
\r
One thing does *not* survive a stop: the **🎨 style groups**. Those ids are not a\r
per-image measurement, they are a single numbering of the whole bank, computed\r
from every embedding at once and renumbered on each pass. Half of one is not\r
partial progress — it would put a new group 1 next to an old group 1 and mix two\r
unrelated styles under the same chip. So a stopped pass leaves the previous\r
grouping alone and says so. Relaunch and it finishes: the scoring part is already\r
cached, and only the grouping is left. That grouping is the slow tail of the pass\r
— about **8 seconds over 5 000 images and 3 minutes over 23 000** — so on a big\r
bank it is worth letting it finish.\r
\r
**Rescore all** is the last line of ✨ Score's launch window, unticked. It is the\r
opposite intent: throw the cache away and recompute everything, for a bank you\r
scored with a different setup or whose results you no longer trust. It costs a\r
full pass, which is why it is a deliberate tick and never a default — ✨ Score\r
itself has always meant "cover the whole bank", and it still does.\r
\r
One more thing a relaunch fixes on its own: if the aesthetic head or the NSFW\r
model could not be downloaded during an earlier run, the images scored in that\r
window carry a hole. They are picked up again the next time you run Score, once\r
the missing piece is available — an image is never left permanently half-scored\r
because a download failed once.\r
\r
## Tips that save runs\r
\r
- Trust the composition meter over your instinct — a set that "looks varied"\r
  is usually still face-heavy.\r
- Fix every leak the badge reports before training; one "a woman with long\r
  blonde hair" caption quietly competes with your trigger unless Hair is set\r
  to Describe in Captions ⚙️ Options.\r
- Don't chase steps. Train the auto count, then let the Test Studio find the\r
  *earliest* checkpoint that nails the identity — it keeps the most prompt\r
  flexibility.\r
- The next chapter — **Building a good dataset** — explains *why* behind every\r
  rule above. Read it once before your first serious run.\r
`;export{e as default};
