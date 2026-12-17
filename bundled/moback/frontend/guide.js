export const CHAPTER = 'moback.guide'

export const GUIDE = {
  chapters: [{ id: CHAPTER, title: 'MoBack',
    description: 'Replace a video background and relight the subject on your own ComfyUI.' }],
  sections: [
    { chapter: CHAPTER, anchor: 'edit', markdown: `## Edit

Open **Studio → MoBack** and choose an MP4 up to 1 GiB. If a finished clip offers a **MoBack** button you can also start there. Work on one continuous shot. Frame numbers start at zero. Select the first frame and the number of frames to keep. A render covers only this range, up to 241 frames. Try 49 frames first. Shorter sections and a smaller long edge use less memory.

**Text** uses your description alone. Describe the new location and how it lights the subject. **Background** adds one to three pictures of the location. Pictures are cropped to fill the source frame, keeping the centre. **Keyframes** uses one to three edited frames with the subject still in place. Choose a frame, download its PNG, edit the scene without changing the framing and load the edited picture. Give each picture its own frame in the selected range. You can also choose pictures in the Gallery.

**Render** sends the selected frames to the LDS queue. MoBack works in four steps without a mask. It may change details of the foreground. **Auto** adjusts memory use to the GPU. Keep a seed to compare prompts on the same input. A short last group of frames is padded internally and trimmed back to the chosen length. The output has a constant frame rate, using the source's reported average. **Keep sound** uses the first audio track, encoded as AAC.

You can close the editor and return to **Studio → MoBack**. Open a finished result to preview it and download its MP4. **Compare with source** plays both videos from the selected first frame. It needs the original Studio clip or the MP4 still open in this tab. When available, **Add to Video history** saves a separate clip for a source from that history. Removing a MoBack result leaves the source and any copy already added to Video history intact.` },
    { chapter: CHAPTER, anchor: 'setup', markdown: `## Setup

Set your local ComfyUI folder and connection under **Settings → Local tools**. MoBack needs a BF16-capable NVIDIA GPU, native ComfyUI video nodes and ffmpeg. In **Studio → MoBack**, press **Prepare nodes**, choose the precision and press **Download models**. FP8 is the smaller pair of experts, about 52 GB with the shared files. BF16 takes about 80 GB in total. The two precisions share Qwen3-VL, the query files and Wan VAE. Choose one pair. Recheck after starting or restarting ComfyUI when it is idle.

The example clips used **Transformers 4.57.6** and **huggingface-hub 0.36.2**. Transformers 5.3.0 can fail on video with a StopIteration error in Qwen3-VL. If versions conflict, use a separate ComfyUI environment for MoBack and point Local tools to that installation. Keep your working environment intact.

If your Python environment needs manual preparation, follow [the official node installation](https://github.com/ShaoDingBao/ComfyUI-MoBack#installation) for version 1.0.1 or later. Keep one copy of the nodes. If preparing by hand, use [the single-file checkpoints](https://huggingface.co/ShaoDingBao/MoBack-Turbo/tree/main/comfyui) with both query files in **models/moback/MoBack-Turbo**, the full [Qwen3-VL-8B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct/tree/main) folder in **models/text_encoders** or **models/LLM**, and **wan_2.1_vae.safetensors** or **Wan2.1_VAE.pth** in **models/vae**. Complete a partially populated external folder in place so the loader sees the whole model. For ffmpeg use [the official download instructions](https://ffmpeg.org/download.html) and make sure ffmpeg is on PATH.` },
  ],
}
