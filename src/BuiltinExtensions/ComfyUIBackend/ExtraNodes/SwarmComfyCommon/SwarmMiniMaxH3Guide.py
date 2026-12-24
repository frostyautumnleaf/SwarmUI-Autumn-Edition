"""MiniMax H3 Guide as an alternative to OpenH3-IR: compiles the prompt and its references with the Guide's own Plan v2 nodes.

The Guide (https://github.com/ethanfel/ComfyUI-MiniMax-H3-Guide) is a separately installed node pack under the GPL, so none of its code is copied here.
This node only drives its nodes through ComfyUI's node registry, in the order its documentation gives: Project Setup, references, Shots, Prompt Merge,
and then optionally its Structured Prompt Enhancer, which writes with the video model's own text encoder (plus a temporary generation tail, when that encoder
only holds the first 50 layers).
"""
import contextlib
import importlib
import json
import re

# SwarmUI's syntax for a line that someone in the video says word for word.
SPEAKS = re.compile(r'@speaks\(\s*"((?:[^"\\]|\\.)*)"\s*\)')
# A line of three or more dashes starts the next shot, optionally followed by the second it starts at: '--- 3.5'.
SHOT_BREAK = re.compile(r"^[ \t]*-{3,}[ \t]*(\d+(?:\.\d+)?)?[ \t]*s?[ \t]*$")

NO_CHOICE = "Auto for this relationship"
NO_CONTENT = "Choose visible content type"
CONTENT_TYPES = {
    "subject": "Identity or appearance",
    "object": "Object, prop, clothing, interface, or visual effect",
    "scene": "Scene or environment",
    "style": "Visual style",
    "pose": "Pose, expression, action, or motion",
}
IMAGE_ROLES = {"first_frame": "Exact first frame", "last_frame": "Exact last frame"}
VIDEO_ROLES = {
    "edit_source": "Source video to edit",
    "continue": "Source video to continue",
    "motion": "Motion or action reference",
    "camera": "Camera, cuts, rhythm, or temporal-structure reference",
}
AUDIO_ROLES = {
    "voice": "Voice timbre and delivery",
    "bgm": "Background-music style",
    "beat": "Beat or rhythm",
    "sfx": "Sound-effect texture",
    "inspiration": "Broad audio inspiration",
    "copy": "Copy complete signal",
}
REPLACE_POLICIES = {
    "identity": "Replace identity; keep source body and wardrobe",
    "identity_body": "Replace identity and body; keep source wardrobe",
    "complete": "Replace complete referenced appearance including wardrobe",
}
PROMPT_STYLES = ["Full structured prompt", "Compact low-token prompt"]
ENHANCEMENT_MODES = ["Intent-locked expansion", "Creative expansion"]
VISUAL_ANALYSIS = ("Text metadata only (no visual analysis)", "Analyze reference images and sampled video")
MAX_IMAGES, MAX_VIDEOS, MAX_AUDIOS = 9, 3, 3
MAX_TRIGGER_CHARS = 200


def guide_node(name: str):
    """The Guide's node class of this name, from ComfyUI's registry."""
    import nodes
    cls = nodes.NODE_CLASS_MAPPINGS.get(name)
    if cls is None:
        raise RuntimeError(f"The MiniMax H3 Guide node '{name}' is not loaded. Install 'MiniMax H3 Guide' from SwarmUI's video options (or update it), then restart ComfyUI.")
    return cls


def call_guide(name: str, **inputs):
    """Runs one of the Guide's nodes and returns its outputs as a tuple."""
    cls = guide_node(name)
    result = getattr(cls(), cls.FUNCTION)(**inputs)
    if isinstance(result, dict) and "result" in result:
        result = result["result"]
    return tuple(result)


