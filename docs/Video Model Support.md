# Video Model Type Support In SwarmUI

| Model | Year | Author | Scale | Type | Censored? | Quality/Status |
| ----  | ---- | ---- | ---- | ---- | ---- | ---- |
[Hunyuan Video](#hunyuan-video) | 2024 | Tencent | 12B MMDiT | Text2Video and Image2Video variants | No | Legacy, was good quality at the time |
[Hunyuan Video 1.5](#hunyuan-video-15) | 2025 | Tencent | 8B MMDiT | Text2Video and Image2Video variants | No | Legacy, was good quality at the time |
[Lightricks LTX Video](#lightricks-ltx-video) | 2024 | Lightricks | 3B DiT | Text/Image 2Video | ? | Legacy, Fast but ugly |
[Lightricks LTX Video 2](#lightricks-ltx-video-2) | 2026 | Lightricks | 19B DiT | Text/Image 2Video+Audio | Minimal | Modern, good/mixed quality but fun |
[Wan 2.1](#wan-21) and [2.2](#wan-22) | 2025 | Alibaba - Wan-AI | 1.3B, 5B, 14B | Text/Image 2Video | No | Modern, Great Quality |
[MiniMax H3](#minimax-h3) | 2026 | MiniMax AI | 33B or 20B | Any2Video+Audio | Very Minimal | Modern, Incredible Quality |

Support for image models and technical formats is documented in [the Model Support doc](/docs/Model%20Support.md), as well as explanation of the table columns above

- Old or bad options also tracked listed via [Obscure Model Support](/docs/Obscure%20Model%20Support.md):
    - [Stable Video Diffusion](/docs/Obscure%20Model%20Support.md#stable-video-diffusion), [Genmo Mochi 1](/docs/Obscure%20Model%20Support.md#genmo-mochi-1-text2video), [Nvidia Cosmos](/docs/Obscure%20Model%20Support.md#nvidia-cosmos), [Kandinsky 5](/docs/Obscure%20Model%20Support.md#kandinsky-5).

## Current Recommendations

Video model(s) most worth using, as of August 2026:

- MiniMax H3 is the crown champion, everything before it is outdated and irrelevant in comparison!

## Demo Gifs

- Video demos included below are seed `1` of the prompt `wide shot, video of a cat with mixed black and white fur, walking in the middle of an open roadway, carrying a cardboard sign that says "Meow I'm a Cat". In the distance behind is a green road sign that says "Model Testing Street"` ran on each model.
- For all models, "standard parameters" are used.
    - Steps is set to 20 for all models.
    - Frame count is set as model default.
    - CFG is set appropriate to the model.
    - Resolution is model default.
    - FPS is model default.
    - Note that outputs are converted and shrunk to avoid wasting too much space / processor power on the docs page.
- For image2video models, an era-appropriate text2image model is used and noted.
- This is just the image test prompt from [Model Support](/docs/Model%20Support.md) but I swapped 'photo' to 'video', 'sitting' to 'walking', and 'holding' to 'carrying'. Goal is to achieve the same test as the image prompt does, but with a request for motion.
- All generations are done on the base model of the relevant class, not on any finetune/lora/etc. Finetunes are likely to significantly change the qualitative capabilities, but unlikely to significantly change general ability to understand and follow prompts.
- At time of writing, Hunyuan Video is the only properly good model. LTXV is really fast though.

## Basic Usage

There's a full step by step guide for video model usage here: <https://github.com/mcmonkeyprojects/SwarmUI/discussions/716>

### Text-To-Video Models

- Select the video model in the usual `Models` sub-tab, and configure parameters as usual, and hit Generate.
- The `Text To Video` parameter group will be available to configure video-specific parameters.

### Image-To-Video Models

- Select a normal model as the base in the `Models` sub-tab, not your video model. Eg SDXL or Flux.
- Select the video model under the `Image To Video` parameter group.
- Generate as normal - the image model will generate an image, then the video model will turn it into a video.
- If you want a raw/external image as your input:
    - Use the `Init Image` parameter group, upload your image there
    - Set `Init Image Creativity` to 0
    - The image model will be skipped entirely
    - You can use the `Res` button next to your image to copy the resolution in (otherwise your image may be stretched or squished)

# Video Models

# Hunyuan Video

![hunyuan-video](https://github.com/user-attachments/assets/12d898c4-d9c8-447e-99b3-42ad0f0eb16d)

**This section is for the original Hunyuan Video (v1), for later version see next major section below.**

### Hunyuan Video Basic Install

- Hunyuan Video is supported natively in SwarmUI as a Text-To-Video model, and a separate Image2Video model.
- Use the Comfy Org repackaged Text2Video model <https://huggingface.co/Comfy-Org/HunyuanVideo_repackaged/blob/main/split_files/diffusion_models/hunyuan_video_t2v_720p_bf16.safetensors>
    - Or the Image2Video model <https://huggingface.co/Comfy-Org/HunyuanVideo_repackaged/blob/main/split_files/diffusion_models/hunyuan_video_image_to_video_720p_bf16.safetensors>
    - Or Kijai's fp8/gguf variants <https://huggingface.co/Kijai/HunyuanVideo_comfy/tree/main>
    - Save to the `diffusion_models` folder
- Or use the gguf models from city96 <https://huggingface.co/city96/HunyuanVideo-gguf/tree/main>
    - `Q6_K` is near identical to full precision and is recommended for 24 gig cards, `Q4_K_M` is recommended if you have low VRAM, results are still very close, other variants shouldn't be used normally
    - Save to the `diffusion_models` folder, then load up Swarm and click the `☰` hamburger menu on the model, then `Edit Metadata`, and set the `Architecture:` field to `Hunyuan Video` (this *might* autodetect but not guaranteed so double-check it)
- The text encoders (CLIP-L, and LLaVA-LLaMA3) and VAE will be automatically downloaded.
- When selected, the `Text To Video` parameter group will become visible

### Hunyuan Video Parameters

- **Resolution:** The model is trained for 1280x720 (960x960) or 960x544 (720x720) resolutions or other aspect ratios of the same total pixel count
    - Using a lower resolution, like 848x480, can work with only some quality loss, and much lower mem/gen time.
- **FPS:** The model is trained for 24 fps (cannot be changed, editing the FPS value will just give you 'slowmo' outputs)
- **FrameCount (Length):** The model supports dynamic frame counts (eg 73 or 129 is solid), so you can pick the duration you want via the `Text2Video Frames` parameter.
    - Multiples of 4 plus 1 (4, 9, 13, 17, ...) are required due to the 4x temporal compression in the Hunyuan VAE.
    - The input parameter will automatically round if you enter an invalid value.
    - For quick generations, `25` is a good short frame count that creates about 1 second of video.
        - Use `49` for 2 seconds, `73` for 3 seconds, `97` for 4 seconds, `121` for 5 seconds, `145` for 6 seconds, 
    - Supposedly, a frame count of 201 yields a perfect looping video (about 8.5 seconds long).
- **Guidance Scale:** Hunyuan Video is based on the Flux Dev architecture, and has similar requirements.
    - Set the core `CFG Scale` parameter to 1.
    - You can use the `Flux Guidance Scale` parameter on this model (for Hunyuan Video, unlike Flux Dev, this value is embedded from CFG scale, and so prefers values around 6).
        - For "FastVideo" raise it up to 10.
- **Sigma Shift:** Leave `Sigma Shift` disabled for regular Hunyuan Video, but for "FastVideo" enable it and raise it to 17.

### Hunyuan Video Performance / Optimization

- Hunyuan Video is very GPU and memory intensive, especially the VAE
    - Even on an RTX 4090, this will max out your VRAM and will be very slow to generate. (the GGUF models help reduce this)
- The VAE has a harsh memory requirement that may limit you from high duration videos.
    - VAE Tiling is basically mandatory for consumer GPUs. You can configure both image space tiling, and video frame tiling, with the parameters under `Advanced Sampling`.
    - If you do not manually enable VAE Tiling, Swarm will automatically enable it at 256 with 64 overlap, and temporal 32 frames with 4 overlap. (Because the memory requirements without tiling are basically impossible. You can set the tiling values very very high if you want to make the tile artifacts invisible and you have enough memory to handle it).
- By default the BF16 version of the model will be loaded in FP8. To change this, use the `Preferred DType` advanced parameter.
    - FP8 noticeably changes results compared to BF16, but lets it run much much faster.
    - The GGUF versions of the model are highly recommended, as they get much closer to original and very close performance to fp8.
        - GGUF Q6_K is nearly identical to BF16.

### Hunyuan Video Additional Notes

- You can use Hunyuan Video as a Text2Image model by setting `Text2Video Frames` to `1`.
    - The base model as an image generator performs like a slightly dumber version of Flux Dev.

### FastVideo

- FastVideo is a version of Hunyuan Video trained for lower step counts (as low as 6)
- You can get the FastVideo fp8 from Kijai <https://huggingface.co/Kijai/HunyuanVideo_comfy/blob/main/hunyuan_video_FastVideo_720_fp8_e4m3fn.safetensors>
    - Save to the `diffusion_models` folder
- Or the gguf FastVideo from city96 <https://huggingface.co/city96/FastHunyuan-gguf/tree/main>
    - Save to the `diffusion_models` folder, then load up Swarm and click the `☰` hamburger menu on the model, then `Edit Metadata`, and set the `Architecture:` field to `Hunyuan Video` (this *might* autodetect but not guaranteed so double-check it)
- Set the advanced `Sigma Shift` param to a high value around 17
- Set the Flux Guidance at a higher than normal value as well (eg 10).
- Not adjusting these values well will yield terribly distorted results. Swarm does not automate these for FastVideo currently!

### Hunyuan Image2Video

- Hunyuan Image2Video is the official image-to-video model from Hunyuan's team, install info above.
- Works like any other Image2Video model, with the same general parameter expectations as regular Hunyuan Video.
- For I2V "v1", You will want to use the Advanced -> `Other Fixes` -> `Trim Video Start Frames` parameter with a value of `4`, as the model tends to corrupt the first few frames.
- For I2V "v2" / "Fixed" version, you will need to click the `☰` hamburger menu on the model, then `Edit Metadata`, and set the `Architecture:` field to `Hunyuan Video - Image2Video V2 ('Fixed')`

### SkyReels Text2Video

- SkyReels is a finetune of Hunyuan video produced by SkyWorkAI, see their repo [here](https://github.com/SkyworkAI/SkyReels-V1)
- You can download a SkyReels Text2Video fp8 model from here <https://huggingface.co/Kijai/SkyReels-V1-Hunyuan_comfy/blob/main/skyreels_hunyuan_t2v_fp8_e4m3fn.safetensors>
    - Save to the `diffusion_models` folder
- Broadly used like any other Hunyuan Video model
- This model prefers you use real CFG Scale of `6`, and set `Flux Guidance` value to `1`
- Their docs say you should prefix prompts with `FPS-24, ` as this was trained in. In practice the differences seem to be minor.
- `Sigma Shift` default value is `7`, you do not need to edit it

### SkyReels Image2Video

- You can download a SkyReels Image2Video fp8 model from here <https://huggingface.co/Kijai/SkyReels-V1-Hunyuan_comfy/blob/main/skyreels_hunyuan_i2v_fp8_e4m3fn.safetensors>
    - Save to the `diffusion_models` folder
- Or you can select a `gguf` variant from <https://huggingface.co/Kijai/SkyReels-V1-Hunyuan_comfy/tree/main>
    - Save to the `diffusion_models` folder, reload Swarm models list, click the `☰` hamburger menu on the model, then `Edit Metadata`, and set the `Architecture:` field to `Hunyuan Video - SkyReels Image2Video`
- Use via the `Image To Video` param group
- This model prefers you use real CFG Scale of around `4` to `6`, and set `Flux Guidance` value to `1`
- Their docs say you should prefix prompts with `FPS-24, ` as this was trained in. In practice the differences seem to be minor.
- The model seems to be pretty hit-or-miss as to whether it creates a video of your image, or just "transitions" from your image to something else based on the prompt.
- The model seems to have visual quality artifacts
    - Set Video Steps higher, at least `30`, to reduce these
- `Sigma Shift` default value is `7`, you do not need to edit it

# Hunyuan Video 1.5

https://github.com/user-attachments/assets/b3605901-78ed-4f13-a065-adfbc0d63232

*(Hunyuan Video 1.5 - T2V 720p non-distilled CFG=6 Steps=20 Frames=121)*

- SwarmUI supports [Hunyuan Video 1.5 Models](https://huggingface.co/tencent/HunyuanVideo-1.5)
    - There appear to be quality issues not related to the Swarm impl, either in the model or in the upstream comfy impl.
- Downloads here <https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/tree/main/split_files/diffusion_models>
    - save to `diffusion_models` folder
    - There are variants for Text2Video vs Image2Video
        - Despite the labeled difference, both variants can equally do both text2video and image2video.
        - Also a dedicated superresolution v2v upscaler, see [below](#hunyuan-video-15-superresolution-model)
    - There are 480p and 720p variants
        - Swarm will assume all models are 720p (`960x960`). For the 480p models, you may want to edit the model metadata and set the resolution to `640x640`.
        - They are actually pretty friendly to mixing the resolution, 720p can do 480 fine and 480p can mostly do 720.
    - There are CFG Distilled and non-distilled versions
        - CFG distilled runs faster and with less vram, non-distilled is slower but MIGHT yield better quality
- The VAE is a 16x16 downsample (as opposed to most prior models using 8x8)
    - This allows HyVid1.5 to run faster than most, but with some quality reduction on small details
- **Parameters**:
    - **CFG:** `1` for Distilled, otherwise normal high CFG values, eg `6`
    - **Steps:** Normal step counts (20+)
    - **Frames:** Trained for `121` (5 seconds), shorter lengths work fine too, or longer up to 241 (10 seconds). When not specified, Swarm will default to `73` (3 seconds).
        - You can do Frames=`1` for image generation.
    - **FPS:** The model is trained for `24` fps
    - **Resolution:** Aside from the trained resolution, the models seem happy with different smaller resolutions or different aspect ratios as well.
    - **Sigma Shift:** defaults to `7`. They recommend lowering to `5` for 480p and raising to `9` on specifically `720p T2V`.
        - SuperResolution uses `2`

### Hunyuan Video 1.5 SuperResolution Model

- The SuperResolution models function equivalent to basic models, and are meant to be used as a Refiner model.
    - Save in the same folder as the rest.
    - You may need to manually edit the model metadata to architecture `Hunyuan Video 1.5 SuperResolution`
    - Probably edit model metadata to set the resolution to `1920x1080` (or approx 1:1 of `1456x1456`)
    - The SR models have "distilled" in the filename but seem to respond better to CFG=6 and make a mess at CFG=1.
- There are dedicated latent upscale models here <https://huggingface.co/Comfy-Org/HunyuanVideo_1.5_repackaged/tree/main/split_files/latent_upscale_models>
    - Save to `(SwarmUI)/Models/latent_upscale_models` (create the folder if it doesn't already exist)
    - Select the model as the *Refiner Upscale Method*
    - If you have a 720p gen, and you are using the 1080p upscale, set Refiner Upscale to `1.5`.

- Not yet supported, WIP.

# Lightricks LTX Video

![ltxv](https://github.com/user-attachments/assets/23e51754-79c6-47cd-9840-e65ec24fac1f)

*(LTX-Video 0.9.1, Text2Video, CFG=7 because 3 was really bad)*

### LTXV Install

- Lightricks LTX Video ("LTXV") is supported natively in SwarmUI as a Text-To-Video and also as an Image-To-Video model.
    - The text2video is not great quality compared to other models, but the image2video functionality is popular.
- Download your preferred safetensors version from <https://huggingface.co/Lightricks/LTX-Video/tree/main>
    - At time of writing, they have 0.9, 0.9.1, 0.9.5, and 0.9.6, each new version better than the last, but all pretty bad
    - save to `Stable-Diffusion` folder
    - The text encoder (T5-XXL) and VAE will be automatically downloaded
        - You can also set these manually if preferred
- On the `Server` -> `Extensions` tab, you'll want to grab `SkipLayerGuidanceExtension`, so you can use "STG", a quality improvement for LTXV

### LTXV Parameters

- **FPS:** The model is trained for 24 fps but supports custom fps values
- **Frames:** frame counts dynamic anywhere up to 257. Multiples of 8 plus 1 (9, 17, 25, 33, 41, ...) are required due to the 8x temporal compression in the LTXV VAE. The input parameter will automatically round if you enter an invalid value.
- **Resolution:** They recommend 768x512, which is a 3:2 resolution. Other aspect ratios are fine, but the recommended resolution does appear to yield better quality.
- **CFG:** Recommended CFG=3
- **Prompt:** very very long descriptive prompts.
    - Seriously this model will make a mess with short prompts. If you ask for `a video of a cat` you will just get a dark blur.
    - Example prompt (from ComfyUI's reference workflow):
        - Prompt: `best quality, 4k, HDR, a tracking shot of a beautiful scene of the sea waves on the beach`
        - Or Prompt: `A drone quickly rises through a bank of morning fog, revealing a pristine alpine lake surrounded by snow-capped mountains. The camera glides forward over the glassy water, capturing perfect reflections of the peaks. As it continues, the perspective shifts to reveal a lone wooden cabin with a curl of smoke from its chimney, nestled among tall pines at the lake's edge. The final shot tracks upward rapidly, transitioning from intimate to epic as the full mountain range comes into view, bathed in the golden light of sunrise breaking through scattered clouds.`
        - Negative Prompt: `low quality, worst quality, deformed, distorted, disfigured, motion smear, motion artifacts, fused fingers, bad anatomy, weird hand, ugly`
- If you installed the `SkipLayerGuidanceExtension`, Find the `Skip Layer Guidance` parameter group in advanced
    - Set `[SLG] Scale` to `1`
    - Leave `Rescaling Scale` and `Layer Target` unchecked, leave the start/end percents default
- LTX has some official tips and info on their HF page <https://huggingface.co/Lightricks/LTX-Video>

### LTXV Image To Video

- You can use the regular LTXV model as an Image-To-Video model
    - Select the LTXV model under the `Image To Video` group's `Video Model` parameter
    - Set `Video FPS` to `24` and `Video CFG` to `3`, set `Video Frames` to a higher value eg `97`
    - Pay attention that your prompt is used for both the image, and video stages
        - You may wish to generate the image once, then do the video separately
        - To do that, set the image as an `Init Image`, and set `Creativity` to `0`

### LTXV Performance

- LTXV has the best performance of any video model supported in Swarm. It is wildly fast. This comes at the cost of quality.

## Lightricks LTX Video 2

- LTX-2 is the first proper Audio+Video combo model available as open source
    - Also known as "LTXV2", "LTXAV", ...
- SwarmUI has basic support for LTXV-2 (however the model is new and has very different tech than usual, so some edge cases are weird)
    - Download the model from [Lightricks](<https://huggingface.co/Lightricks/LTX-2/tree/main>)
    - Save in `Stable-Diffusion` models folder
    - More work to be done still on fully supporting the extent of model capabilities
- LTXV-2 has a dedicated latent spatial upscaler model
    - If you want to use it, download [ltx-2-spatial-upscaler-x2-1.0.safetensors](<https://huggingface.co/Lightricks/LTX-2/blob/main/ltx-2-spatial-upscaler-x2-1.0.safetensors>)
    - save it to `(SwarmUI)/Models/latent_upscale_models`
    - Set `Refiner Upscale` to 2, select the model as the `Refiner Upscale Method` parameter, and set `Refiner Control Percentage` to 0.5. Set your base resolution to half of your target (eg 320 instead of 640).
        - The upscaler is hardlocked at 2x and will not work at any other upscale amount.
    - This is for T2V only.
    - It seems largely redundant, the model works about the same if you just don't bother using this.
- Parameters:
    - **Prompt:** LTXV really needs long prompts to accomplish anything.
        - They have [an official prompting guide](<https://ltx.io/model/model-blog/prompting-guide-for-ltx-2>) but it only covers T2V
        - I2V prompting is more akin to Wan/other model i2v prompting: describe what actions to take, what to change, what to add. Avoid redescribing the scene already present in the image.
        - LLM prompt rewrite may be necessary to get the most out of the model.
    - **CFG Scale:** The regular model uses normal CFG values such as ~4, the distilled model uses `1`.
    - **Steps:** The regular model uses normal step values, 20+. The distilled model uses `8` but works at `4`.
    - **Frames:** 8n+1 (9, 17, 25, 33, 41, 49, ...)
    - **Sampler:** Defaults to `Euler`
    - **Scheduler:** Defaults to `Normal`. With an upscale/refiner, `Linear Quadratic` may be better
    - **Negative Prompt:** Reference workflow suggests using this giant negative:
        <details>
            <summary>Giant negative</summary>
            blurry, out of focus, overexposed, underexposed, low contrast, washed out colors, excessive noise, grainy texture, poor lighting, flickering, motion blur, distorted proportions, unnatural skin tones, deformed facial features, asymmetrical face, missing facial features, extra limbs, disfigured hands, wrong hand count, artifacts around text, unreadable text on shirt or hat, incorrect lettering on cap (“PNTR”), incorrect t-shirt slogan (“JUST DO IT”), missing microphone, misplaced microphone, inconsistent perspective, camera shake, incorrect depth of field, background too sharp, background clutter, distracting reflections, harsh shadows, inconsistent lighting direction, color banding, cartoonish rendering, 3D CGI look, unrealistic materials, uncanny valley effect, incorrect ethnicity, wrong gender, exaggerated expressions, smiling, laughing, exaggerated sadness, wrong gaze direction, eyes looking at camera, mismatched lip sync, silent or muted audio, distorted voice, robotic voice, echo, background noise, off-sync audio, missing sniff sounds, incorrect dialogue, added dialogue, repetitive speech, jittery movement, awkward pauses, incorrect timing, unnatural transitions, inconsistent framing, tilted camera, missing door or shelves, missing shallow depth of field, flat lighting, inconsistent tone, cinematic oversaturation, stylized filters, or AI artifacts.
        </details>

### LTX-2.3

- LTX-2.3 is an official upgrade to LTX-2, with some higher quality and capability.
- It has (partial) compatibility with LTX-2, eg some loras will cross-apply.
- Main downloads here <https://huggingface.co/Lightricks/LTX-2.3/tree/main>
    - or FP8 download here <https://huggingface.co/Lightricks/LTX-2.3-fp8/tree/main>
    - or other FP8 and FP4 options here <https://huggingface.co/Hippotes/LTX-2.3-various-formats/tree/main>
    - Save in `Stable-Diffusion` models folder
- They have new spatial upscalers in the same main download folder, they work the same as LTX-2's upscaler does
- They also have a 'refiner distilled lora', which you apply to the dev model to simultaneously make it act like the distilled and also enhance it's capabilities as a refiner
    - That is here <https://huggingface.co/Lightricks/LTX-2.3/blob/main/ltx-2.3-22b-distilled-lora-384.safetensors>
    - It is generally attached at a weight of 0.8 for some reason, but lower weights can also make sense in some contexts
    - One officially suggested pipeline is dev model as the base, then latent upscale, then dev+this lora as a refiner
    - They also have a pipeline to run it on both base at 0.25 and refiner at 0.5
- Parameters:
    - Mostly the same as regular LTX-2
    - New prompt guide here: <https://x.com/ltx_model/status/2029927683539325332>

### LTX-2.5

- LTX-2.5 is an official upgraded to LTX-2.3, with some improvements.
- It has (partial) compatibility with LTX-2.3, eg some loras will cross-apply.
- Main downloads require accepting license here <https://huggingface.co/Lightricks/LTX-2.5> then downloading from here <https://huggingface.co/Lightricks/LTX-2.5/tree/main/diffusion_models>
    - Save in `diffusion_models` folder
- Parameters:
    - Mostly the same as regular LTX-2.3

# Wan 2.1

![wan21_14b](https://github.com/user-attachments/assets/17ace901-bc5f-48d0-ab01-ed8984a1b1dc)

*(Wan 2.1 - 14B Text2Video)*

![wan21_13b](https://github.com/user-attachments/assets/51c40a08-9a05-4553-9785-67ae4fe8b2ac)

*(Wan 2.1 - 1.3B Text2Video)*

### Wan 2.1 Install

- [Wan 2.1](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B), a video model series from Alibaba, is supported in SwarmUI.
    - Supports separate models for Text2Video or Image2Video.
- Download the comfy-format Wan model from <https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/tree/main/split_files/diffusion_models>
    - Favor the `fp8_scaled` models as the main choice, or `fp16` for the 1.3B.
    - Or Kijai's versions <https://huggingface.co/Kijai/WanVideo_comfy/tree/main> (has a lot of other variants)
    - For I2V 1.3B, you can use <https://huggingface.co/alibaba-pai/Wan2.1-Fun-1.3B-InP/blob/main/diffusion_pytorch_model.safetensors>  (rename the file when you save it to avoid confusion)
    - For Text2Video, pick either 1.3B (small) model, or 14B (large) model
    - For Image2Video, pick either 480p (640x640 res) or 720p (960x960 res) model, OR the new "Fun-Inp" models (1.3B or 14B)
        - These are not autodetected separately, 480p is assumed.
        - For 720p variant, you will want to click the `☰` hamburger menu on the model, then `Edit Metadata`, and set the `Resolution` to `960x960`
        - The 720p variant is not recommended. The 480p is actually capable of high resolutions just fine, and has better compatibility.
    - the 1.3B model is very small and can run on almost any modern GPU
    - the 14B versions are 10x larger and require around 10x more VRAM, requires nvidia xx90 tier models to run at decent speed
    - The FLF2V Model ("First-Last Frame To Video") <https://huggingface.co/Kijai/WanVideo_comfy/blob/main/Wan2_1-FLF2V-14B-720P_fp8_e4m3fn.safetensors> is an Image-To-Video model that requires an End Frame input as well
    - save to `diffusion_models`
- Or GGUF format for reduced VRAM requirements
    - For T2V 14B <https://huggingface.co/city96/Wan2.1-T2V-14B-gguf/tree/main>
    - For I2V 480p <https://huggingface.co/city96/Wan2.1-I2V-14B-480P-gguf/tree/main>
    - For I2V 720p <https://huggingface.co/city96/Wan2.1-I2V-14B-720P-gguf/tree/main>
    - save to `diffusion_models`
    - click the `☰` hamburger menu on the model, then `Edit Metadata`, and set the `Architecture` to whichever is correct for the model (eg `Wan 2.1 Text2Video 14B`)
- The text encoder is `umt5-xxl` ("UniMax" T5 from Google), not the same T5-XXL used by other models.
    - It will be automatically downloaded.
- The VAE will be automatically downloaded.

### Wan 2.1 Parameters

- **Prompt:** Standard. Supports English and Chinese text.
    - They have an official reference negative prompt in Chinese, it is not required but may help: `色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走`
        - (This is just a word spam negative "bright colors, overexposed, static, blurred details, subtitles, ..." but in Chinese. It does help though.)
- **FPS:** The original Wan 2.1 base model is trained for 16 FPS. Most variants, including Wan 2.2-5B, CausVid, Lightx2v, Lightning, etc, are trained for 24 FPS.
    - Swarm will default to 24 FPS for Wan. You must manually select 16 FPS when using the original Wan 2.1 base.
- **Resolution:** The models are trained for `832x480`, which is a 16:9 equivalent for `640x640`
    - the 14B models are trained also for `1280x720`, which is a 16:9 equivalent for `960x960`
    - Other resolutions seem to work fine. Even the 1.3B, which is not trained for 960, can technically still do 960 just with a quality drop as it gets too large.
        - As a vid2vid gen, the model seem to be very good at generating very high res directly.
    - Any aspect ratio is fine.
- **Frame Count (Length):** you can select pretty freely, different values work fine. If unspecified, will default to `81` (5 seconds if at 16 fps).
    - Use 17 for one second, 33 for two, 49 for three, 65 for 4, 81 for 5.
    - Higher frame counts above 81 seem to become distorted - still work but quality degrades and glitching appears.
    - The Text2Video models seem to favor 81 frames (5 seconds) and exhibit some signs of quality degradation at very low values, the Image2Video models are much more malleable
- **Steps:** Standard, eg Steps=20, is fine. Changing this value works broadly as expected with other models.
    - Slightly higher (25 or 30) is probably better for small detail quality
- **CFG Scale:** Standard CFG ranges are fine. Official recommended CFG is `6`, but you can play with it.
    - Image2Video models may work better at lower CFGs, eg `4`. High CFGs will produce aggressive shifts in lighting.
- **Sampler and Scheduler:** Standard, eg Euler + Simple
    - You can experiment with changing these around, some may be better than others
- **Sigma Shift:** range of 8 to 12 suggested. Default is `8`.
- **Performance:**
    - Wan 14B is pretty slow unless you have top-end hardware (4090/5090). With topend hardware and all the best speed optimizations... it's still generally going to run in the "minutes per video" range.
    - If you see generations completing but then freezing or dying at the end, the advanced `VAE Tiling` parameters may help fix that. Ignore the temporal tiling (the Wan VAE is implicitly temporally tiled).
    - The Image2Video models are much more performance-intensive than the Text2Video models
    - The lightning/causvid/lightx2v models make Wan much faster, see [the section below](#wan-causvid---high-speed-14b)
    - To run faster, use a "HighRes Fix" style setup, there's a guide to that here: <https://www.reddit.com/r/StableDiffusion/comments/1j0znur/run_wan_faster_highres_fix_in_2025/>
- **Quality:**
    - The Wan models sometimes produce glitched content on the first or last few frames - under Advanced->`Other Fixes`->you can adjust `Trim Video Start Frames` (and `End`) to a small number (1 to 4) to cut the first/last few frames to dodge this.

### Wan CausVid - High Speed 14B

- Want to generate 14B videos way faster? Here's how:
    - Pick one of the options below, and save it to your LoRAs folder. "Lightx2v" is the current best recommendation for Wan 2.1.
        - Here's the v2 version <https://huggingface.co/Kijai/WanVideo_comfy/blob/main/Wan21_CausVid_14B_T2V_lora_rank32_v2.safetensors>
        - Or the V1 version <https://huggingface.co/Kijai/WanVideo_comfy/blob/main/Wan21_CausVid_14B_T2V_lora_rank32.safetensors>
            - V1 has some visual side effects (noise pattern on the video), whereas V2 seems to have motion delay (the first couple seconds of a video have little motion, requiring longer video gens)
        - (Despite the T2V name, this works on I2V too)
        - If you care what "CausVid" means, here's where it's from: <https://github.com/tianweiy/CausVid>
        - If you want a 1.3B version, <https://huggingface.co/Kijai/WanVideo_comfy/blob/main/Wan21_CausVid_bidirect2_T2V_1_3B_lora_rank32.safetensors>
        - There's also "FusionX", a merge of multiple accel loras, that works the same in concept (but expressly favors higher res, eg 720p), find files here: <https://huggingface.co/vrgamedevgirl84/Wan14BT2VFusioniX/tree/main/FusionX_LoRa>
        - There's also the "Lightx2v" LoRA, a newer causvid variant <https://huggingface.co/Kijai/WanVideo_comfy/blob/main/Wan21_T2V_14B_lightx2v_cfg_step_distill_lora_rank32.safetensors>
    - Set up a Wan gen with 14B as normal, but also set:
        - **CFG Scale** to `1`
            - If doing I2V, set **Video CFG** to `1`
        - **Steps** to `4` for fastest generation, `8` for high quality while still fast, or `12` if you really want to ensure max quality by letting the gen take a while
            - If doing I2V, set **Video Steps** to `4`, `8`, or `12`
        - **Sampler:** can be default (Euler), but `UniPC` might be a touch better
        - **Scheduler:** not sure what's best atm, but default usually seems alright
        - **Frame Count (Length):** supports the same ranges as regular Wan, but seems to extend happily to at least 97 frames (4 seconds at 24 fps), and possibly also 121 frames (5 seconds).
            - Wan defaults to 81 in Swarm (3.3 seconds) so you may want to tweak this manually.
            - Use 25 for one second, 49 for two, 73 for three, 97 for four, 121 for five, 145 for six.
        - With Text2Video, you may want to set **Other Fixes** -> **Trim Video Start Frames** to about 8, to prevent first-frame-flash (there tends to be 2 latent frames, ie 8 real frames, in glitched quality)
    - Note you still have to consider VRAM and res/frame count, as you will still get slow gens if you exceed your GPU's VRAM capacity. The net speed will still be faster, but not as impressive as compared to when you fit your GPU properly.
    - Then generate as normal. You'll get a completed video in a fraction of the time with higher framerate quality, thanks to the CausVid lora.

### Wan For Image Generation

- You can use Wan T2V as an image generation model too!
- Just set **Text2Video Frames** to `1`
- This works for all Wan T2V variants (2.1 1.3B, 2.1 14B, 2.2 14B, 2.2 5B, ...)
- This is compatible with Lightx2v/Lightning LoRAs.
- Some parameter adjustments may be needed
    - Notably, setting **Sigma Shift** to `1` or `2` seems to improve quality significantly.
    - Wan may be overly resolution and aspect sensitive when generating images
        - For example, 3:4 or 2:3 at side length 1280 might make pretty great portraits on some Wan variants, but swap to 9:16 or to default side length on the same model and it looks terrible.

### Wan Phantom

- Wan Phantom is supported in SwarmUI.
    - It lets you add reference images to a video generation.
    - Download the phantom 14B base model here <https://huggingface.co/Kijai/WanVideo_comfy/blob/main/Phantom-Wan-14B_fp8_e4m3fn.safetensors>
        - Or as a gguf <https://huggingface.co/QuantStack/Phantom_Wan_14B-GGUF/blob/main/Phantom_Wan_14B-Q4_K_M.gguf>
        - Save to `diffusion_models`
    - It works like Wan-14B-Text2Video, but with image inputs. This is not i2v, this is a "reference" image (you prompt it for how your images get added into the video)
    - Add images to the prompt box (drag in or paste in). You can use just one, or multiple (up to 6 supposedly).
    - Your first input image determines the resolution of the input image set. 512x512 seems to be fine, 1024 is good too. Avoid very high res inputs as it will cost extra VRAM.

### Wan VACE

- Wan VACE has initial support in SwarmUI.
    - For **Reference Image** mode:
        - Select your VACE model as your regular text2video base model
        - Set the reference image as your Init Image
        - Set Creativity to 1
        - Generate as normal
    - For **Control Video** mode:
        - Not yet supported in main interface, use Comfy Workflow tab

### Wan 2.2

- Wan 2.2 is natively supported in SwarmUI
    - Wan 2.2 is better in some regards (notably photorealistic video quality), but not all, compared to Wan 2.1. Notably, it is more complicated to set up. If you're new, start with Wan 2.1, and try an upgrade to 2.2 after you're familiar with the basics.
    - You can download the standard version of the model(s) from here <https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/tree/main/split_files/diffusion_models>
        - Or, there's a collection of GGUF files here: <https://huggingface.co/collections/QuantStack/wan22-ggufs-6887ec891bdea453a35b95f3>
        - There's a **14B T2V (Text To Video)**, in a high+low noise pair
            - You're expected to run the high noise as a base and the low noise as a refiner, with:
                - **RefinerMethod** as `StepSwap`, and
                - **RefinerControlPercentage** as `0.5` (or higher if preferred, cannot go lower)
            - Reference **CFG** range is `5`
        - There's a **14B I2V (Image To Video)**, in a high+low noise pair
            - You're expected to run the high noise as a base and the low noise as a refiner
                - In the **Image To Video** params:
                    - Set the regular **Video Model** to the high noise model,
                    - and set the advanced **Video Swap Model** to the low noise model,
                    - and leave **Video Swap Percent** at `0.5` (or higher if preferred, cannot go lower)
            - Reference **CFG** range is `3.5`
            - This also supports the `Video End Frame` input to create a video that moves between two known places
            - The "Low" is very close to the original Wan 2.1, and can be ran as 2.1 just fine. "High" is a much further retune that can only do the initial ~50% of steps properly.
        - For both 14B types:
            - **FPS** is `16`, but loras or even parameter adjustments can change it to a more normal-looking `24`.
                - Swarm will default to `24`, but if your videos "feel sped up", change the FPS parameter to `16`.
            - Sigma shift may be worth experimenting with. The default is 8, but a wide range of values are functional.
                - Some users recommend `1.5` for T2V
        - There's a **5B T/I2V (single model that does both text and image to video)** as well
            - It has its own VAE. Will be autodownloaded.
            - No funky model pair like the 14b has, just a straight single model
            - Reference **CFG** is `3.5`
            - Native **FPS** of `24`
        - There are some Wan 2.2 Lightx2v models available
            - Notably this pair: <https://huggingface.co/Kijai/WanVideo_comfy/tree/main/LoRAs/Wan22-Lightning>
                - There's also an enhanced I2V Lightning High LoRA: <https://huggingface.co/Kijai/WanVideo_comfy/tree/main/LoRAs/Wan22_Lightx2v>
            - You use a separate High and Low variant together
            - There are two ways to set the pair loras...
                - Option 1: via the UI
                    - Click "Edit Metadata" on the model, find "Default Confinement", select the appropriate confinement, and hit Save
                        - For T2V high this is "Base", for T2V Low this is "Refiner", for I2V High this is "Video", for I2V Low this is "VideoSwap"
                    - Then just select both loras as normal
                - Option 2: in the prompt
                    - For T2V Use with this at the end of your prompt: `<base> <lora:Wan2.2-Lightning_T2V-A14B-4steps-lora_HIGH_fp16>   <refiner> <lora:Wan2.2-Lightning_T2V-A14B-4steps-lora_LOW_fp16>` (adapt the lora filenames to whatever specific filenames you have locally)
                        - You can use your LoRA browser tab at the top, find the LoRA, and click the `☰` hamburger menu and then `Add To Prompt`
                    - For I2V, use `<video> <lora:...i2v-high>   <videoswap> <lora:...i2v-low>` and of course use the i2v loras
                        - the I2V Lightning LoRA appears to target 16 fps
                    - Because this is wonky, once you get it working, it is recommended that you make a Preset with the Prompt set like `{value} <base> ... <refiner> ...` to make it easy to click straight into this behavior rather than doing it manually every time. You can also select the models, CFG, etc. in the preset to have it all ready in one click.
        - You can use the Wan 2.1 Lightx2v or other causvid-likes (see [CausVid Section Above](#wan-causvid---high-speed-14b)) on the Wan 2.2 14B (not on the 5B)
            - For I2V, this seems to "just work"
            - For T2V, this has some visual oddities but does still mostly work
        - Wan 2.2 has an official prompting guide book: <https://alidocs.dingtalk.com/i/nodes/EpGBa2Lm8aZxe5myC99MelA2WgN7R35y>

# MiniMax H3

https://github.com/user-attachments/assets/f20a2d4c-a667-47e1-9da8-82b3e1d55792

*(The test prompt is frankly too easy for H3! Note the prompt doesn't specify audio so the video produced nonsense. This is a prompt issue not a model bug.)*

- The [MiniMax H3](<https://modelscope.cn/models/MiniMax/MiniMax-H3>) (Hailuo 3) family of video models is supported in SwarmUI!
- It comes in two primary flavors: "FL2AV", "Ref2AV"
    - FL2AV (First/Last Frame to Audio/Video) does text2video, image2video, and first/last frame to video
        - Download here: [Comfy-Org/MiniMax-H3: FL2VA Pruned int8](<https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors>)
    - Ref2AV (Omni-reference to video) also does text2video, and allows input of text, video, image, audio, as references to include somewhere within a video
        - Download here: [Comfy-Org/MiniMax-H3: Ref2VA Pruned int8](<https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors>)
    - There is also an unofficial hybrid mix that can kinda do both: [smhfacct/H3-hybrid-models](<https://huggingface.co/smhfacct/Minimax-H3-fl2va-ref2va-hybrid-models/blob/main/minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors>)
    - There are also Turbo loras (8 step and 4 step) available here: [lightx2v/minimax-h3-turbo](<https://huggingface.co/lightx2v/Minimax-h3-Turbo/tree/main>)
- It uses Qwen3 VL 32B as a text encoder, Swarm will automatically download an fp4 (16GB) version of it.
- It has a unique video VAE and a unique separate audio VAE. These will be automatically downloaded for you.
    - The video VAE encodes 2 latents for frameCount=5, and then +5 latents for each 17 additional frames.
- **Parameters:**
    - **Presets:** with this model selected, `Resolution Preset` (in Resolution) and `Sampling Preset` (above `Steps`) offer ready-made values, including Turbo LoRA and FastH3 settings. A Turbo LoRA still has to be selected by you.
    - **Prompt:** Works best with long proper LLM prompts, but short ones still go fine
        - The model generates audio, so remember to prompt for what the audio should be
        - You can prompt for multiple shots at different times in the video and it will work
        - [Base Guide Here](<https://modelscope.cn/models/MiniMax/MiniMax-H3/file/view/master/docs%2FVIDEO_PROMPT_WRITING_GUIDE_base_en.md?status=1>) and [Ref Guide Here](<https://modelscope.cn/models/MiniMax/MiniMax-H3/file/view/master/docs%252FVIDEO_PROMPT_WRITING_GUIDE_ref_en.md?status=1>)
        - For verbal speech, use this format `<d>[English] something to say here</d>`
        - Identify speakers with the subject marks `(S1)`, (and `(S2)` and etc). or combine them eg `(S1,S2)`
        - The keys in their structured format eg `non_diegetic_music: ` are useful for separating parts of the prompt.
        - They use very long complex example prompts with a structured format. See below for a simple text2video example
            <details>
                <summary>Click to view example prompt</summary>
            
            ```text
            integrated_multimodal_description:
            [Shot 1] Cinematic, medium wide shot, pushing in slowly. In the cavernous, dimly lit bridge of a starship, sleek metallic consoles with glowing amber displays flank a massive, curved observation window. A female captain, in her late 40s with an athletic build and short silver-streaked black hair, stands in the center midground. She wears a structured, high-collared dark navy military tunic with silver chest insignias. Her back is to the camera, silhouetted against the cool, ambient starlight pouring through the thick glass. She stands perfectly still with her hands clasped tightly behind her back. Outside the window, a massive armada of jagged, dark grey dreadnoughts hovers in tight formation against a deep purple space nebula. The fleet's massive rear thrusters begin to glow with an intense, escalating bright blue light.
            [Shot 2] At 00:04.500, the camera cuts to a close-up of the captain's face and shakes strongly. The brilliant blue-white light from the fleet's gathering energy reflects vividly in her dark eyes. Suddenly, a blinding white flash floods through the window, completely washing out the background as the fleet jumps to hyperspace. The sheer spatial force violently jolts the bridge, causing the captain from Shot 1 to stagger slightly forward, her shoulders tensing as she visibly braces herself against the physical tremors. As the intense white light fades abruptly, leaving only the dim, empty expanse of the purple nebula reflected on her starkly lit skin, her jaw clenches, and she slowly closes her eyes in the newly emptied space.
            overall_soundscape: A low, resonant hum of the ship's ambient life support systems serves as the baseline, soon drowned out by an audible, escalating, high-pitched electronic whine as the fleet outside charges its hyperdrives. A massive, deafening, bass-heavy boom and sharp crackle erupts during the blinding flash, accompanied by the loud metallic creaking, rattling, and deep thuds of the bridge's bulkheads vibrating under immense physical stress. The intense roaring impact then cuts abruptly back to a hollow, echoing room tone, leaving only the faint, steady hum of the isolated bridge.
            non_diegetic_music: Cinematic space-opera orchestral score, slow tempo, featuring a solitary, mournful French horn melody over deep, sustained string dissonances that build rapidly in volume and intensity, swelling to a massive orchestral peak before snapping immediately into silence right after the jump.
            ```
            </details>
        - See below for an example for the ref model.
            <details>
                <summary>Click to view example prompt</summary>

            ```text
            subject_definitions:
            <Subject 1> is the young man with short wavy blonde hair, wearing a bright pink suit jacket, matching pink trousers, an unbuttoned white shirt, and silver rings, holding a small black lamb in his arms in <Video 1>.
            <Video 1> is the source video for the editing task.
            <Audio 1> is the synchronized audio track of <Video 1>, providing the background music.
            <Audio 2> is the voice timbre reference for <Subject 1>'s voice, containing a spoken male voiceover.

            summary:
            [video editing + audio reference + audio reuse] The target video is an edited version of <Video 1>. <Subject 1>, wearing a bright pink suit and holding a black lamb, stands in a grassy field with other white lambs in the background. The edit animates <Subject 1>'s face to speak the user-provided dialogue. <Audio 1> is partially reused as the continuous background music, while the target references the calm male voice timbre of <Audio 2> for <Subject 1>'s spoken lines.

            retention_analysis:
            <Subject 1> (appears in [Shot 1]): fully_preserved - the man retains his identity, wavy blonde hair, pink suit, white shirt, accessories, and the black lamb he holds, with his mouth newly animated to speak.
            <Video 1> (source video editing): fully_preserved - the original camera framing, warm golden hour lighting, grassy hill setting, and background white lambs are maintained while the central character is edited.
            <Audio 1>: partially_copy - the atmospheric background music from <Audio 1> is reused in the target video, mixed beneath the newly added spoken dialogue.
            <Audio 2>: reference - the target audio references the male voice timbre from <Audio 2> to generate <Subject 1>'s spoken dialogue.

            detailed_description:
            The target video is in realistic photographic style.
            [Shot 1] The shot begins from the source <Video 1>, showing <Subject 1>, a young man with short wavy blonde hair, wearing a bright pink suit jacket, matching pink trousers, and a casually unbuttoned white shirt. He stands confidently in a sunlit green pasture, gently holding a small black lamb securely in his arms. The warm, golden hour lighting casts soft shadows across his face and the bright pink fabric of his suit. Behind him, several white lambs stand and graze on the rolling grassy hill against a clear, pale blue sky. The atmospheric background music from <Audio 1> plays continuously throughout the scene. <Subject 1> physically speaks, his mouth movements naturally syncing to the new dialogue, with his voice timbre referencing the calm male delivery from <Audio 2>. Looking thoughtfully forward, <Subject 1> (S1) speaks softly, <d>[English] Follow the wind, live free.</d> As he delivers the line, he subtly shifts his weight, cradling the resting black lamb while the camera slowly pushes in. <Subject 1> (S1) continues his thought, <d>[English] Leave worries behind, enjoy the moment.</d> Exactly as his voice stops, his lips meet in a relaxed, peaceful smile, and his jaw ceases speaking motion. He then turns his gaze slightly away toward the horizon, gently stroking the black lamb's fleece with his fingers as the camera holds on this tranquil, sunlit state through the end of the video.

            overall_soundscape:
            The soundscape consists of the continuous, atmospheric background music from <Audio 1>, overlaid with the clear, calm male dialogue spoken by the main character, referencing the voice timbre of <Audio 2>.

            non_diegetic_music:
            The atmospheric, sustained background music from <Audio 1> is reused as the continuous score, playing quietly beneath the spoken dialogue.
            ```
            </details>
    - **Frames:** The model targets 24FPS and supports up to 15 seconds, so 362 is the max frame count. Inputs will automatically round up to the next valid framecount.
        - It uses the formula `5 + 17n` as the valid latent range. So: 5, 22, 39, 56, 73, 90, 107, 124, ...
        - `22` for 1 second, `124` for 5 seconds, `243` for 10 seconds, `362` for 15 seconds.
    - **CFG Scale:** Use `1`.
    - **Steps:** Normal step counts like `20`. If you need speed, even `10` steps can often be enough (especially with a refiner).
    - **Sampler:** Defaults to `res_multistep`, works well, common alternatives might not
    - **Scheduler:** Default (`simple`) is fine
    - **Resolution:** Seems highly adaptable to a wide range. Any aspect ratio is fine, keep side length between about `512` to `1536`, you can go past to eg `2048` with some degradation as you get too high or too low
    - **Audio Silent Prefix Duration**: This parameter was added because H3 often adds stray noises at the start of a clip due to a mistake in its training. Even a small value, like `0.1`, can suffice to tell the model we want a video to start quietly (and then add audio per the prompt after).

### MiniMax H3 Image To Video

The "FL2VA" model is used for basic image-to-video. Works like any other image2video model (see [Beginner's Guide - Generate Videos With SwarmUI](<https://github.com/mcmonkeyprojects/SwarmUI/discussions/716>)) and supports the "Video End Image" input as well. Remember that the model wants to add audio, so prompt accordingly.

### MiniMax H3 Reference Model Usage

When using the reference model, you can attach images freely (up to a max of 10) to the prompt box. In the prompt you can type something like `The person in <Picture 1>` to reference your first picture (and naturally, `<Picture 2>` for the next, etc.).

You can also attach audio files freely (up to a max of 3). In the prompt you can type something like `She has the voice from <Audio 1>` to reference the audio.

You can also attach video files freely (up to a max of 3). In the prompt you can type something like `Match the motion displayed in <Video 1>` to reference the video.

If you want to use the audio from a video file, click the `☰` hamburger menu on the attached video and click `Split Audio`.

Prompt inputs all are labeled eg `Img 1: ...`, these numbers correctly correspond to the number in eg `<Picture 1>`.

Note that the Ref model crunches its inputs a bit (they pass through the text encoder) so quality will suffer compared to use FL2VA with a dedicated first frame.

### MiniMax H3 Optimizations

With a MiniMax H3 model selected, the `Advanced Video` parameter group shows an `Install H3 Optimizations` button. This installs the third-party [Zironic/H3-Optimizations](<https://github.com/Zironic/H3-Optimizations>) ComfyUI custom nodes (ComfyUI restarts after the install).

Once installed, an `H3 Optimizations` group appears inside `Advanced Video` (switch the group on to use it):

- **H3 Memory Optimization** lowers peak VRAM without intentionally changing results. The defaults are recommended. Advanced options: Attention Memory Mode (`Lower VRAM (slower)` saves more), Precision Mode, QKV Streaming, and Activation Chunk Rows.
- **H3 Sparse Attention** is faster (especially for long videos) but is a deliberate quality tradeoff. Start with the default `0.15` video budget and the Denser Early Ramp. The advanced sparse options (backend, token order, per-head budgets, early/late schedules) switch to the advanced node when any of them is enabled.

These apply to the main model and also to H3 used as the video model of Image To Video. Not covered: the pack's `H3 VSA Attention (FastH3)` and `H3 AIMDO Residency Limiter` nodes (VSA-trained checkpoints and diagnostics only), and MiniMax H3 Image models.

### MiniMax H3 Extender (Long Videos)

With a MiniMax H3 model selected, click `Install H3 Extender` under `Advanced Video`, then switch on the `H3 Extender` group and set the total length.

- The video is built clip by clip with [MiniMax H3 Extender](<https://github.com/tritant/ComfyUI_MiniMax_H3_Extender>), each clip continuing the previous one's motion. Use a Ref2VA model.
- Steps, resolution, sampler, seed, LoRAs, and attached images/videos/audio apply. CFG and negative prompt do not. With no prompt images, the Init Image is used as `<Picture 1>`.
- Optional per-clip prompts are separated by lines of `---`.
- With `OpenH3 IR` also on, the `H3 Extender Shot Per Clip` option (off by default) splits your prompt into one part per clip and writes a separate shot brief for each. The model first fixes one description of the subjects, setting, lighting and music that every clip shares, and each clip is told how the one before it ended. This is one writing step per clip, so it is slow on a CPU model.
- Pinned to a reviewed commit. Its RelayVSR, FaceRefine and Latent Refine options download extra models, and are left off by SwarmUI.

### MiniMax H3 OpenH3-IR

[OpenH3-IR](<https://github.com/ruashots/open-h3-ir>) rewrites a plain prompt plus its references into the structured brief H3 is built to read. With a MiniMax H3 model selected, click `Install OpenH3-IR` under `Advanced Video`, then switch on the `OpenH3 IR` group.

- It needs a language model on the same machine. `Set up local CPU LLM` in the group installs the newest llama.cpp CPU build, and `Download default model` fetches Qwen3-VL 4B (about 3 GB). The server is started automatically when `OpenH3 IR LLM URL` is left empty.
- To use your own GGUF with the built-in server, set `OpenH3 IR Model Path`; an `mmproj` file in the same folder is picked up automatically. OpenH3-IR was developed with Qwen3.6 27B (4-bit, vision), which is much slower on CPU than the default.
- `OpenH3 IR Use GPU` runs the built-in model on your NVIDIA card with [Strata-Laminated](<https://github.com/frostyautumnleaf/Strata-Laminated>) instead. `Set up local GPU LLM` downloads its source and builds the Qwen4 engine and GPU picture reader (Linux, CUDA toolkit, CMake, Ninja, a C++ compiler, git, Python 3.10+). Strata runs Qwen4-35B-A3B only, so set `OpenH3 IR Model Path` to its `.gguf` (the first file, if split), with the `mmproj` file beside it for pictures. The first use of a model prepares a small index of it. ComfyUI's models are unloaded while the brief is written and Strata unloads afterwards, so only one of them holds video memory at a time. This does not apply to your own server, or to other ComfyUI backends on the same card.
- `OpenH3 IR Min Image Tokens` (default 1024) and `OpenH3 IR Max Image Tokens` (default 4096) set how many tokens the built-in model reads each attached picture, and each frame it looks at of an attached video, with: smaller ones are scaled up to the minimum and larger ones down to the maximum. More tokens keep more detail (small text, faces) but are slower, on the CPU most of all, and with `OpenH3 IR Use GPU` a higher maximum takes more video memory. They apply to models that read pictures at any size (like Qwen-VL), and changing them restarts the built-in server.
- Or use your own server (Ollama, LM Studio...), with vision support if you attach pictures or videos. SwarmUI only allows `127.0.0.1`/`localhost` addresses.
- Attached prompt images, videos, and audio are sent as references. With none attached, the Init Image and Video End Image are sent as first and last frames.
- To swap someone in a video for someone in a picture, attach both, set `OpenH3 IR Image Role` to `Replaces someone in the video`, and prompt for the swap (eg `Replace the man with the woman in the picture`). The first video is then treated as the clip to edit, whatever `OpenH3 IR Video Role` says. Name who to replace in `OpenH3 IR Replaces` if the clip has more than one of that kind, or if the picture is a different kind of thing (eg a robot for a man). H3 redraws the whole video, so set the frame count and size to match the clip: click the `☰` hamburger menu on the attached video and `Use Frame Count And Size` does both (the frame count comes from the video's length at the `Video FPS`, and goes into `Text2Video Frames`, or into `Video Frames` if only that one is on; the aspect ratio becomes `Custom` with the video's own width and height, eg a 960x544 clip gives 960x544. If the model needs a multiple of its resolution step, like 32 for H3, and the video's size is not one, you get the size within one step of each side of the video's that has the closest aspect ratio, eg 1280x720 gives 1312x736 and 1920x1080 gives 1888x1056). You can attach several pictures of the newcomer (other angles, poses, close-ups): they are all treated as the same one.
- Selected LoRAs are described to the language model: the trigger phrase where SwarmUI detects one (it is also placed in the brief word for word, in the opening style sentence), and otherwise the LoRA's description and usage hint. A trigger that OpenH3-IR's own checks would reject in that sentence (one with a double quote, a curly quote, or wording that makes the sentence read as malformed, like `with Capitals` or `in style`) is only told to the language model instead, and the ComfyUI log says so.
- `@speaks("...")` in the prompt locks a line of dialogue word for word. Video references need `ffmpeg` installed.
- The compiled brief is saved as the `Prompt` in the video's metadata (your own text is kept as `original_prompt`, which `Reuse Parameters` restores), and printed in the ComfyUI log.
- The third-party pack is pinned to a reviewed commit and `open-h3-ir==0.4.1`. Its own ComfyUI nodes also work in the Comfy Workflow tab, under the same local-only restriction.

### MiniMax H3 Guide

The [MiniMax H3 Guide](<https://github.com/ethanfel/ComfyUI-MiniMax-H3-Guide>) is an alternative to OpenH3-IR (the two groups cannot be on together, switching one on switches the other off). Instead of asking a language model to write the brief, it compiles your prompt and references with its own Plan v2 rules, which assign the `<Subject N>`, `<Picture N>`, `<Video N>` and `<Audio N>` labels, check the timing and routing, and write the structured prompt. Optionally, the video model's own text encoder then writes more detail into it. With a MiniMax H3 model selected, click `Install MiniMax H3 Guide` under `Advanced Video`, then switch on the `MiniMax H3 Guide` group.

- It needs no language model server, and no extra Python packages. The pack is under the GPL-3.0 and is installed separately, nothing of it is bundled with SwarmUI. It is pinned to a reviewed commit.
- The video must be 107 to 362 frames long (4.5 to 15 seconds), in steps of 17 (so 124 frames, 5.2 seconds, is fine). It does not work with the H3 Extender yet.
- Attached prompt images, videos and audio are the references, with the same limits as H3 itself (9 pictures, 3 videos, 3 audio clips, 12 in all). Their numbers in the prompt follow the order they are attached in. Set what they are for with `MiniMax H3 Guide Image Role`, `Video Role` and `Audio Role`, and name them in `MiniMax H3 Guide Reference Names` (pictures first, then videos, then audio, separated by commas) so the compiled prompt can call them something better than `subject 1`. With none attached, the Init Image and Video End Image are the exact first and last frames.
- To swap someone in a video for someone in a picture, set the image role to `Replaces someone in the video`, name who to replace in `MiniMax H3 Guide Replaces`, and choose how much of them is replaced in `MiniMax H3 Guide Replacement`. The first video is then the clip to edit. Further pictures with that role count as the same newcomer.
- A video used as `Motion or action to copy` is given to the first picture with the role `Who or what appears`. An audio clip used as a `Voice to match` needs such a picture too, and a line for it to say, written `@speaks("...")` in the prompt (also set `MiniMax H3 Guide Language`, if it is not English). A line from `@speaks("...")` is spoken on screen by the first picture with that role, or by a narrator when there is none, in the shot it was written in. The quoted line leaves the prose, so write it as a sentence of its own, eg `She turns. @speaks("It is finally raining.")`.
- Start a new shot with a line of `---`, optionally with the second it starts at, eg `--- 3.5`. Shots without a time are spread evenly. With no such line, the whole prompt is one shot. `MiniMax H3 Guide Camera` gives the first shot a camera direction.
- Selected LoRAs' trigger phrases are put in front of `MiniMax H3 Guide Style`, which the Guide keeps as it is. A trigger that the Guide's checks reject (eg one with a double quote) is left out and the ComfyUI log says so.
- The compiled prompt is saved as the `Prompt` in the video's metadata (your own text is kept as `original_prompt`), and printed in the ComfyUI log together with the Guide's own report.

##### MiniMax H3 Guide Prompt Enhancement

Switch on `MiniMax H3 Guide Enhance` and the Guide's Structured Prompt Enhancer writes more detail into the compiled prompt with the same Qwen3-VL text encoder the video model uses. The labels, roles, retention, timing and dialogue always stay as compiled: the Guide rebuilds and checks the prompt, and falls back to the compiled one if the writer's answer is unusable (the ComfyUI log says when that happens). `MiniMax H3 Guide Enhance Mode` chooses between `Intent-locked expansion`, which keeps your words and only adds compatible details, and `Creative expansion`. `MiniMax H3 Guide Look At References` lets it look at the pictures and sampled video frames too. LoRA descriptions are given to it as notes.

MiniMax H3's normal text encoder only holds the first 50 layers of Qwen3-VL-32B, which are enough for conditioning but cannot write text. For enhancement it needs the generation tail: layers 50 to 63, the final norm and the language head, in a separate `.safetensors` file.

1. Get the tail file, eg `qwen3vl_32b_minimax_h3_generation_tail_50_63_int8_convrot.safetensors` from [ethanfel/Qwen3-VL-32B-Ultra-Heretic-MiniMax-H3-ComfyUI-INT8-ConvRot](<https://huggingface.co/ethanfel/Qwen3-VL-32B-Ultra-Heretic-MiniMax-H3-ComfyUI-INT8-ConvRot>) on Hugging Face, and put it in `Models/clip`, for example in a `MiniMax-H3` folder. SwarmUI does not download it for you.
2. Refresh the models, switch on `MiniMax H3 Guide Tail`, and pick the file.
3. Generate. The connected H3 text encoder (layers 0 to 49, the embeddings and the vision tower) is reused as it is. The Guide loads layers 50 to 63 and the head only while it writes, then unloads them again. The text encoder is not changed, and the same one goes on to encode the final prompt.

If the text encoder is already a complete Qwen3-VL or Qwen3.5 model that can write text, leave `MiniMax H3 Guide Tail` off: the Guide then uses its normal generation. Switching on `MiniMax H3 Guide Enhance` with the 50 layer encoder and no tail stops with an error that says so, rather than quietly using the unenhanced prompt. The Guide says that DynamicVRAM can stream the 32B model, that running it in under 32 GB depends on the hardware and may be slow, and that DynamicVRAM should stay enabled: `--highvram` and `--gpu-only` defeat the low-VRAM path.

##### MiniMax H3 Guide Prompt Enhancement On Several GPUs

By default the enhancement runs on one GPU, and a 32B model that does not fit in its memory writes slowly. If you have several Nvidia GPUs (Linux only for now), all of them can write it together, which is far faster:

1. Turn on the `Multi-GPU generation` switch at the top of the parameter sidebar (see [Using More GPUs](/docs/Using%20More%20GPUs.md)).
2. Click `Set up multi-GPU enhancement` in the `MiniMax H3 Guide` group, once. This builds a small engine from [Strata](<https://github.com/frostyautumnleaf/strata-autumn-edition>) on your machine, which needs the CUDA toolkit, CMake, Ninja, a C++ compiler and git.
3. Generate as usual, with `MiniMax H3 Guide Enhance` on and the `MiniMax H3 Guide Tail` picked.

- Measured on three RTX 3060 12 GB, for one prompt with nine pictures and a video attached: the whole Guide step took 16 seconds, and 698 seconds the normal way on one GPU. With `MiniMax H3 Guide Look At References` on, it took 36 seconds (not measured on one GPU).
    - That is with the text encoder's files still in RAM from an earlier use. When they had to be read from a SATA SSD again, the step took 74 seconds, 58 of them loading. The video model can push the files out of RAM, so expect this for the next video too, unless you have RAM to spare.
- It reads the same text encoder and tail files that ComfyUI uses. No model is downloaded, converted or copied.
- The GPUs together need about 30 GB of free video memory for the model, plus about 1 GB each. While it writes, ComfyUI's models are unloaded from the GPUs, and they load again afterwards.
- The wording differs from what one GPU would write with the same seed, because the engine draws its own random numbers. The sampling settings mean the same.
- If it cannot be used (not set up, too little video memory, LoRAs on the text encoder, or an int8 file it cannot read), the Guide writes on one GPU as before, and the ComfyUI log says why.

### MiniMax H3 Image Generation

You can generate images with MiniMax H3 in Swarm by just setting Frames to `2`. This similar to other video models, with a key exception: H3 will actually generate 5 frames, and then discard 4. While direct single-frame generation is possible in H3, quality suffers severely as it is not a trained case.

Alternately, you can download this community VAE for direct image support: [Mamad8/MiniMax-H3-Image-VAE](<https://huggingface.co/Mamad8/MiniMax-H3-Image-VAE/tree/main>), and then generate with Frames set to `1` and this VAE selected. This will truly natively generate 1 latent for 1 image frame.

You can use the Ref model this way to do image editing. Note that quality will be poor compared to proper dedicated image models.

This is not optimal. Quality is messy, and it of course adds motion artifacts. They have said they plan to release an actual dedicated Image model in the future as well.

# Obscure Model Redirection

### Stable Video Diffusion
### Genmo Mochi 1 (Text2Video)
### NVIDIA Cosmos
### Kandinsky 5

These obscure/old/bad/unpopular/etc. models have been moved to [Obscure Model Support](/docs/Obscure%20Model%20Support.md#video-models)

<br><br><br><br><br><br><br><br><br><br><br><br><br><br><br>
