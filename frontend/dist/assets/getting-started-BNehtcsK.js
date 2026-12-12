const e=`# Getting started\r
\r
LoRA Dataset Studio turns one reference photo into a trained, ranked LoRA —\r
curation, captioning, face-scoring and training behind a single browser tab, on\r
your own machine. The useful part of LoRA training isn't the training; it's\r
building a clean, balanced, well-captioned image set. This app puts that whole\r
pipeline behind one UI.\r
\r
> **In a hurry?** Launch the app, let the **Setup** wizard scan your machine,\r
> and create your first dataset from your own photos — no API key, no GPU, no\r
> external tool required for that first step.\r
\r
---\r
\r
## Two ways to run it\r
\r
| | API-only | Full local |\r
|---|---|---|\r
| **What works** | Create datasets, generate via Gemini/ChatGPT, curate, caption via API, export ZIP | Everything — plus local (Klein) generation, JoyCaption, face scoring, masks, training, Test Studio |\r
| **Needs** | Python 3.11–3.12, an API key | ComfyUI and/or ai-toolkit + an NVIDIA GPU (12 GB+ for local generation) |\r
| **Good for** | Laptops, first try, cloud training | The full pipeline on a training rig |\r
\r
You can start API-only and add the local tools later — features light up\r
automatically when their tool is detected.\r
\r
The full local column also runs on a rented GPU, with nothing heavy installed on\r
your computer: see **LDS Cloud** below.\r
\r
## First launch\r
\r
**Windows (one command):** download \`LoRA-Dataset-Studio-windows.zip\` from the\r
[latest release](https://github.com/perfectgf/lora-dataset-studio/releases/latest),\r
extract it, then double-click \`start.bat\`. Releases contain an archive/source, not\r
a prebuilt executable launcher. \`start.bat\` finds or downloads a compatible Python\r
(3.11–3.12), creates \`.venv\`, installs the requirements, and opens the app at\r
\`http://127.0.0.1:5050/\`.\r
\r
**Linux and macOS (one command):** clone the repository, then run \`./start.sh\`\r
in its folder. It uses a Python 3.11 or newer from your PATH, creates \`.venv\`,\r
installs the requirements and starts the app at \`http://127.0.0.1:5050/\`\r
([details](installation.md#linux-and-macos)).\r
\r
**Any OS (manual venv):**\r
\r
\`\`\`\r
python -m venv .venv\r
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate\r
pip install -r backend/requirements.txt\r
python backend/run.py\r
\`\`\`\r
\r
**Pinokio (one click, any OS):** in [Pinokio](https://pinokio.computer), use\r
**Discover → Download from URL** with\r
\`https://github.com/perfectgf/lora-dataset-studio.git\`, then **Install** and\r
**Start**. Pinokio creates the environment (\`env/\`), installs the core\r
requirements and opens Studio on the port it really bound. Two things to know:\r
the optional tools are still connected from **Setup**, and updates go through\r
Pinokio's **Update** tab — it runs the same \`git pull --ff-only\` as the in-app\r
updater. You do not have to remember that last part: the app recognises a\r
Pinokio launch and its Updates card shows *Stop → Update → Start* (with how many\r
commits behind you are) instead of the **Update & restart** button, which would\r
relaunch the server in a window Pinokio no longer tracks.\r
\r
**Docker (API-only):** \`cp .env.example .env\`, then \`docker compose up --build\`.\r
\r
**Docker (GPU, with ComfyUI inside):** \`cp .env.example .env\`, then\r
\`mkdir -p run basedir data-docker-gpu bank-images\` — create those yourself, or Docker creates\r
them as \`root\` and the app cannot write to them — then\r
\`docker compose -f docker-compose.gpu.yml up --build\`. Needs an NVIDIA GPU and the\r
NVIDIA Container Toolkit; this is the only Docker option that can do Klein/Z-Image\r
generation and the Test Studio.\r
\r
The CUDA 12.x compatibility minimum is driver **525.60.13 on Linux** or **528.33\r
on Windows/WSL**; for the default CUDA 12.9 image, use at least **575.51.03 on\r
Linux** or **576.02 on Windows**. The optional CUDA 13 image needs **R580+**.\r
If you reuse an existing ComfyUI tree, \`LDS_COMFY_BASEDIR\` must name the parent\r
that directly contains \`models/\`, \`input/\`, \`output/\` and \`custom_nodes/\`, not\r
the \`models/\` folder itself. Compose actively defaults DNS to \`1.1.1.1\`; set\r
\`LDS_DNS\` to your router or Pi-hole when internal hostnames matter.\r
\r
Both ports are published on the host and remain reachable from the LAN. A\r
Settings restart is handled by the container supervisor and keeps the fixed\r
container bind. To update this Docker flavour, update and rebuild the image rather\r
than trying to replace \`/app\` in place:\r
\r
\`\`\`\r
git pull\r
docker compose -f docker-compose.gpu.yml up -d --build\r
\`\`\`\r
\r
If \`/data\` or existing contents beneath it are not writable, \`LDS_FORCE_CHOWN=true\`\r
is the last resort: it recursively changes ownership only for the \`LDS_DATA\` mount,\r
never the ComfyUI or bank mounts.\r
\r
See [Installation](installation.md) for all launchers, updates and external tools,\r
and [Requirements](requirements.md) for hardware and dependencies.\r
\r
## What is running on your machine {#architecture}\r
\r
A full-local install is **three separate programs**, in **two folders**, on\r
**two ports**, with **two Python environments**. Nothing in the app used to say\r
so, and the cost of guessing is real: a user spent hours patching ai-toolkit's\r
own web UI — a component this app never talks to — while the actual problem was\r
one line of \`config.json\` (reported by strouder, GitHub #19).\r
\r
| Component | Where | What it does | Port |\r
|---|---|---|---|\r
| **LoRA Dataset Studio** (Flask) | the folder you extracted, **its own \`.venv\`** | The UI you are reading this in. Curation, captioning, and the thing that **starts and stops training**. | **5050** |\r
| **ai-toolkit** (\`run.py\`) | the folder you point at in Settings, **its own venv — the one with \`torch\`** | The training **engine**. It is run as a command-line process; it has no UI of its own. | — |\r
| ai-toolkit's Next.js UI (\`ui/\`) | inside the ai-toolkit folder | An **unrelated** web interface that ships with ai-toolkit. This app never launches it, never reads it, and never writes to it. | 8675 |\r
\r
Two consequences worth remembering:\r
\r
- **The Studio reads \`config.json\` and drives training.** That file belongs to\r
  this app (it sits in its data folder, and every key in it has a field in\r
  **Settings**). Editing anything inside ai-toolkit's \`ui/\` folder changes\r
  nothing here — if you ever find yourself editing \`ui/dist/…\`, you are in the\r
  wrong project.\r
- **The two Python environments are not interchangeable.** The Studio's \`.venv\`\r
  runs the web app; ai-toolkit's venv is the one that must have \`torch\` and the\r
  training dependencies. Settings ▸ Local tools ▸ **Python interpreter** is how\r
  you tell the app which interpreter is ai-toolkit's — and its **Test** button\r
  now checks that the interpreter can really \`import torch\`, not just that the\r
  file exists.\r
\r
There is no process stacking to worry about on our side: the Studio is a single\r
Flask process, and starting a second one on the same port fails loudly instead\r
of running invisibly alongside the first.\r
\r
### Supported Python versions {#python-versions}\r
\r
- **LoRA Dataset Studio: Python 3.11 – 3.12.** \`start.bat\` finds or downloads\r
  one for you; the core needs 3.11 or newer (Pillow 13), and the optional ML\r
  extras (insightface, onnxruntime, \`numpy<2\`) publish no wheels after 3.12.\r
  An installation still on Python 3.10 stops with a message after updating:\r
  running \`start.bat\` again rebuilds \`.venv\` on 3.12 and keeps your data\r
  (\`./start.sh\` does the same on a Python 3.11 or newer from your PATH).\r
- **ai-toolkit: Python 3.11 is the safe choice.** On **3.13** its pinned\r
  \`scipy==1.12.0\` has no wheel, pip falls back to building from source and dies\r
  on a missing Fortran compiler (measured and reported by strouder, GitHub #19).\r
  On Windows, install **3.11.9** — it is the last 3.11 with a binary installer;\r
  later 3.11.x are source-only security releases.\r
- **Or hand that whole job to ai-toolkit.** Run \`python -m manager install\` from\r
  the ai-toolkit folder and its own installer provisions a Python it supports,\r
  reads your NVIDIA driver, installs the CUDA build of PyTorch that matches it\r
  and creates the venv next to \`run.py\` — all inside that folder, nothing\r
  system-wide. The Studio then detects that interpreter on its own. This is the\r
  step worth not improvising: a plain \`pip install torch\` on Windows installs a\r
  **CPU-only** wheel, ai-toolkit trains on the CPU without a word, and the run\r
  looks alive for hundreds of hours (see [The card never fills at all: the run\r
  is on the CPU](troubleshooting.md#the-card-never-fills-at-all-the-run-is-on-the-cpu)).\r
  Use the \`install\` subcommand rather than \`run_windows.bat\`, which finishes by\r
  starting ai-toolkit's own web UI — the one this app never talks to.\r
- The two do **not** have to match. They are separate environments on purpose.\r
\r
### If Hugging Face downloads fail {#hf-downloads}\r
\r
If a base-model download dies with something that reads like a network error,\r
check whether \`HF_HUB_ENABLE_HF_TRANSFER=1\` is set in your environment. That\r
turns on an optional fast-download accelerator which needs the \`hf_xet\` (or\r
\`hf_transfer\`) package installed **in the environment doing the downloading**;\r
without it, transfers abort with a misleading message. This app never sets that\r
variable — it comes from your shell, ai-toolkit's \`.env\`, or a ComfyUI launcher.\r
Either fix works: set \`HF_HUB_ENABLE_HF_TRANSFER=0\`, or \`pip install hf_xet\`.\r
The training failure panel now recognises this case and says so.\r
*(Reported by bobba84, GitHub #18.)*\r
\r
## The Setup wizard\r
\r
On first launch, Setup first asks **Where will LDS run?** **On this computer**\r
uses this computer's NVIDIA GPU: Setup installs ComfyUI and the models here, and\r
continues with the goals below. **In the cloud** opens **LDS Cloud**, described\r
in the next section.\r
\r
On this computer, **Open LDS** opens the dataset workspace. You can create a\r
dataset, import your images, edit captions and export it without installing a\r
plugin or downloading a model. Completing this step saves the setup state so\r
later visits return to the application.\r
\r
Choose an optional goal when you need more: captioning prepares the shared\r
vision tools; local generation prepares ComfyUI and its selected models;\r
**Plugins** opens one list for browsing and managing plugins, with **All**,\r
**Installed** and **Updates** filters. Nothing is downloaded by choosing a goal\r
or visiting a plugin page.\r
\r
To install several plugins, tick them in **Plugins**, choose **Review\r
selected**, and confirm the shared plan. All selected packages are checked before\r
any changes are staged; one LDS restart applies the whole selection.\r
\r
To update installed plugins, choose **Update all** and review the available\r
updates together. **Update all and restart** downloads and verifies the complete\r
selection, prepares one transaction and restarts LDS once. The page reloads when\r
the new server is ready. Disabled plugins stay disabled; connected private\r
catalogs keep their own signature checks. If your launcher requires a manual\r
restart, LDS shows its restart instructions after preparing the updates. Active\r
local work can postpone the restart; the prepared updates remain available to\r
apply when it finishes. A retained cloud pod does not block a restart that keeps\r
its plugin enabled.\r
\r
Each plugin's card offers **Install**, or its controls once installed: open the\r
plugin, **Settings**, turn it on or off, and update it when available. **More\r
actions** contains **Remove plugin**. Installed plugins remain listed even if\r
they are absent from the catalog or the store is offline. **Purchases** remains\r
a separate tab for your licenses.\r
\r
For preparation, open **Settings** on the plugin's card. Select the components\r
you want, then prepare that selection. The server checks the whole plan before\r
starting and displays progress and any failures. A completed\r
download means the component is prepared; **Re-check** verifies availability.\r
New custom nodes may need a ComfyUI restart before they appear.\r
\r
Shared tools remain available from **Setup**. Their installers use managed\r
environments and show the prerequisites for each component. Optional tools do\r
not prevent you from opening the dataset workspace.\r
\r
If something that worked stops working, the setup notice names it and links to\r
the relevant check. A tool that was never installed is not a regression, and a\r
stopped ComfyUI or Ollama can be started only when you need it.\r
\r
## LDS Cloud: run LDS on a rented GPU\r
\r
**LDS Cloud** runs the whole studio on one GPU rented from\r
[vast.ai](https://cloud.vast.ai/?ref_id=683073), and you use it from your\r
browser: datasets, captioning, the Studio with ComfyUI, and LoRA training on the\r
same machine. LDS rents the machine with your own vast.ai account, installs\r
itself on it and opens it for you. This computer needs no GPU, and nothing heavy\r
is installed on it.\r
\r
**Start.** Answer **In the cloud** to Setup's first question, or open **LDS\r
Cloud** from the side menu at any time. The page walks you through five steps,\r
one at a time:\r
\r
1. **What you get**: the studio on an RTX 4090 or 5090, what it costs and where\r
   your work lives. **Get started** moves on.\r
2. **Your vast.ai account**: **Create my vast.ai account**, then **Add credit**.\r
3. **Connect LDS to your account**: open **Keys** in the vast.ai console, create\r
   a key, paste it and press **Connect**. LDS saves it as \`VAST_API_KEY\`, the key\r
   Cloud training also uses: if you already set it there, this step is done.\r
4. **Choose your machine**: **Find machines** lists the three best offers of the\r
   moment (a 24 GB GPU, a reliable host, a fast connection), each with its price\r
   per hour, disk included, and an estimate for two hours with the first\r
   downloads. The disk is 150 GB, or what your cloud profile installs plus\r
   50 GB, up to 400 GB. **Rent this machine**, then **Rent now** confirms the\r
   price; if it moved since the list, LDS rents up to 5 % above it and asks you\r
   again beyond that.\r
5. **Your machine**: the page follows it while it starts and installs LDS, about\r
   five minutes the first time, then offers **Open LDS Cloud**, **Stop**,\r
   **Start again** and **Destroy…**.\r
\r
**Cost and billing.** vast.ai bills your own account from prepaid credit, from\r
$5 by card or crypto; LDS never handles a payment. A machine costs about $0.45\r
to $0.55 per hour while it runs, plus the data its first session downloads.\r
**Stop** keeps everything on the machine and costs only its disk, about $1 a\r
day. **Destroy** erases the machine and ends every charge. Below $2 of credit,\r
the page warns you to add some before renting.\r
\r
**Open the machine.** **Open LDS Cloud** opens the machine's LDS in a new tab,\r
already signed in, through the secure link the machine publishes: no\r
certificate warning. That link carries at most about 100 MB in one request, so\r
for a larger file (a full backup, a dataset or plugin archive, a video) use\r
**Direct address**: the first time, the browser warns about the machine's own\r
certificate (choose **Advanced**, then continue to the site). Photos are sent in\r
smaller batches by themselves. Both links sign you in: do not share them. On\r
the machine, LDS works as on your own computer: open **Setup** there and install\r
what you need. A training on Krea 2, FLUX.1-dev or FLUX.2 Klein 9B needs a base\r
that is gated on Hugging Face: the machine asks LDS on this computer, which reads\r
it with your Hugging Face token (Settings → API keys) and passes only temporary\r
links. Until the base is on the machine, starting the training says how far its\r
download is.\r
\r
**Your work and your cloud profile.** Your work lives on the machine, and LDS\r
on this computer saves it here: settings without API keys, datasets, training\r
runs and LDS-trained LoRAs, every half hour when something changed. **Destroy…**\r
saves it once more before erasing the machine; if the machine does not answer,\r
LDS says so and offers **Destroy without saving**. LDS also records what you\r
install on the machine: Setup models, plugins, and the models you add from a\r
Civitai link. **Your cloud profile**, on the LDS Cloud page, lists all of it with\r
its size and the time it takes to put back: remove what you no longer want, or\r
add a model from its Civitai link before renting. The offer prices count these\r
downloads. Once your next machine is ready, LDS prepares it by itself and shows\r
its progress on the page: your saved work first, then the Setup models, the\r
plugins and the models. Members plugins come back once Patreon is linked on the\r
machine; the page names the ones waiting. A stopped machine is not storage: if\r
someone rents its GPU meanwhile, it starts again only once that GPU is free.\r
\r
**Add a model on the machine.** In the machine's Test Studio, **Add a model**\r
takes the Civitai link of a LoRA or a checkpoint: a model page, with or without\r
its version, or a download link. LDS reads Civitai's description of it,\r
downloads the \`.safetensors\` file into ComfyUI and checks it against the SHA-256\r
Civitai publishes. A LoRA lands in the folder of its model family, where the\r
Studio lists it; a LoRA of a family the Studio does not test lands in ComfyUI's\r
\`loras\` folder, with a note. A checkpoint goes to \`checkpoints\`, or to\r
\`diffusion_models\` when the file holds only the diffusion model. Weights only:\r
never a node pack or a workflow.\r
\r
**Safety.** The key stays on this computer, in LDS's secrets: it is never stored\r
with the machine, shown again or written to a log. LDS rents one machine per\r
installation, labels it \`ldscloud-…\`, and stops, starts or destroys only that\r
machine, by the id it stored. It never touches the other machines of your\r
account. Renting and destroying always ask you to confirm. Your Civitai key also\r
stays here: for a Civitai download on the machine, LDS on this computer asks\r
Civitai for the file's temporary download link, valid for an hour, and passes\r
only that link to the machine.\r
\r
**Limits.** Keep LDS running on this computer while you use the machine: it\r
answers the machine's Civitai downloads, saves your work and prepares a new\r
machine. One machine per installation: destroy it before renting another.\r
Offers change quickly, so a machine can be taken between the list and **Rent\r
now**; LDS then asks you to choose another. A host's network decides how long\r
the first downloads take. The machine's own LDS does not offer LDS Cloud. The\r
[vast.ai guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2/docs/guide/vast.md)\r
has more details and a measured session.\r
\r
## Around the app\r
\r
- **Datasets** — the home tab and your **library**: photo tiles of every\r
  dataset, grouped by model family, with a search box and a badge for each\r
  family you've already trained. Create one and work it through the guided\r
  flow (source → curate → caption → train).\r
- **🏋️ Runs** — every training in one place, cloud *and* local: live progress,\r
  the settings each launch used, retry a failed run (↻), continue a finished\r
  one (▶), and download the LoRA (appears once ai-toolkit or a [vast.ai](https://cloud.vast.ai/?ref_id=683073) key is set).\r
- **Test Studio** — grid-test a trained LoRA across checkpoints and strengths,\r
  vote, and rank (appears once ComfyUI is reachable).\r
- **LDS Cloud** — run the whole studio on a rented GPU: rent the machine, open\r
  it, stop it or destroy it (absent from the LDS of a machine it rented).\r
- **Guide** — this manual.\r
- **Setup** — the guided wizard, re-runnable anytime.\r
- **Settings** — everything the wizard configures, plus server, updates,\r
  maintenance and the diagnostic report.\r
\r
Next chapter: **Using the app** — the full walkthrough, dataset type by dataset\r
type.\r
`;export{e as default};
