# How do I replace a video background locally without drawing a mask?
<!-- description: Change the background and lighting in your MP4 with MoBack in LoRA Dataset Studio. Guide the edit with text, a photo or keyframes and compare it with your clip. -->

Open your MP4 in [MoBack](../../bundled/moback/), a free plugin for LoRA Dataset Studio (LDS), and describe the new setting or supply a background photo. MoBack edits the selected part of your clip on your own GPU without a hand-drawn mask. It can also change the light on the subject.

For example, try the same turn of the head against a lagoon in daylight and a city skyline at dusk. Watch how the light on the face changes and whether you can see the new background through a hoop earring. Follow the [MoBack walkthrough on Patreon](https://www.patreon.com/Loraperfectgf/posts/i-integrated-lds-178608838) to try it with your own footage.

## What do I need?

You need local ComfyUI, ffmpeg and an NVIDIA GPU with BF16 support, even if you choose FP8 weights. Allow about **52 GB of disk space for FP8** or **80 GB for BF16**. You only need one set.

1. In **Plugins → All**, install **MoBack**. Restart LDS when idle if prompted.
2. Set the ComfyUI folder and connection in **Settings → Local tools**.
3. Open **Studio → MoBack**, choose **Prepare nodes**, select a precision and choose **Download models**. Restart ComfyUI when idle, then select **Recheck**.

## Try a short edit first

1. Drop an MP4 of up to 1 GiB into MoBack. Choose a continuous shot. Set **First frame** to the start of the action and **Length in frames** to 49 for a first test.
2. Choose **Text**. In **Background and lighting**, try “A rooftop at dusk, with soft amber light on the face and city windows in the distance. Keep the original framing and movement.”
3. Set **Long edge** to **720 px**. Select **Keep sound** if you want the first audio track, then choose **Render with MoBack**.
4. Leave the source open and use **Compare with source**. Check hair, hands and details that cross the background. MoBack can change foreground details. Choose **Download MP4** to save the edited section. Your original stays intact.

## Can I use my own background photo?

Yes. Switch to **Background** and add one to three photos of the location. MoBack crops each picture around its centre to fill the frame. Use a photo with a similar aspect ratio to keep the parts you care about in view. For more control, choose **Keyframes** and supply up to three edited frames with the subject still in place.

Each render covers only the range you selected, up to 241 frames. If you have a still image and want to create motion, [animate your photo with Video lane](photo-to-video.md).