def split_shots(prompt: str, seconds: float):
    """Splits a prompt at its shot break lines. Returns (texts, cut times), where the first cut is 0 and shots without a given time are spread evenly."""
    texts, cuts, current = [], [0.0], []
    for line in prompt.splitlines():
        match = SHOT_BREAK.match(line)
        if match:
            texts.append("\n".join(current).strip())
            current = []
            cuts.append(float(match.group(1)) if match.group(1) else None)
        else:
            current.append(line)
    texts.append("\n".join(current).strip())
    if len(texts) == 1:
        return texts, cuts
    if not all(texts):
        raise ValueError("MiniMax H3 Guide: a shot break ('---') has no text on one side of it. Write a description for every shot.")
    cuts = [round(seconds * index / len(texts), 3) if cut is None else cut for index, cut in enumerate(cuts)]
    return texts, cuts


def lora_triggers(loras: str):
    """The trigger phrases and a note about the LoRAs on the video model, from the JSON list that SwarmUI sends."""
    try:
        entries = json.loads(loras or "[]")
    except ValueError:
        return [], ""
    triggers, lines = [], []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "a LoRA").strip()
        trigger = re.sub(r"\s+", " ", str(entry.get("trigger") or "")).strip()
        description = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", str(entry.get("description") or ""))).strip()
        usage = re.sub(r"\s+", " ", str(entry.get("usage") or "")).strip()
        if trigger and len(trigger) <= MAX_TRIGGER_CHARS and '"' not in trigger and trigger not in triggers:
            triggers.append(trigger)
        parts = [f"{name}"]
        if trigger:
            parts.append(f"trigger words: {trigger}")
        if description:
            parts.append(description[:400])
        if usage:
            parts.append(f"usage: {usage[:200]}")
        if len(parts) > 1:
            lines.append("- " + "; ".join(parts))
    note = ""
    if lines:
        note = ("The video model has these LoRAs applied. Their trigger words are already part of the global visual style, which is locked, so keep them in the style "
                "and never change their letters. Use the descriptions only to choose fitting details.\n" + "\n".join(lines))
    return triggers, note


def reference_name(asset: dict, fallback: str) -> str:
    """The name the plan gives a reference: the one typed for it, or a plain one."""
    return re.sub(r"\s+", " ", str(asset.get("name") or "")).strip() or fallback


