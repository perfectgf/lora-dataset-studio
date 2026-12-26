## Keep using Cloud Training after an interrupted update

Cloud Training stays available if a dependency update leaves filelock 4.2.10 installed. LDS still requests filelock 4.3.1. If your update reported an installation error, close LDS and run **start.bat** again when you have an internet connection to finish the update.

### Update or install

- In LDS, wait for current jobs to finish. Open **Settings → Maintenance** and choose **Update & restart**.
- For a new installation, download **LoRA-Dataset-Studio-windows.zip**, extract it into a new folder and run **start.bat**. See the [installation guide](https://github.com/perfectgf/lora-dataset-studio/blob/v2026.11.16.10/README.md#setup--install).
