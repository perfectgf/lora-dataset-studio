## Use your existing models in Studio and check training access before export

If Studio reports a missing model, open Setup to check the selected model and your ComfyUI folders. A separate message tells you when LDS cannot connect to ComfyUI. Interrupted model downloads can resume automatically when the server supports it.

For Krea training, LDS checks access to the selected checkpoint before exporting your dataset. If access is missing, follow the link to request it and check your Hugging Face read token. For Anima, LDS checks the required packages before training starts.

### Update or install

- In LDS, wait for current jobs to finish. Open **Settings → Maintenance** and choose **Update & restart**.
- For a new installation, download **LoRA-Dataset-Studio-windows.zip**, extract it into a new folder and run **start.bat**. See the [installation guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.12/README.md#setup--install).