def build_plan(prompt, frames, visual_style, soundscape, music, assets, media, replaces="", replace_policy="identity", language="English", camera="", triggers=()):
    """Builds the Guide's Plan v2 for this prompt and its references. Returns the plan and the number of shots that were written."""
    from collections import Counter
    frames = int(frames)
    if frames < 107 or frames > 362 or (frames - 5) % 17:
        raise ValueError(f"MiniMax H3 Guide: {frames} frames is not a length MiniMax H3 can make. It takes 107 to 362 frames in steps of 17 (4.5 to 15 seconds); 124 frames is 5.2 seconds.")
    seconds = frames / 24
    if not (prompt or "").strip():
        raise ValueError("MiniMax H3 Guide needs a prompt to describe the video.")
    texts, cuts = split_shots(prompt, seconds)
    # The lines to say word for word leave the prose and become dialogue events of the shot they were written in.
    shot_lines = [SPEAKS.findall(text) for text in texts]
    texts = [re.sub(r"[ \t]{2,}", " ", SPEAKS.sub("", text)).strip() for text in texts]
    if not all(texts):
        raise ValueError("MiniMax H3 Guide: every shot needs a description besides its @speaks lines.")
    spoken = [line for lines in shot_lines for line in lines]
    style = ", ".join([*triggers, visual_style.strip() or "cinematic, live-action"])
    plan = call_guide("MiniMaxH3PlanV2ProjectSetup", initial_prompt=" ".join(texts), frame_count=frames, visual_style=style,
                      overall_soundscape=soundscape, non_diegetic_music=music.strip() or "N/A", fps=24)[0]
    images = [a for a in assets if a.get("kind") == "image"]
    videos = [a for a in assets if a.get("kind") == "video"]
    audios = [a for a in assets if a.get("kind") == "audio"]
    if len(images) > MAX_IMAGES or len(videos) > MAX_VIDEOS or len(audios) > MAX_AUDIOS or len(images) + len(videos) + len(audios) > 12:
        raise ValueError("MiniMax H3 can take at most 9 pictures, 3 videos and 3 audio clips, and 12 references in all.")
    counts = Counter()
    subjects = []
    replacing = None
    handles = {}
    for index, asset in enumerate(images):
        role = asset.get("role", "subject")
        tensor = media["image"][index]
        if role in IMAGE_ROLES:
            plan = call_guide("MiniMaxH3PlanV2ImageReference", h3_plan=plan, image=tensor, image_use=IMAGE_ROLES[role], reference_name=reference_name(asset, role.replace("_", " ")),
                              description=str(asset.get("description") or ""), content_type=NO_CONTENT, subject_name="", retention=NO_CHOICE, shot_scope="", transfer_target_subject="")[0]
            continue
        replacement = role == "replacement_subject"
        content = "subject" if replacement else role
        if content not in CONTENT_TYPES:
            raise ValueError(f"MiniMax H3 Guide: unknown picture role '{role}'.")
        counts[content] += 1
        name = reference_name(asset, f"{content} {counts[content]}")
        view = replacement and replacing is not None
        if view:
            # Further pictures of the newcomer are other views of the same subject.
            counts["view"] += 1
            name, label = replacing, f"{replacing} view {counts['view'] + 1}"
        else:
            label = name
        plan = call_guide("MiniMaxH3PlanV2ImageReference", h3_plan=plan, image=tensor, image_use="Define reusable visible content", reference_name=label,
                          description=str(asset.get("description") or ""), content_type=CONTENT_TYPES[content], subject_name=name, retention=NO_CHOICE,
                          shot_scope="", transfer_target_subject="")[0]
        if content == "subject" and not view:
            subjects.append(name)
        if replacement and replacing is None:
            replacing = name
    for index, asset in enumerate(videos):
        role = asset.get("role", "subject")
        tensor = media["video"][index]
        if role in VIDEO_ROLES:
            if role == "motion" and not subjects:
                raise ValueError("MiniMax H3 Guide: a video used as a motion reference needs a picture with the 'Subject' role, for the motion to be given to.")
            out = call_guide("MiniMaxH3PlanV2VideoReference", h3_plan=plan, video_frames=tensor, video_use=VIDEO_ROLES[role], reference_name=reference_name(asset, f"{role.replace('_', ' ')} video"),
                             description=str(asset.get("description") or ""), source_fps=24.0, content_type=NO_CONTENT, subject_name="", target_subject=subjects[0] if role == "motion" else "",
                             retention=NO_CHOICE, shot_scope="")
        elif role in ("subject", "scene", "object", "style", "pose"):
            counts[f"video {role}"] += 1
            name = reference_name(asset, f"{role} video {counts[f'video {role}']}")
            out = call_guide("MiniMaxH3PlanV2VideoReference", h3_plan=plan, video_frames=tensor, video_use="Define reusable visible content", reference_name=name,
                             description=str(asset.get("description") or ""), source_fps=24.0, content_type=CONTENT_TYPES[role], subject_name=name, target_subject="",
                             retention=NO_CHOICE, shot_scope="")
            if role == "subject":
                subjects.append(name)
        else:
            raise ValueError(f"MiniMax H3 Guide: unknown video role '{role}'.")
        plan = out[0]
        handles[index] = out[1]
    if replacing is not None:
        source = next((i for i, a in enumerate(videos) if a.get("role") == "edit_source"), None)
        if source is None:
            raise ValueError("MiniMax H3 Guide: a picture that replaces someone needs a video to replace them in. Attach a video with the 'Source video to edit' role.")
        if not replaces.strip():
            raise ValueError("MiniMax H3 Guide: describe who the picture replaces in the video, in 'MiniMax H3 Guide Replaces'.")
        plan = call_guide("MiniMaxH3PlanV2CharacterReplacement", h3_plan=plan, source_video=handles[source], replacement_subject=replacing, source_character_description=replaces.strip(),
                          appearance_policy=REPLACE_POLICIES.get(replace_policy, REPLACE_POLICIES["identity"]), preserve_performance=True, preserve_scene=True, shot_scope="all", instructions="")[0]
    for index, asset in enumerate(audios):
        role = asset.get("role", "bgm")
        if role not in AUDIO_ROLES:
            raise ValueError(f"MiniMax H3 Guide: unknown audio role '{role}'.")
        if role == "voice" and not subjects:
            raise ValueError("MiniMax H3 Guide: an audio clip used as a voice needs a picture with the 'Subject' role, for the voice to belong to.")
        if role == "voice" and not spoken:
            raise ValueError("MiniMax H3 Guide: an audio clip used as a voice needs a line for that voice to say. Write it in the prompt as @speaks(\"...\").")
        plan = call_guide("MiniMaxH3PlanV2AudioReference", h3_plan=plan, audio=media["audio"][index], audio_use=AUDIO_ROLES[role], reference_name=reference_name(asset, f"{role} audio"),
                          target_speaker=subjects[0] if role == "voice" else "", language=language if role == "voice" else "", transcript="",
                          target_layer_or_event="" if role in ("voice", "copy") else {"bgm": "background music", "beat": "the beat of the music", "sfx": "sound effects", "inspiration": "the overall sound"}[role],
                          instructions="", shot_scope="")[0]
    written = 0
    if len(texts) > 1 or spoken or camera.strip() or replacing is not None:
        # Without an explicit shot, the plan makes one out of the prompt. A cut, a line of dialogue, a camera note or a replacement needs the shot itself.
        for index, text in enumerate(texts):
            plan = call_guide("MiniMaxH3PlanV2Shot", h3_plan=plan, cut_at=cuts[index], description=text, camera_direction=camera.strip() if index == 0 else "", transition="Direct cut")[0]
            written += 1
            for line in shot_lines[index]:
                plan = call_guide("MiniMaxH3PlanV2DialogueEvent", h3_plan=plan, speaker=subjects[0] if subjects else "Narrator", language=language, exact_text=line.replace('\\"', '"'),
                                  delivery="", voice_mode="On-screen speech" if subjects else "Voiceover", continuity_mode="Complete in this Shot", start_offset_seconds=-1.0)[0]
    return plan, written


