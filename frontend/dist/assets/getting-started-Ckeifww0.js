const e=`# Getting started

LoRA Dataset Studio turns one reference photo into a trained, ranked LoRA —
curation, captioning, face-scoring and training behind a single browser tab, on
your own machine. The useful part of LoRA training isn't the training; it's
building a clean, balanced, well-captioned image set. This app puts that whole
pipeline behind one UI.

> **In a hurry?** Launch the app, let the **Setup** wizard scan your machine,
> and create your first dataset from your own photos — no API key, no GPU, no
> external tool required for that first step.

---

## Two ways to run it

| | API-only | Full local |
|---|---|---|
| **What works** | Create datasets, generate via Gemini/ChatGPT, curate, caption via API, export ZIP | Everything — plus local (Klein) generation, JoyCaption, face scoring, masks, training, Test Studio |
| **Needs** | Python 3.11–3.12, an API key | ComfyUI and/or ai-toolkit + an NVIDIA GPU (12 GB+ for local generation) |
| **Good for** | Laptops, first try, cloud training | The full pipeline on a training rig |

You can start API-only and add the local tools later — features light up
automatically when their tool is detected.

The full local column also runs on a rented GPU, with nothing heavy installed on
your computer: see **LDS Cloud** below.

## First launch

**Windows (one command):** download \`LoRA-Dataset-Studio-windows.zip\` from the
[latest release](https://github.com/perfectgf/lora-dataset-studio/releases/latest),
extract it, then double-click \`start.bat\`. Releases contain an archive/source, not
a prebuilt executable launcher. \`start.bat\` finds or downloads a compatible Python
(3.11–3.12), creates \`.venv\`, installs the requirements, and opens the app at
\`http://127.0.0.1:5050/\`.

**Linux and macOS (one command):** clone the repository, then run \`./start.sh\`
in its folder. It uses a Python 3.11 or newer from your PATH, creates \`.venv\`,
installs the requirements and starts the app at \`http://127.0.0.1:5050/\`
([details](installation.md#linux-and-macos)).

**Any OS (manual venv):**

\`\`\`
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -r backend/requirements.txt
python backend/run.py
\`\`\`

**Pinokio (one click, any OS):** in [Pinokio](https://pinokio.computer), use
**Discover → Download from URL** with
\`https://github.com/perfectgf/lora-dataset-studio.git\`, then **Install** and
**Start**. Pinokio creates the environment (\`env/\`), installs the core
requirements and opens Studio on the port it really bound. Two things to know:
the optional tools are still connected from **Setup**, and updates go through
Pinokio's **Update** tab — it runs the same \`git pull --ff-only\` as the in-app
updater. You do not have to remember that last part: the app recognises a
Pinokio launch and its Updates card shows *Stop → Update → Start* (with how many
commits behind you are) instead of the **Update & restart** button, which would
relaunch the server in a window Pinokio no longer tracks.

**Docker (API-only):** \`cp .env.example .env\`, then \`docker compose up --build\`.

**Docker (GPU, with ComfyUI inside):** \`cp .env.example .env\`, then
\`mkdir -p run basedir data-docker-gpu bank-images\` — create those yourself, or Docker creates
them as \`root\` and the app cannot write to them — then
\`docker compose -f docker-compose.gpu.yml up --build\`. Needs an NVIDIA GPU and the
NVIDIA Container Toolkit; this is the only Docker option that can do Klein/Z-Image
generation and the Test Studio.

The CUDA 12.x compatibility minimum is driver **525.60.13 on Linux** or **528.33
on Windows/WSL**; for the default CUDA 12.9 image, use at least **575.51.03 on
Linux** or **576.02 on Windows**. The optional CUDA 13 image needs **R580+**.
If you reuse an existing ComfyUI tree, \`LDS_COMFY_BASEDIR\` must name the parent
that directly contains \`models/\`, \`input/\`, \`output/\` and \`custom_nodes/\`, not
the \`models/\` folder itself. Compose actively defaults DNS to \`1.1.1.1\`; set
\`LDS_DNS\` to your router or Pi-hole when internal hostnames matter.

Both ports are published on the host and remain reachable from the LAN. A
Settings restart is handled by the container supervisor and keeps the fixed
container bind. To update this Docker flavour, update and rebuild the image rather
than trying to replace \`/app\` in place:

\`\`\`
git pull
docker compose -f docker-compose.gpu.yml up -d --build
\`\`\`

If \`/data\` or existing contents beneath it are not writable, \`LDS_FORCE_CHOWN=true\`
is the last resort: it recursively changes ownership only for the \`LDS_DATA\` mount,
never the ComfyUI or bank mounts.

See [Installation](installation.md) for all launchers, updates and external tools,
and [Requirements](requirements.md) for hardware and dependencies.

## What is running on your machine {#architecture}

A full-local install is **three separate programs**, in **two folders**, on
**two ports**, with **two Python environments**. Nothing in the app used to say
so, and the cost of guessing is real: a user spent hours patching ai-toolkit's
own web UI — a component this app never talks to — while the actual problem was
one line of \`config.json\` (reported by strouder, GitHub #19).

| Component | Where | What it does | Port |
|---|---|---|---|
| **LoRA Dataset Studio** (Flask) | the folder you extracted, **its own \`.venv\`** | The UI you are reading this in. Curation, captioning, and the thing that **starts and stops training**. | **5050** |
| **ai-toolkit** (\`run.py\`) | the folder you point at in Settings, **its own venv — the one with \`torch\`** | The training **engine**. It is run as a command-line process; it has no UI of its own. | — |
| ai-toolkit's Next.js UI (\`ui/\`) | inside the ai-toolkit folder | An **unrelated** web interface that ships with ai-toolkit. This app never launches it, never reads it, and never writes to it. | 8675 |

Two consequences worth remembering:

- **The Studio reads \`config.json\` and drives training.** That file belongs to
  this app (it sits in its data folder, and every key in it has a field in
  **Settings**). Editing anything inside ai-toolkit's \`ui/\` folder changes
  nothing here — if you ever find yourself editing \`ui/dist/…\`, you are in the
  wrong project.
- **The two Python environments are not interchangeable.** The Studio's \`.venv\`
  runs the web app; ai-toolkit's venv is the one that must have \`torch\` and the
  training dependencies. Settings ▸ Local tools ▸ **Python interpreter** is how
  you tell the app which interpreter is ai-toolkit's — and its **Test** button
  now checks that the interpreter can really \`import torch\`, not just that the
  file exists.

There is no process stacking to worry about on our side: the Studio is a single
Flask process, and starting a second one on the same port fails loudly instead
of running invisibly alongside the first.

### Supported Python versions {#python-versions}

- **LoRA Dataset Studio: Python 3.11 – 3.12.** \`start.bat\` finds or downloads
  one for you; the core needs 3.11 or newer (Pillow 13), and the optional ML
  extras (insightface, onnxruntime, \`numpy<2\`) publish no wheels after 3.12.
  An installation still on Python 3.10 stops with a message after updating:
  running \`start.bat\` again rebuilds \`.venv\` on 3.12 and keeps your data
  (\`./start.sh\` does the same on a Python 3.11 or newer from your PATH).
- **ai-toolkit: Python 3.11 is the safe choice.** On **3.13** its pinned
  \`scipy==1.12.0\` has no wheel, pip falls back to building from source and dies
  on a missing Fortran compiler (measured and reported by strouder, GitHub #19).
  On Windows, install **3.11.9** — it is the last 3.11 with a binary installer;
  later 3.11.x are source-only security releases.
- **Or hand that whole job to ai-toolkit.** Run \`python -m manager install\` from
  the ai-toolkit folder and its own installer provisions a Python it supports,
  reads your NVIDIA driver, installs the CUDA build of PyTorch that matches it
  and creates the venv next to \`run.py\` — all inside that folder, nothing
  system-wide. The Studio then detects that interpreter on its own. This is the
  step worth not improvising: a plain \`pip install torch\` on Windows installs a
  **CPU-only** wheel, ai-toolkit trains on the CPU without a word, and the run
  looks alive for hundreds of hours (see [The card never fills at all: the run
  is on the CPU](troubleshooting.md#the-card-never-fills-at-all-the-run-is-on-the-cpu)).
  Use the \`install\` subcommand rather than \`run_windows.bat\`, which finishes by
  starting ai-toolkit's own web UI — the one this app never talks to.
- The two do **not** have to match. They are separate environments on purpose.

### If Hugging Face downloads fail {#hf-downloads}

If a base-model download dies with something that reads like a network error,
check whether \`HF_HUB_ENABLE_HF_TRANSFER=1\` is set in your environment. That
turns on an optional fast-download accelerator which needs the \`hf_xet\` (or
\`hf_transfer\`) package installed **in the environment doing the downloading**;
without it, transfers abort with a misleading message. This app never sets that
variable — it comes from your shell, ai-toolkit's \`.env\`, or a ComfyUI launcher.
Either fix works: set \`HF_HUB_ENABLE_HF_TRANSFER=0\`, or \`pip install hf_xet\`.
The training failure panel now recognises this case and says so.
*(Reported by bobba84, GitHub #18.)*

## The Setup wizard

On first launch, Setup first asks **Where will LDS run?** **On this computer**
continues with the goals below: you choose which local tools to install. To generate
images locally, install ComfyUI first, then give Setup its folder. **In the cloud** opens **LDS Cloud**, described
in the next section.

On this computer, **Open LDS** opens the dataset workspace. You can create a
dataset, import your images, edit captions and export it without installing a
plugin or downloading a model. Completing this step saves the setup state so
later visits return to the application.

Choose an optional goal when you need more: captioning prepares the shared
vision tools; local generation prepares ComfyUI and its selected models;
**Plugins** opens one list for browsing and managing plugins, with **All**,
**Installed** and **Updates** filters. Nothing is downloaded by choosing a goal
or visiting a plugin page.

To install several plugins, tick them in **Plugins**, choose **Review
selected**, and confirm the shared plan. All selected packages are checked before
any changes are staged; one LDS restart applies the whole selection.

To update installed plugins, choose **Update all** and review the available
updates together. **Update all and restart** downloads and verifies the complete
selection, prepares one transaction and restarts LDS once. The page reloads when
the new server is ready. Disabled plugins stay disabled; connected private
catalogs keep their own signature checks. If your launcher requires a manual
restart, LDS shows its restart instructions after preparing the updates. Active
local work can postpone the restart; the prepared updates remain available to
apply when it finishes. A retained cloud pod does not block a restart that keeps
its plugin enabled.

Each plugin's card offers **Install**, or its controls once installed: open the
plugin, **Settings**, turn it on or off, and update it when available. **More
actions** contains **Remove plugin**. Installed plugins remain listed even if
they are absent from the catalog or the store is offline. **Purchases** remains
a separate tab for your licenses.

For preparation, open **Settings** on the plugin's card. Select the components
you want, then prepare that selection. The server checks the whole plan before
starting and displays progress and any failures. A completed
download means the component is prepared; **Re-check** verifies availability.
New custom nodes may need a ComfyUI restart before they appear.

Shared tools remain available from **Setup**. Their installers use managed
environments and show the prerequisites for each component. Optional tools do
not prevent you from opening the dataset workspace.

If something that worked stops working, the setup notice names it and links to
the relevant check. A tool that was never installed is not a regression, and a
stopped ComfyUI or Ollama can be started only when you need it.

## LDS Cloud: run LDS on a rented GPU

**LDS Cloud** runs the whole studio on one GPU rented from
[vast.ai](https://cloud.vast.ai/?ref_id=683073), and you use it from your
browser: datasets, captioning, the Studio with ComfyUI, and LoRA training on the
same machine. LDS rents the machine with your own vast.ai account, installs
itself on it and opens it for you. This computer needs no GPU, and nothing heavy
is installed on it.

**Start.** Answer **In the cloud** to Setup's first question, or open **LDS
Cloud** from the side menu at any time. The page walks you through five steps,
one at a time:

1. **What you get**: the studio on an RTX 4090 or 5090, what it costs and where
   your work lives. **Get started** moves on.
2. **Your vast.ai account**: **Create my vast.ai account**, then **Add credit**.
3. **Connect LDS to your account**: open **Keys** in the vast.ai console, create
   a key, paste it and press **Connect**. LDS saves it as \`VAST_API_KEY\`, the key
   Cloud training also uses: if you already set it there, this step is done.
4. **Choose your machine**: **Find machines** lists the three best offers of the
   moment (a 24 GB GPU, a reliable host, a fast connection), each with its price
   per hour, disk included, and an estimate for two hours with the first
   downloads. The disk is 150 GB, or what your cloud profile installs plus
   50 GB, up to 400 GB. **Rent this machine**, then **Rent now** confirms the
   price; if it moved since the list, LDS rents up to 5 % above it and asks you
   again beyond that.
5. **Your machine**: the page follows it while it starts and installs LDS, about
   five minutes the first time, then offers **Open LDS Cloud**, **Stop…**,
   **Start again** and **Destroy…**. If it takes more than 25 minutes, the page
   says so and opens the machine's portal, whose logs show what went wrong.

**Cost and billing.** vast.ai bills your own account from prepaid credit, from
$5 by card or crypto; LDS never handles a payment. A machine costs about $0.45
to $0.55 per hour while it runs, plus the data its first session downloads.
**Stop** keeps everything on the machine and costs only its disk, often $1 to
$2 a day; its question gives the price of your machine, and how long a break has
to be for Destroy to cost less. **Destroy** erases the machine and ends every
charge. The page shows the credit you have left and warns you below $2: at zero, vast.ai stops the machine,
then destroys it with its files unless a card is saved in your account. It also
shows the end of the rental, set by the host: past that date the machine does
not start again, and vast.ai can delete it.

**Open the machine.** **Open LDS Cloud** opens the machine's LDS in a new tab,
already signed in, through the secure link the machine publishes: no
certificate warning. That link carries at most about 100 MB in one request, so
for a larger file (a full backup, a dataset or plugin archive, a video) use
**Direct address**: the first time, the browser warns about the machine's own
certificate (choose **Advanced**, then continue to the site). Photos are sent in
smaller batches by themselves. Both links sign you in: do not share them. On
the machine, LDS works as on your own computer: open **Setup** there and install
what you need. A training on Krea 2, FLUX.1-dev or FLUX.2 Klein 9B needs a base
that is gated on Hugging Face: the machine asks LDS on this computer, which reads
it with your Hugging Face token (Settings → API keys) and passes only temporary
links. Until the base is on the machine, starting the training says how far its
download is.

**Move datasets and LoRAs.** **Your datasets and LoRAs**, on the LDS Cloud
page, works in both directions. **Choose datasets** copies datasets of this
computer to your machine, or as soon as you have one. **Show datasets and
LoRAs** lists what you made there, even once the machine is destroyed: **Add to
this LDS** brings a dataset here with its training runs, LoRAs and Test Studio
pictures, **Add to ComfyUI** or **Download** takes one LoRA, and **Open the
saved files** shows everything in folders.

**Your work and your cloud profile.** Your work lives on the machine, and LDS
on this computer saves it here every half hour when something changed: settings
without API keys, datasets, image banks, videos, training runs with their saves,
LoRAs, Test Studio pictures and the data of your plugins. **Destroy…** saves it
once more before erasing the machine, and **Stop…** can do the same; if the
machine does not answer, LDS says so and offers to go on without saving. A model
you merged on the machine or added there by hand is not saved: Destroy says so,
download it first. LDS also records what you
install on the machine: Setup models, plugins, and the models you add from a
Civitai link. **Your cloud profile**, on the LDS Cloud page, lists all of it with
its size and the time it takes to put back: remove what you no longer want, or
add a model from its Civitai link before renting. The offer prices count these
downloads. Once your next machine is ready, LDS prepares it by itself, several
things at once, and shows its progress on the page: your datasets and plugins
first, then it says when to open the machine, and the models and your larger
files arrive while you work. Members plugins come back once Patreon is linked on the
machine; the page names the ones waiting. A stopped machine is not storage: if
someone rents its GPU meanwhile, the page shows **Waiting for its GPU** and it
starts again only once that GPU is free.

**Add a model on the machine.** In the machine's Test Studio, **Add a model**
takes the Civitai link of a LoRA or a checkpoint: a model page, with or without
its version, or a download link. LDS reads Civitai's description of it,
downloads the \`.safetensors\` file into ComfyUI and checks it against the SHA-256
Civitai publishes. A LoRA lands in the folder of its model family, where the
Studio lists it; a LoRA of a family the Studio does not test lands in ComfyUI's
\`loras\` folder, with a note. A checkpoint goes to \`checkpoints\`, or to
\`diffusion_models\` when the file holds only the diffusion model. Weights only:
never a node pack or a workflow.

**Safety.** The key stays on this computer, in LDS's secrets: it is never stored
with the machine, shown again or written to a log. LDS rents one machine per
installation, labels it \`ldscloud-…\`, and stops, starts or destroys only that
machine, by the id it stored. It never touches the other machines of your
account. Renting and destroying always ask you to confirm. Your Civitai key also
stays here: for a Civitai download on the machine, LDS on this computer asks
Civitai for the file's temporary download link, valid for an hour, and passes
only that link to the machine.

**Limits.** Keep LDS running on this computer while you use the machine: it
answers the machine's Civitai downloads, saves your work and prepares a new
machine. One machine per installation: destroy it before renting another.
Offers change quickly, so a machine can be taken between the list and **Rent
now**; LDS then asks you to choose another. A host's network decides how long
the first downloads take. The machine's own LDS does not offer LDS Cloud. The
[vast.ai guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2/docs/guide/vast.md)
has more details and a measured session.

## Around the app

- **Datasets** — the home tab and your **library**: photo tiles of every
  dataset, grouped by model family, with a search box and a badge for each
  family you've already trained. Create one and work it through the guided
  flow (source → curate → caption → train).
- **🏋️ Runs** — every training in one place, cloud *and* local: live progress,
  the settings each launch used, retry a failed run (↻), continue a finished
  one (▶), and download the LoRA (appears once ai-toolkit or a [vast.ai](https://cloud.vast.ai/?ref_id=683073) key is set).
- **Test Studio** — grid-test a trained LoRA across checkpoints and strengths,
  vote, and rank (appears once ComfyUI is reachable).
- **LDS Cloud** — run the whole studio on a rented GPU: rent the machine, open
  it, stop it or destroy it (absent from the LDS of a machine it rented).
- **Guide** — this manual.
- **Setup** — the guided wizard, re-runnable anytime.
- **Settings** — everything the wizard configures, plus server, updates,
  maintenance and the diagnostic report.

Next chapter: **Using the app** — the full walkthrough, dataset type by dataset
type.
`;export{e as default};
