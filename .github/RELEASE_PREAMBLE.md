## Turn your photos or a description into a 360° panorama

Describe a place, add up to four photos of it, or both. LDS makes a 360° panorama that you can look around in on the page, then download as a file that 360° viewers open as a full sphere. Everything runs on your own PC with ComfyUI.

Open **Plugins**, install **360° Panorama** and restart LDS when it asks. The plugin's page then installs the models it needs in one click: 18.2 GB, less if you already use FLUX.2 Klein 9B. It requires ComfyUI 0.27 or newer and an NVIDIA GPU with 16 GB. The Iris-360 model is for non-commercial use.

This version also checks the packages LDS installs against checksums included in the app, and refuses a file that does not match.

### Update or install

- In LDS, open **Settings → Maintenance** and choose **Update & restart** when your current jobs finish.
- For a new installation, download **LoRA-Dataset-Studio-windows.zip**, extract it into a new folder and run **start.bat**. See the [installation guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.6/README.md#setup--install).
- If your Git installation still tracks the former `main` branch, [switch to `v2`](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.09.23/docs/guide/migrate-to-v2.md) before updating.

360° Panorama is free. Usage statistics remain optional and off by default.