@contextlib.contextmanager
def tail_writer(module_name: str, multi_gpu: bool):
    """While active and wanted, the Guide's text generation with a tail runs on every GPU. Anything that cannot be written that way is written as the Guide normally does."""
    if not multi_gpu:
        yield
        return
    from . import SwarmStrataWriter
    try:
        module = importlib.import_module(module_name.rpartition(".")[0] + ".hybrid_tail")
        original = module.generate_with_tail
    except (ImportError, AttributeError, ValueError):
        print("[Swarm] MiniMax H3 Guide: this version of the Guide generates text in another way, so it is not split across GPUs.")
        yield
        return

    def generate_with_tail(clip, tail_name, tokens, generation_options):
        try:
            return SwarmStrataWriter.write_tokens(clip, tail_name, tokens, generation_options)
        except (SwarmStrataWriter.StrataUnavailable, OSError) as ex:
            print(f"[Swarm] MiniMax H3 Guide: writing on one GPU, which is much slower, as the multi-GPU writer cannot be used: {ex}.")
        return original(clip, tail_name, tokens, generation_options)

    module.generate_with_tail = generate_with_tail
    try:
        yield
    finally:
        module.generate_with_tail = original


def enhance_plan(plan_context, clip, clip_tail, mode, thinking, max_new_tokens, sampling, temperature, seed, analyse, note, multi_gpu=False):
    """Has the Guide's Structured Prompt Enhancer expand the prose of a compiled plan. Returns the prompt and its report."""
    import sys
    if clip is None:
        raise ValueError("MiniMax H3 Guide: enhancement needs the video model's text encoder, which was not connected.")
    cls = guide_node("MiniMaxH3PlanV2PromptEnhancer")
    module = sys.modules.get(cls.__module__)
    system_prompt = str(getattr(module, "PLAN_ENHANCER_SYSTEM_PROMPT", "") or "")
    if note and system_prompt:
        system_prompt = f"{system_prompt}\n\n{note}"
    tail = None
    if clip_tail:
        spec = cls.INPUT_TYPES().get("optional", {}).get("clip_tail")
        # The Guide's tail is a small descriptor from its loader node, and older or newer versions may also take the file name itself.
        tail = clip_tail if spec and isinstance(spec[0], (list, tuple)) else {"tail_name": clip_tail}
    with tail_writer(cls.__module__, multi_gpu and tail is not None):
        out = call_guide("MiniMaxH3PlanV2PromptEnhancer", clip=clip, plan_context=plan_context, system_prompt=system_prompt, visual_analysis=VISUAL_ANALYSIS[1 if analyse else 0],
                         analysis_long_edge=512, video_analysis_fps=1.0, max_analysis_frames=8, max_new_tokens=int(max_new_tokens), sampling=sampling, temperature=float(temperature),
                         top_k=64, top_p=0.95, min_p=0.05, repetition_penalty=1.02, presence_penalty=0.0, seed=int(seed), thinking=bool(thinking), clip_tail=tail,
                         offload_after_generation=False, enhancement_mode=mode)
    prompt, report = out[0], str(out[-1])
    if report.startswith("Structured enhancement skipped"):
        # Skipped means the text encoder cannot write text at all, which no prompt text fixes, so it must not look like it worked.
        raise ValueError("MiniMax H3 Guide could not enhance the prompt. " + report)
    return prompt, report


