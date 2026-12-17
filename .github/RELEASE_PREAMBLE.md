## Update LoRA Dataset Studio and install MoBack

1. In LDS, open **Settings → Maintenance** and choose **Update & restart**. Your datasets, media, history and local configuration stay in place.
2. Open **Plugins → All**, select **MoBack** by **LDS**, then choose **Install** and **Confirm installation**. Restart LDS when idle. Future MoBack updates appear in **Plugins → Updates**.
3. In **Settings → Local tools**, choose your ComfyUI folder. Open **Studio → MoBack** to prepare the nodes and models for your NVIDIA GPU. See the [MoBack setup guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.4/bundled/moback/README.md#install) for the first render.

If you installed MoBack 1.0.3 separately, save any renders you want to keep. In **Plugins**, remove that copy, keep the model files and restart LDS before step 2.

### Installing LDS for the first time

Follow the [LDS setup guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.4/README.md#setup--install), then continue at step 2. If your Git installation still tracks the old `main` branch, [switch to the maintained `v2` branch](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.09.23/docs/guide/migrate-to-v2.md) before updating. **Update & restart** follows your configured branch.

### Access and privacy

MoBack and the public plugins are free to install from **Plugins**. LDS publishes their source under the project’s PolyForm Noncommercial license. Some other plugins require [LDS membership](https://www.patreon.com/c/Loraperfectgf). Paid API engines and rented GPUs charge separately if you choose to use them.

Usage statistics are optional and off by default. LDS asks before sharing. You can change your choice in **Settings → Maintenance**.
