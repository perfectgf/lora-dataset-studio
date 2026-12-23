# How do I turn a photo into a video locally with MiniMax H3?
<!-- description: Animate a portrait or still image on your own computer with MiniMax H3 and Video lane in LoRA Dataset Studio. Set the first frame and describe the motion. -->

Use your photo as the first frame in **Test Studio → Video** and describe what should move. The free [Video lane](../../bundled/video/) plugin in LoRA Dataset Studio (LDS) runs MiniMax H3 through local ComfyUI. You can make a clip without training a LoRA or subscribing to LDS.

For a portrait, start with a single movement. Try “The person glances towards the window, then smiles slightly. The camera stays still.” Your photo already supplies the face, clothing and setting.

## Prepare image-to-video generation

1. In **Plugins → All**, make sure **Video lane** is installed and enabled. Connect your local ComfyUI installation in **Settings → Local tools**.
2. Open **Plugins → Video lane → Settings → Preparation**. On the **Video Test Studio** card, check the downloads and choose **Install** for the missing files. The four main model files take about **39.5 GB on disk**. Allow extra space for any optional downloads.

Check the [MiniMax H3 territory restrictions](video-lora-training.md#limits) before downloading the model. GPU memory use depends on the clip length, resolution and render settings.

## Animate one portrait

1. Open **Test Studio → Video** (**LDS Studio → Video** in the member edition). Select **No LoRA** to try the base model.
2. Choose **From an image**. Under **Stage as**, select **First frame** and drop in one photo. Leave **Last frame** empty for this test.
3. Enter the movement in **Motion**. In **Render**, set **Length** to about three seconds and start with a low **Resolution**.
4. Choose **Generate clip**. Play the result under **Clips**. If the camera moves too much, choose **Reuse**, keep the same seed and try a simpler motion prompt.

## Can I control how the clip ends?

Select **Last frame** and add a second image to guide the ending. Adding both photos as first frames queues two separate clips. MiniMax H3 can generate up to 15 seconds per clip. Use **Continue** on a finished clip to extend the shot.

If you already have footage, [change its background with MoBack](replace-video-background.md). To plan several shots from a script and character photos, see the [Film Director tutorial on Patreon](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-179123344). Film Director is a separate member plugin.