def compile_guide_prompt(prompt, frames, visual_style, soundscape, music, prompt_style, assets, media, replaces="", replace_policy="identity", language="English", camera="",
                         loras="[]", enhance=False, clip=None, clip_tail="", mode=ENHANCEMENT_MODES[0], thinking=False, max_new_tokens=1200, sampling="sample", temperature=0.65,
                         seed=0, analyse=False, multi_gpu=False):
    """Compiles one prompt and its references into one H3 prompt with the Guide. Returns the prompt and a short report."""
    try:
        parsed = json.loads(assets or "[]")
    except ValueError as ex:
        raise ValueError(f"MiniMax H3 Guide got unreadable references: {ex}")
    triggers, note = lora_triggers(loras)
    try:
        plan, shots = build_plan(prompt, frames, visual_style, soundscape, music, parsed, media, replaces, replace_policy, language, camera, triggers)
    except ValueError as ex:
        if not triggers:
            raise
        # A trigger phrase that the Guide's checks reject must not stop the video: the LoRA is still applied to the model.
        print(f"[Swarm] MiniMax H3 Guide could not compile with the LoRA trigger(s) {triggers!r} in the style ({ex}). Compiling again without them.")
        plan, shots = build_plan(prompt, frames, visual_style, soundscape, music, parsed, media, replaces, replace_policy, language, camera, ())
    merged = call_guide("MiniMaxH3PlanV2PromptMerge", h3_plan=plan, prompt_style=prompt_style if prompt_style in PROMPT_STYLES else PROMPT_STYLES[0])
    brief, plan_context, problems = merged[0], merged[2], str(merged[3])
    report = problems
    if enhance:
        brief, enhanced_report = enhance_plan(plan_context, clip, clip_tail, mode, thinking, max_new_tokens, sampling, temperature, seed, analyse, note, multi_gpu)
        report = f"{problems}\n\n{enhanced_report}"
    return brief, report


