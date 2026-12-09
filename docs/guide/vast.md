# vast.ai guide

[← Documentation index](../README.md) · [Getting started](getting-started.md) · [RunPod guide](runpod.md) · [Settings reference](settings-reference.md) · [Security policy](../../SECURITY.md)

Run the whole studio on one rented NVIDIA GPU and use it from your browser: datasets, captioning, the Studio with ComfyUI, and LoRA training with AI Toolkit, all on the same machine. **LDS Cloud**, a page of LDS itself, rents the machine on [vast.ai](https://cloud.vast.ai/?ref_id=683073) with your own account, installs LDS on it and opens it for you. Your computer needs no GPU, and nothing heavy is installed on it.

The vast.ai links in this guide are referral links: vast.ai pays the project 3 % of what a referred account spends, at no cost to you.

> **Measured on 5 December 2026** with an RTX 4090 rented on [vast.ai](https://cloud.vast.ai/?ref_id=683073): the studio answered 4 min 22 s after the rental; Setup then installed Krea 2 in 101 s and AI Toolkit in 5 min 33 s. A Krea 2 test image took 27 s with the model load, a 500-step Z-Image LoRA trained in about 22 minutes on the same GPU, and its test image took 20 s. That whole session, downloads included, cost $0.66 in 55 minutes. Times and prices vary with each machine.

## What you get

| | |
|---|---|
| **On the machine** | The studio, ComfyUI, captioning, the Image Bank, the Studio and LoRA training with AI Toolkit, on the machine's GPU |
| **Installed for you** | LDS and its Python environment, wired to the machine's ComfyUI, and Ollama for automatic captions. Models and AI Toolkit install from **Setup** the first time a feature needs them, as on your own computer |
| **Billed by [vast.ai](https://cloud.vast.ai/?ref_id=683073)** | The GPU by the second while the machine runs, its disk (also while it is stopped) and the data it downloads, at each host's own rates |

## Start from LDS

Open LDS on your computer, any computer that runs it, with or without a GPU (see [Installation](installation.md)). On first launch, Setup asks **Where will LDS run?**: choose **In the cloud**. Later, open **LDS Cloud** from the side menu. The page walks you through five steps, one at a time:

1. **What you get**: the studio on an RTX 4090 or 5090, what it costs and where your work lives.
2. **Your vast.ai account**: **Create my vast.ai account** opens [vast.ai](https://cloud.vast.ai/?ref_id=683073). Add credit there, at least $5 by card or crypto, from [Billing](https://cloud.vast.ai/billing/?ref_id=683073).
3. **Connect LDS to your account**: open [Keys](https://cloud.vast.ai/manage-keys/?ref_id=683073) in the console, create a key and paste it into the page. LDS keeps it on your computer as `VAST_API_KEY`, the key [Cloud training](../../bundled/cloud_training/) also uses: if it is already set, LDS is already connected.
4. **Choose your machine**: **Find machines** lists the three best offers of the moment: an RTX 4090 or 5090 with 24 GB of GPU memory, reliability of 99.5 % or more and a download speed of 1500 Mbps or more. Each shows its price per hour, the 150 GB disk included, and an estimate for two hours with the first downloads. **Rent this machine**, then **Rent now** confirms the price.
5. **Your machine**: the page follows it while it starts and LDS installs itself on it, about five minutes the first time, then offers **Open LDS Cloud**, **Stop**, **Start again** and **Destroy…**.

In the machine's LDS, open **Setup** and install what you need. Each feature downloads its models the first time.

## Cost and billing

[vast.ai](https://cloud.vast.ai/?ref_id=683073) bills your own account from prepaid credit; LDS never handles a payment.

| | Cost |
|---|---|
| **Running** | About $0.45 to $0.55 per hour for the GPU and its disk. LDS leaves out offers above $0.80 per hour |
| **First downloads** | 20 to 60 GB of models for a first session, at under $0.01 to about $0.03 per GB depending on the host; the estimate on each offer includes them |
| **Stopped** | Only the disk: about $1 a day for 150 GB at $0.20 per GB per month |
| **Destroyed** | Nothing more |

Below $2 of credit, the page warns you to add some before renting.

## Open the machine

**Open LDS Cloud** opens the machine's LDS in a new tab, already signed in by the instance's own access token. The first time, the browser warns about the machine's own self-signed certificate: choose **Advanced**, then continue to the site.

## Stop or destroy

| | Keeps | Pays |
|---|---|---|
| **Stop** | Everything on the machine: datasets, LoRAs, models, settings | Only the disk, about $1 a day |
| **Destroy** | Nothing: the disk is erased | Nothing more |

Both are on the LDS Cloud page, and **Destroy** asks you to confirm. **Start again** restarts a stopped machine. If someone else rented its GPU in the meantime, it starts once that GPU is free, so do not leave the only copy of your work on a stopped machine for long.

## Back up before you destroy

Before destroying a machine, keep your work: in the machine's LDS, **Datasets → Back up everything**, with **Include trained LoRAs** checked, then download the archive. On your next machine, **Import backup** restores it. API keys are never in the backup; enter them again in **Settings**.

## Access and security

- Your [vast.ai](https://cloud.vast.ai/?ref_id=683073) key stays on your computer, in LDS's secrets. It is never stored with the machine or shown again, and LDS cleans it out of the errors vast.ai returns.
- One machine per installation. LDS names it only by the id it stored when renting it, and labels it `ldscloud-…`. Stop, start and destroy act on that machine only, and destroy also checks its label. LDS never stops or destroys the other machines of your account: it reads their list only to find its own machine when the answer to a rental was lost.
- The machine's LDS listens only on the machine itself. Every published port, and every Cloudflare link of the machine's Instance Portal, asks for the instance's access token. **Open LDS Cloud** carries it, then a cookie keeps you signed in.
- Do not share the link **Open LDS Cloud** opens: it carries that token. Anyone with it reaches your studio, its API keys and the GPU you pay for.
- LDS pins the machine's certificate the first time it checks that the machine's LDS answers, then requires the same one.
- API keys you enter in the machine's LDS stay on the machine and are erased with it.

## Limits

- Your work lives on the rented machine. Back it up before you destroy the machine, and do not count on a stopped machine as storage.
- One machine per installation: destroy it before renting another.
- One studio per machine: do not start a second one on the same disk.
- Offers change quickly: a machine can be taken, or change price, between the list and **Rent now**. LDS checks the offer again and asks you to choose another.
- A host's network decides how long the first model downloads take; the measured machine took 101 s for 18.6 GB.
- The machine's own LDS does not offer LDS Cloud: its Setup does not ask where LDS runs, and its side menu has no LDS Cloud entry.
