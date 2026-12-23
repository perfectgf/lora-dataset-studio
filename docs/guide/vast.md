# vast.ai guide

[← Documentation index](../README.md) · [Getting started](getting-started.md) · [RunPod guide](runpod.md) · [Settings reference](settings-reference.md) · [Security policy](../../SECURITY.md)

Run the whole studio on one rented NVIDIA GPU and use it from your browser: datasets, captioning, the Studio with ComfyUI, and LoRA training with AI Toolkit, all on the same machine. **LDS Cloud**, a page of LDS itself, rents the machine on [vast.ai](https://cloud.vast.ai/?ref_id=683073) with your own account, installs LDS on it and opens it for you. Your computer needs no GPU, and nothing heavy is installed on it. It can send its datasets to the machine and take back the LoRAs and datasets made there.

The vast.ai links in this guide are referral links: vast.ai pays the project 3 % of what a referred account spends, at no cost to you.

> **Measured on 5 December 2026** with an RTX 4090 rented on [vast.ai](https://cloud.vast.ai/?ref_id=683073): the studio answered 4 min 22 s after the rental; Setup then installed Krea 2 in 101 s and AI Toolkit in 5 min 33 s. A Krea 2 test image took 27 s with the model load, a 500-step Z-Image LoRA trained in about 22 minutes on the same GPU, and its test image took 20 s. That whole session, downloads included, cost $0.66 in 55 minutes. Times and prices vary with each machine.

## What you get

| | |
|---|---|
| **On the machine** | The studio, ComfyUI, captioning, the Image Bank, the Studio and LoRA training with AI Toolkit, on the machine's GPU |
| **Installed for you** | LDS and its Python environment, wired to the machine's ComfyUI, and Ollama for automatic captions. Models and AI Toolkit install from **Setup** the first time a feature needs them, as on your own computer |
| **Billed by [vast.ai](https://cloud.vast.ai/?ref_id=683073)** | The GPU by the second while the machine runs, its disk (also while it is stopped) and the data it downloads, at each host's own rates |

## Start from LDS

Open LDS on your computer, any computer that runs it, with or without a GPU (see [Installation](installation.md)). On first launch, Setup asks **Where will LDS run?**: choose **In the cloud**. Later, open **LDS Cloud** from the side menu. The Windows download includes it since version 2026.11.16.7: if you do not see it, update LDS first in **Settings → Maintenance → Updates**. The page walks you through five steps, one at a time:

1. **What you get**: the studio on an RTX 4090 or 5090, what it costs and where your work lives.
2. **Your vast.ai account**: **Create my vast.ai account** opens [vast.ai](https://cloud.vast.ai/?ref_id=683073). Add credit there, at least $5 by card or crypto, from [Billing](https://cloud.vast.ai/billing/?ref_id=683073).
3. **Connect LDS to your account**: open [Keys](https://cloud.vast.ai/manage-keys/?ref_id=683073) in the console, create a key and paste it into the page. LDS keeps it on your computer as `VAST_API_KEY`, the key [Cloud training](../../bundled/cloud_training/) also uses: if it is already set, LDS is already connected.
4. **Choose your machine**: **Find machines** lists the three best offers of the moment: an RTX 4090 or 5090 with 24 GB of GPU memory, reliability of 99.5 % or more and a download speed of 1500 Mbps or more. Each shows its price per hour with its disk, an estimate for two hours with the first downloads, and the date until which its host offers it. The disk is 150 GB, or what your cloud profile installs plus 50 GB, up to 400 GB. **Rent this machine**, then **Rent now** confirms the price; if it moved since the list, LDS rents up to 5 % above it and asks you again beyond that. If someone else takes the machine first, LDS rents the next one with the same GPU, within the same 5 %, and tells you.
5. **Your machine**: the page follows it while it starts and LDS installs itself on it, about five minutes the first time, then offers **Open LDS Cloud**, **Stop…**, **Start again** and **Destroy…**. If the machine is still not ready after 25 minutes, the page says so and opens the machine's portal, whose logs show where the installation stopped.

In the machine's LDS, open **Setup** and install what you need. Each feature downloads its models the first time.

## Cost and billing

[vast.ai](https://cloud.vast.ai/?ref_id=683073) bills your own account from prepaid credit; LDS never handles a payment.

| | Cost |
|---|---|
| **Running** | About $0.45 to $0.55 per hour for the GPU and its disk. LDS leaves out offers above $0.80 per hour |
| **First downloads** | 20 to 60 GB of models for a first session, or what your cloud profile puts back, at under $0.01 to about $0.03 per GB depending on the host; the estimate on each offer includes them |
| **Stopped** | Only the disk, at the price its host set: often $1 to $2 a day for 150 GB, from $0.50 to more than $3 on 22 December 2026. The page shows the price of your machine |
| **Destroyed** | Nothing more |

The page shows the credit you have left and how long it lasts at the machine's price, and warns you below $2. LDS never stops a machine by itself to spare your credit. At zero, vast.ai stops the machine, then destroys it with its files unless a card is saved in your account.

## Open the machine

**Open LDS Cloud** opens the machine's LDS in a new tab, already signed in by the instance's own access token, through the Cloudflare link the machine's Instance Portal publishes at each start: no certificate warning. That link carries at most about 100 MB in one request: for a larger file (a full backup, a dataset or plugin archive, a video), use **Direct address**, which opens the machine at its own address; the first time, the browser warns about the machine's self-signed certificate (choose **Advanced**, then continue to the site). Photos are sent in batches under that limit by themselves.

## Stop or destroy

| | Keeps | Pays |
|---|---|---|
| **Stop** | Everything on the machine: datasets, LoRAs, models, settings | Only the disk, often $1 to $2 a day |
| **Destroy** | Nothing on the machine: the disk is erased | Nothing more |

Both are on the LDS Cloud page, and both say what is running on the machine, since they interrupt it. **Stop…** offers **Save and stop**, which saves your work on your computer first, or **Stop now**. It also says how long a break has to be for Destroy to cost less, counting what the next machine downloads again. **Destroy…** saves it first, and names what it erases without saving it. If you close LDS while it saves, it finishes the next time it runs, and the machine stays billed until then. If the machine is working by that time, or more than a day has passed, LDS asks you again instead.

**Start again** restarts a stopped machine. If someone else rented its GPU in the meantime, the page shows **Waiting for its GPU**: your files are still on the machine, and it starts once that GPU is free. That can take long, so do not leave the only copy of your work on a stopped machine.

Every rental has an end date, set by its host. The page shows it, with a warning during the last 48 hours. Past that date the machine does not start again, and [vast.ai](https://cloud.vast.ai/?ref_id=683073) can delete it with its files 48 hours later.

## Your work and your cloud profile

While the machine runs, LDS on your computer saves there everything you make on it, every half hour when something changed, and once more when you choose **Save and stop** or **Destroy…**: settings without API keys, datasets, image banks, videos, training runs with all their saves, the LoRAs in ComfyUI, Test Studio pictures, and the data of your plugins. The first save copies all of it; the next ones copy only what changed. LDS keeps the last two saves in the `lds-cloud/work` folder of its data folder, where a file they share is stored once: plan for as much free space as your work takes on the machine. If the machine does not answer, LDS says so and offers to go on without saving. API keys are never in that save: LDS copies them from your computer instead (below).

**Not saved:** a model you merged on the machine or added there by hand (LoRAs are saved), and files you put outside the folders of LDS and its image banks. **Destroy…** says how many such models it would erase: download what you want to keep first. A machine whose LDS is older than this one saves less, neither image banks nor videos, until you update its LDS there.

LDS also records what you install on the machine: Setup models, plugins, and the models added from a Civitai link in Test Studio, as their link, hash and size. **Your cloud profile**, on the LDS Cloud page, lists them with their size and the time they take to put back; remove one, or add a model from its Civitai link before renting. The estimate on each offer counts these downloads. Once the next machine is ready, LDS prepares it by itself, several things at once. Your settings, API keys, datasets and plugins come first, then LDS restarts there once: the page says when to open it. The models are installed and your larger files come back while you already work. What could not be installed stays listed on the page, with **Try again**. If your work cannot come back there (the disk is too small, or you started to work before it arrived), LDS saves what you make on that machine beside it, and your next machine still starts from the earlier work. Members plugins come back once Patreon is linked on the machine.

**Your settings and API keys follow you.** On each new machine, LDS copies the settings you chose on this computer and your API keys for Civitai, Hugging Face, OpenAI, Gemini, OpenRouter, Reddit and Pexels, so nothing has to be typed again; the machine then downloads gated Hugging Face files with your token by itself. What describes your computer stays there: its folders, addresses, ports, Python interpreters and devices, LM Studio, and the list of plugins, which the cloud profile puts back itself. Your [vast.ai](https://cloud.vast.ai/?ref_id=683073) key stays on your computer too, and so does a ChatGPT subscription connection: connect it again on the machine, or use your OpenAI key. A key you type only on a machine stays on that machine.

Anyone who controls the machine, its host included, can read the keys copied there while the machine exists: they stay on its disk while it is stopped, and **Destroy** erases them with it. While LDS runs on your computer, such a person can also ask it for a temporary link, valid for an hour, to any LoRA or checkpoint your Civitai key can download; for Hugging Face, LDS answers only for the gated files it installs itself. The machine checks every downloaded file against the SHA-256 that Civitai or Hugging Face publishes.

## Move datasets and LoRAs between your computer and the machine

**Your datasets and LoRAs**, on the LDS Cloud page, works in both directions.

**To the machine.** **Choose datasets** lists the datasets of this computer. LDS copies the ones you pick to your machine with their images, captions and settings, or as soon as you have one: you can choose them before renting. It is a copy: the datasets on your computer stay as they are, and later changes on one side do not reach the other.

**Back to your computer.** **Show datasets and LoRAs** lists what the last save holds. If the machine runs, LDS saves it once more first; if it is stopped or destroyed, the list is there all the same.

| | What it does |
|---|---|
| **Add to this LDS** | Adds the dataset to the LDS of this computer with its training runs, their LoRAs and its Test Studio pictures, always as a new dataset. When you already have it here, the page says so and the button reads **Add a copy** |
| **Add to ComfyUI** | Copies one LoRA into the ComfyUI of this computer, in the same subfolder. A training you never put in ComfyUI there is listed too, by its last save: it goes to the folder of its model. A LoRA of yours with the same name stays as it is |
| **Download** | Saves one LoRA as a file |
| **Open the saved files** | Opens a folder with every saved file: datasets by name, LoRAs, training saves, image banks, videos. They are read-only: copy the ones you want to change |

## Access and security

- Your [vast.ai](https://cloud.vast.ai/?ref_id=683073) key stays on your computer, in LDS's secrets. It is never stored with the machine or shown again, and LDS cleans it out of the errors vast.ai returns.
- One machine per installation. LDS names it only by the id it stored when renting it, and labels it `ldscloud-…`. Stop, start and destroy act on that machine only, and destroy also checks its label. LDS never stops or destroys the other machines of your account: it reads their list only to find its own machine when the answer to a rental was lost.
- The machine's LDS listens only on the machine itself. Every published port, and every Cloudflare link of the machine's Instance Portal, asks for the instance's access token. **Open LDS Cloud** carries it, then a cookie keeps you signed in.
- Do not share the link **Open LDS Cloud** opens: it carries that token. Anyone with it reaches your studio, its API keys and the GPU you pay for.
- LDS pins the machine's certificate the first time it checks that the machine's LDS answers, then requires the same one.
- API keys copied from your computer, or entered in the machine's LDS, stay on the machine and are erased with it when you destroy it.

## Limits

- Your work lives on the rented machine. LDS saves it on your computer every half hour, before **Destroy** and with **Save and stop**, only while LDS runs on your computer; do not count on a stopped machine as storage.
- One machine per installation: destroy it before renting another.
- One studio per machine: do not start a second one on the same disk.
- Hugging Face limits the downloads of one address, and a rented machine shares its own with other people. When it refuses a Setup model there, LDS gets the download link through your computer, or waits a few minutes and asks again. With your Hugging Face token in **Settings → API keys**, the limit is the one of your account.
- Offers change quickly: a machine can be taken, or change price, between the list and **Rent now**. LDS finds the same machine again or takes the next one like it, up to 5 % above the price you saw, and otherwise asks you to choose again.
- A host's network decides how long the first model downloads take; the measured machine took 101 s for 18.6 GB.
- The machine's own LDS does not offer LDS Cloud: its Setup does not ask where LDS runs, and its side menu has no LDS Cloud entry.