class SwarmMiniMaxH3GuidePrompt:
    @classmethod
    def INPUT_TYPES(s):
        required = {
            "prompt": ("STRING", {"multiline": True, "default": ""}),
            "frames": ("INT", {"default": 124, "min": 107, "max": 362, "step": 17, "tooltip": "Native H3 frame count: 17k+5, at 24 FPS."}),
            "visual_style": ("STRING", {"default": "cinematic, live-action"}),
            "soundscape": ("STRING", {"default": "", "multiline": True}),
            "music": ("STRING", {"default": "N/A", "multiline": True}),
            "prompt_style": (PROMPT_STYLES, {"default": PROMPT_STYLES[0]}),
            "assets": ("STRING", {"default": "[]", "tooltip": "JSON list of the references, in the order of the connected inputs: kind, role, name, description."}),
            "replaces": ("STRING", {"default": ""}),
            "replace_policy": (list(REPLACE_POLICIES), {"default": "identity"}),
            "language": ("STRING", {"default": "English"}),
            "camera": ("STRING", {"default": ""}),
            "enhance": ("BOOLEAN", {"default": False}),
            "enhancement_mode": (ENHANCEMENT_MODES, {"default": ENHANCEMENT_MODES[0]}),
            "thinking": ("BOOLEAN", {"default": False}),
            "visual_analysis": ("BOOLEAN", {"default": False, "tooltip": "Lets the writer look at the reference pictures and sampled video frames."}),
            "max_new_tokens": ("INT", {"default": 1200, "min": 128, "max": 4096}),
            "sampling": (["deterministic", "sample"], {"default": "sample"}),
            "temperature": ("FLOAT", {"default": 0.65, "min": 0.01, "max": 2.0, "step": 0.01}),
            "seed": ("INT", {"default": 0, "min": 0, "max": 0xFFFFFFFFFFFFFF}),
        }
        optional = {
            "clip": ("CLIP", {"tooltip": "The MiniMax H3 text encoder. Only used to enhance the prompt, which it writes with."}),
            "clip_tail": ("STRING", {"default": "", "tooltip": "Name of a layers 50-63 generation tail file, for the 50 layer H3 text encoder. Loaded only while the prompt is enhanced."}),
            "loras": ("STRING", {"default": "[]", "tooltip": "JSON list describing the LoRAs on the video model: name, trigger, description, usage."}),
            "multi_gpu": ("BOOLEAN", {"default": False, "tooltip": "Writes the enhanced prompt on every GPU at once, with the strata-qwen3vl engine that SwarmUI can set up. Without the engine, it is written on one GPU."}),
        }
        optional.update({f"ref_image_{i}": ("IMAGE",) for i in range(MAX_IMAGES)})
        optional.update({f"ref_video_{i}": ("IMAGE",) for i in range(MAX_VIDEOS)})
        optional.update({f"ref_audio_{i}": ("AUDIO",) for i in range(MAX_AUDIOS)})
        return {"required": required, "optional": optional}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "compile"
    # An output node is always visited, even when cached, so SwarmUI always receives the prompt for the metadata.
    OUTPUT_NODE = True
    DESCRIPTION = "Compiles a prompt and its references into a MiniMax H3 prompt with the MiniMax H3 Guide's Plan v2 nodes, and can enhance it with the video model's own text encoder."

    def compile(self, prompt, frames, visual_style, soundscape, music, prompt_style, assets, replaces, replace_policy, language, camera, enhance, enhancement_mode, thinking, visual_analysis,
                max_new_tokens, sampling, temperature, seed, clip=None, clip_tail="", loras="[]", multi_gpu=False, **refs):
        media = {
            "image": [refs[f"ref_image_{i}"] for i in range(MAX_IMAGES) if refs.get(f"ref_image_{i}") is not None],
            "video": [refs[f"ref_video_{i}"] for i in range(MAX_VIDEOS) if refs.get(f"ref_video_{i}") is not None],
            "audio": [refs[f"ref_audio_{i}"] for i in range(MAX_AUDIOS) if refs.get(f"ref_audio_{i}") is not None],
        }
        parsed = json.loads(assets or "[]")
        for kind in media:
            if len([a for a in parsed if a.get("kind") == kind]) != len(media[kind]):
                raise ValueError(f"MiniMax H3 Guide got {len(media[kind])} {kind} input(s) for {len([a for a in parsed if a.get('kind') == kind])} {kind} reference(s).")
        brief, report = compile_guide_prompt(prompt, frames, visual_style, soundscape, music, prompt_style, assets, media, replaces, replace_policy, language, camera, loras, enhance, clip,
                                             clip_tail, enhancement_mode, thinking, max_new_tokens, sampling, temperature, seed, visual_analysis, multi_gpu)
        print(f"[Swarm] MiniMax H3 Guide compiled prompt:\n{brief}\n[Swarm] MiniMax H3 Guide report:\n{report}")
        return {"ui": {"swarm_openh3ir_prompt": [brief]}, "result": (brief,)}


NODE_CLASS_MAPPINGS = {
    "SwarmMiniMaxH3GuidePrompt": SwarmMiniMaxH3GuidePrompt,
}
