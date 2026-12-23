## Train and create with your own photos on a rented GPU

No NVIDIA card, or not enough memory for the model you want? Open **LDS Cloud**: LDS rents an RTX 4090 or 5090 on vast.ai with your own account, installs itself there and opens in your browser. Pick datasets on your computer and LDS copies them to the machine. The LoRAs, datasets and images you make there come back to your computer.

On a new installation, Setup first asks where LDS runs: choose **In the cloud**. After an update, open **LDS Cloud** from the side menu. A machine costs about $0.50 per hour, billed by vast.ai. LDS copies your settings and service API keys to it, except your vast.ai key. Before your first rental, read [what is saved, what Destroy erases and when billing stops](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.7/docs/guide/vast.md#stop-or-destroy).

You can also extend or reframe a picture with Ideogram 4.6, draw variants of it, or use your own reference images in text to image.

### Update or install

- In LDS, open **Settings → Maintenance** and choose **Update & restart** when your current jobs finish.
- For a new installation, download **LoRA-Dataset-Studio-windows.zip**, extract it into a new folder and run **start.bat**. See the [installation guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.7/README.md#setup--install).
- If your Git installation still tracks the former `main` branch, [switch to `v2`](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.09.23/docs/guide/migrate-to-v2.md) before updating.

Usage statistics remain optional and off by default.
