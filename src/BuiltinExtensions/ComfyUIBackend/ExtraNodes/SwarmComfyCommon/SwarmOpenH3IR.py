"""SwarmUI support for OpenH3-IR (https://github.com/ruashots/open-h3-ir), with a local-only guard.

OpenH3-IR compiles a plain prompt and its reference files into the structured brief MiniMax H3 expects,
by asking a language model. Stock OpenH3-IR will talk to any address it is given, including hosted APIs.
Under SwarmUI every one of those requests must stay on this machine, which this module enforces:
- the OpenH3-IR language model client is replaced with one that refuses any non-loopback host,
  ignores proxy environment variables, and does not follow redirects;
- the third-party pack's 'compile on another machine' field is emptied on every queued prompt.

The 'h3ir' package is only installed via SwarmUI's 'Install OpenH3-IR' button, so it is imported optionally.
"""
import base64, contextlib, hashlib, ipaddress, json, os, re, tempfile
from urllib.parse import urlsplit

SPEAKS = re.compile(r'@speaks\(\s*"((?:[^"\\]|\\.)*)"\s*\)')


def is_loopback_host(host) -> bool:
    host = str(host or "").strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_local_url(url: str) -> bool:
    parts = urlsplit(str(url or "").strip())
    return parts.scheme in ("http", "https") and is_loopback_host(parts.hostname)


def local_client(timeout: float):
    import httpx

    def check(request):
        if not is_loopback_host(request.url.host):
            raise httpx.RequestError(f"SwarmUI blocked a non-local OpenH3-IR request to '{request.url.host}'. Only a language model on this machine (127.0.0.1 / localhost) is allowed.", request=request)

    return httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False, event_hooks={"request": [check]})


def install_guard():
    try:
        from h3ir.backend import Backend
        from h3ir.comfy import ComfyClient
    except ImportError:
        return

    def backend_http(self):
        if self._client is None:
            self._client = local_client(self.cfg.timeout_s)
        return self._client

    def comfy_http(self):
        if self._client is None:
            self._client = local_client(self.timeout)
        return self._client

    Backend._http = backend_http
    ComfyClient._http = comfy_http


def scrub_remote_compile(json_data):
    """Empties the OpenH3-IR pack's remote-service field, so compiling always happens in this (guarded) process."""
    for node in (json_data.get("prompt") or {}).values():
        if isinstance(node, dict) and node.get("class_type") == "OpenH3IRSetup" and node.get("inputs", {}).get("server"):
            print("[Swarm] OpenH3-IR: ignoring the remote compile server field, SwarmUI only allows local in-process compiling.")
            node["inputs"]["server"] = ""
    return json_data


def media_length(path: str):
    """Returns (seconds, frames) of a video or audio file, using the PyAV library ComfyUI ships with."""
    import av
    with av.open(path) as container:
        seconds = container.duration / av.time_base if container.duration else None
        frames = None
        if container.streams.video:
            frames = container.streams.video[0].frames or (int(seconds * 24) if seconds else None)
        return seconds, frames


def swap_inputs():
    """Optional settings of both OpenH3-IR nodes."""
    return {"gpu_swap": ("BOOLEAN", {"default": False, "tooltip": "Only for SwarmUI's GPU language model server: unload ComfyUI's models while it works, then unload it."})}


def common_inputs():
    """The settings shared by both OpenH3-IR nodes."""
    return {
        "seconds": ("FLOAT", {"default": 5.0, "min": 0.2, "max": 150.0, "step": 0.01}),
        "aspect": ("STRING", {"default": "16:9"}),
        "creativity": (["restrained", "balanced", "bold", "extreme"], {"default": "balanced"}),
        "effort": (["fast", "standard", "max"], {"default": "standard"}),
        "no_music": ("BOOLEAN", {"default": False}),
        "shots": ("INT", {"default": 0, "min": 0, "max": 10, "tooltip": "0 lets the compiler decide."}),
        "seed": ("INT", {"default": 7, "min": 0, "max": 0xFFFFFFFFFFFFFF}),
        "llm_url": ("STRING", {"default": "http://127.0.0.1:11434/v1"}),
        "llm_model": ("STRING", {"default": ""}),
        "direction": ("STRING", {"multiline": True, "default": ""}),
        "assets": ("STRING", {"default": "[]"}),
    }


@contextlib.contextmanager
def local_backend(llm_url: str, llm_model: str):
    """An OpenH3-IR backend that can only talk to a language model on this machine."""
    if not is_local_url(llm_url):
        raise ValueError(f"OpenH3-IR language model address '{llm_url}' is not local. Use an address on this machine, like http://127.0.0.1:11434/v1")
    try:
        from h3ir.backend import Backend
        from h3ir.config import Config, LLMConfig
    except ImportError as ex:
        raise RuntimeError("OpenH3-IR is not installed. Use the 'Install OpenH3-IR' button under 'Advanced Video' with a MiniMax H3 model selected.") from ex
    config = Config(llm=LLMConfig(base_url=llm_url.strip().rstrip("/"), model=llm_model.strip(), timeout_s=600.0))
    with local_client(config.llm.timeout_s) as client:
        yield Backend(config, client=client)


def unload_llm(llm_url: str):
    """Tells SwarmUI's GPU language model server (Strata) to unload, which returns once its video memory is free again."""
    root = llm_url.strip().rstrip("/").removesuffix("/v1")
    try:
        # 'wait' lets a request that is still running finish first, for up to 300 seconds.
        with local_client(330) as client:
            status = client.post(f"{root}/unload?wait=1", json={}).json().get("status")
        if status not in ("unloaded", "not loaded"):
            print(f"[Swarm] OpenH3-IR: the language model did not unload (status: {status}).")
    except Exception as ex:
        print(f"[Swarm] OpenH3-IR: could not unload the language model: {ex}")


@contextlib.contextmanager
def gpu_turn(enabled: bool, llm_url: str):
    """When the language model runs on the GPU, keeps only one side in video memory: ComfyUI's models are unloaded first,
    and the language model is unloaded afterwards. ComfyUI loads its own models again when the next node needs them."""
    if not enabled:
        yield
        return
    import comfy.model_management
    print("[Swarm] OpenH3-IR: unloading ComfyUI's models to give the language model the GPU.")
    comfy.model_management.unload_all_models()
    comfy.model_management.soft_empty_cache()
    try:
        yield
    finally:
        # Also after an error or an interrupt, or ComfyUI's next load would share the GPU with the language model.
        unload_llm(llm_url)


@contextlib.contextmanager
def asset_refs(assets: str):
    """Writes the attached files to a temporary folder and describes them to OpenH3-IR."""
    from h3ir.models import AssetKind, AssetRef, Role
    with tempfile.TemporaryDirectory(prefix="swarm_openh3ir_") as folder:
        refs = []
        for index, item in enumerate(json.loads(assets or "[]")):
            raw = base64.b64decode(item["data"])
            extension = re.sub(r"[^a-z0-9]", "", str(item.get("ext", "")).lower()) or "bin"
            path = os.path.join(folder, f"{index}.{extension}")
            with open(path, "wb") as file:
                file.write(raw)
            length, frames = (None, None) if item["kind"] == "image" else media_length(path)
            refs.append(AssetRef(kind=AssetKind(item["kind"]), role=Role(item["role"]), sha256=hashlib.sha256(raw).hexdigest(), path=path, seconds=length, frames=frames, role_stated=True))
        yield refs


def compile_brief_for(backend, prompt, refs, seconds, aspect, creativity, effort, no_music, shots, seed, direction, constraints=()):
    """Compiles one prompt into one H3 brief."""
    import copy
    from h3ir.compile import compile_brief
    from h3ir.models import Brief, DialogueLine
    from h3ir.plan import ProfileOptions
    spoken = SPEAKS.findall(prompt)
    intent = SPEAKS.sub(lambda m: f'"{m.group(1)}"', prompt)
    brief = Brief(intent=intent, assets=copy.deepcopy(refs), seconds=seconds, aspect=aspect, creativity=creativity, effort=effort, silent=no_music,
                  shots=shots or None, constraints=list(constraints), dialogue=[DialogueLine(text=line) for line in spoken],
                  director_profile={"name": "Custom", "notes": direction.strip()} if direction.strip() else None)
    document = compile_brief(brief, backend=backend, opts=ProfileOptions(name=backend_profile()), seed=seed,
                             thinking_prose=effort == "max", thinking_planning=False)
    question = document.provenance.get("clarification")
    if question:
        raise ValueError(f"OpenH3-IR needs a decision before it can write this brief: {question.get('question')}")
    if not document.ok:
        raise ValueError("OpenH3-IR refused this brief: " + "; ".join(str(finding) for finding in document.errors))
    if document.fell_back:
        print(f"[Swarm] OpenH3-IR fell back to a basic draft: {document.fallback_reason}")
    print(f"[Swarm] OpenH3-IR compiled brief:\n{document.prompt}")
    return document.prompt


def backend_profile() -> str:
    from h3ir.config import get_config
    return get_config().profile


SHARED_ASK = ("First write one line 'SCENE: ...' with everything that must look the same in every clip: each subject's appearance, "
              "every object needed anywhere in the video (also ones only used later) and where it is at the start, the place, the lighting, "
              "the time of day, and the visual style. Write it as plain sentences about what can be seen, with no quotation marks. Then write one line 'MUSIC: ...' for the background music only the audience hears, following the MiniMax H3 "
              "guide: 1 to 3 English sentences about the instruments, speed, rhythm and changes in loudness. Do not use mood words or say what "
              "the music should make anyone feel. It is repeated for every clip, so keep it steady, with no fade in or fade out. "
              "Write 'MUSIC: N/A' if the video should have no music.")


def ask_model(backend, ask: str, seed: int) -> str:
    """One plain-text question to the language model. Returns an empty string if it could not be answered."""
    backend.require_available()
    # Plain lines rather than JSON: smaller models often repeat a JSON schema back instead of just answering.
    try:
        return backend.chat([{"role": "user", "content": ask}], thinking=False, temperature=0.4, seed=seed, max_tokens=8000).content
    except Exception as ex:
        print(f"[Swarm] OpenH3-IR could not plan the clips, continuing without it: {ex}")
        return ""


def plan_clips(backend, prompt: str, count: int, seconds: float, seed: int):
    """Asks the language model to describe what stays the same, and to divide one video idea into consecutive parts, one per clip.
    Returns (parts, scene, music)."""
    ask = (f"A single continuous video is generated as {count} consecutive clips of about {seconds:.0f} seconds each, without any camera cuts. "
           f"{SHARED_ASK} Then split the idea below into exactly {count} parts, in order, one per clip. Each part is one or two plain sentences saying "
           "what happens during that clip, starting where the part before it ends. Together they must tell the idea from start to end without repeating "
           "actions. Do not write timestamps, shot numbers, or camera jargon. "
           'Keep every @speaks("...") exactly as written, in exactly one part.\n'
           f"Answer with only these lines, 'SCENE: ...', 'MUSIC: ...', then 'PART 1: ...' to 'PART {count}: ...', and nothing else.\n\nIdea:\n" + prompt)
    parts, scene, music = parse_plan(ask_model(backend, ask, seed), count)
    return fit_parts(parts, count, prompt), scene, music


def plan_shared(backend, prompt: str, sections, seed: int):
    """(scene, music) for clips whose prompts the user already wrote."""
    ask = (f"A single continuous video is generated clip by clip, without any camera cuts. {SHARED_ASK}\n"
           "Answer with only those two lines, and nothing else.\n\nVideo:\n" + "\n".join(dict.fromkeys([prompt, *sections])))
    _, scene, music = parse_plan(ask_model(backend, ask, seed), 0)
    return scene, music


PLAN_LINE = re.compile(r"^[\s>*#-]*(part\s*(\d+)|scene|music)\s*\**\s*[:.)\u2013\u2014-]+\s*\**\s*(.*)$", re.IGNORECASE)


def parse_plan(answer: str, count: int):
    """Reads 'SCENE:', 'MUSIC:' and 'PART n:' lines from the model's answer, as (parts, scene, music). Anything before the first one
    is ignored, wrapped lines are joined, and if the model starts over, its last version of a line wins."""
    found = {}
    current = None
    for line in str(answer or "").splitlines():
        match = PLAN_LINE.match(line)
        if match:
            current = int(match.group(2)) if match.group(2) else match.group(1).lower()
            if isinstance(current, int) and not 1 <= current <= count:
                current = None
            if current is not None:
                found[current] = match.group(3).strip()
        elif not line.strip():
            current = None
        elif current is not None:
            found[current] = f"{found[current]} {line.strip()}".strip()
    parts = [found[n] for n in sorted(k for k in found if isinstance(k, int)) if found[n]]
    # Dialogue belongs to the parts only, so it is never spoken in every clip.
    # OpenH3-IR reads quoted words in a request as lettering to show on screen, so the shared scene carries no quotes.
    return parts, SPEAKS.sub("", found.get("scene", "")).replace('"', "").strip(), SPEAKS.sub("", found.get("music", "")).strip()


def fit_parts(parts, count: int, prompt: str):
    """Makes the model's answer exactly 'count' parts, without losing or repeating locked dialogue."""
    if not parts:
        parts = [prompt]
    if len(parts) > count:
        parts = parts[:count - 1] + [" ".join(parts[count - 1:])]
    while len(parts) < count:
        parts.append(f"The action continues from the previous moment: {SPEAKS.sub('', parts[-1]).strip()}")
    wanted = SPEAKS.findall(prompt)
    remaining = list(wanted)
    for index, part in enumerate(parts):
        def keep(match):
            if match.group(1) in remaining:
                remaining.remove(match.group(1))
                return match.group(0)
            return ""
        parts[index] = SPEAKS.sub(keep, part).strip()
    for line in remaining:
        index = min(count - 1, wanted.index(line) * count // len(wanted))
        parts[index] = f'{parts[index]} @speaks("{line}")'
    return parts


def brief_ending(brief: str) -> str:
    """The last couple of sentences of what a brief shows, which is where the next clip has to pick up."""
    match = re.search(r"(?:integrated_multimodal_description|detailed_description):(.*?)(?:\n\s*overall_soundscape:|$)", brief, re.DOTALL)
    text = match.group(1) if match else brief
    # Dialogue, quotes, timestamps and reference labels belong to that brief only.
    text = re.sub(r"<d>.*?</d>|\"[^\"]*\"|\[Shot \d+\]|At \d\d:\d\d\.\d+,?", " ", text, flags=re.DOTALL)
    text = re.sub(r"(?:\b[Tt]he )?<(?:Subject|Picture|Video|Audio) \d+>", "the same subject", text)
    text = re.sub(r"<[^>]*>", " ", text)
    sentences = [sentence for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())) if sentence]
    return " ".join(sentences[-2:])


def clip_request(section: str, scene: str, previous: str, one_take: bool):
    """Returns (request, constraints) for one clip of a longer video.
    The request is only what is seen and heard, because OpenH3-IR's fallback draft copies it into the brief word for word.
    Instructions to the writing model are constraints, which never reach the video model."""
    request = f"{section}\n{scene}" if scene else section
    constraints = []
    if previous:
        constraints.append("This clip is part of a longer video and starts at the exact moment the previous clip ended. Carry on from the same "
                           "positions and directions of movement, without introducing the scene again. Do not repeat what the previous clip "
                           f"showed, which ended like this: {brief_ending(previous)}")
    if one_take:
        constraints.append("This is one unbroken take: the camera never cuts to another shot or angle.")
    return request, constraints


def shared_music(music: str, prompt: str, creativity: str, no_music: bool) -> str:
    """The music line every clip gets, or an empty string to leave each brief's own.
    It bypasses OpenH3-IR's checks, so base-en.txt 4.7's rules are applied here."""
    if not music or no_music:
        return ""
    from h3ir.creativity import SCORE, mentions, prohibitions
    from h3ir.validate import MOOD_WORDS
    # A request that rules music out, or a 'restrained' one that never asked for it, gets none added.
    if SCORE in prohibitions(prompt) or (creativity == "restrained" and SCORE not in mentions(prompt)):
        return ""
    if music.upper().rstrip(".") == "N/A":
        return "N/A"
    sentences = [sentence for sentence in re.split(r"(?<=[.!?])\s+", music.strip()) if sentence]
    if len(sentences) > 3 or "<" in music or MOOD_WORDS.search(music):
        print(f"[Swarm] OpenH3-IR: the shared music line breaks the H3 prompt rules, so each clip keeps its own: {music}")
        return ""
    return music


def with_music(brief: str, music: str) -> str:
    """Gives a brief the video's shared music description, as each brief would otherwise write its own."""
    return re.sub(r"(non_diegetic_music:[ \t]*\n?).*\Z", lambda m: m.group(1) + music, brief, flags=re.DOTALL)


class SwarmOpenH3IRPrompt:
    @classmethod
    def INPUT_TYPES(s):
        return {"required": {"prompt": ("STRING", {"multiline": True, "default": ""}), **common_inputs()}, "optional": swap_inputs()}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "compile"
    # An output node is always visited, even when cached, so SwarmUI always receives the brief for the metadata.
    OUTPUT_NODE = True
    DESCRIPTION = "Compiles a prompt and its references into a MiniMax H3 brief with OpenH3-IR, using a local language model only."

    def compile(self, prompt, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets, gpu_swap=False):
        with local_backend(llm_url, llm_model) as backend, asset_refs(assets) as refs, gpu_turn(gpu_swap, llm_url):
            brief = compile_brief_for(backend, prompt, refs, seconds, aspect, creativity, effort, no_music, shots, seed, direction)
        return {"ui": {"swarm_openh3ir_prompt": [brief]}, "result": (brief,)}


MAX_CLIPS = 128


class SwarmOpenH3IRClipPrompts:
    """One OpenH3-IR brief per clip of a long video, for MiniMax H3 Extender's prompt inputs."""

    @classmethod
    def INPUT_TYPES(s):
        return {"required": {
            "prompt": ("STRING", {"multiline": True, "default": ""}),
            "count": ("INT", {"default": 2, "min": 1, "max": MAX_CLIPS}),
            "parts": ("STRING", {"default": "[]", "tooltip": "Optional ready-made prompt per clip, as a JSON list. Empty lets the language model split the prompt."}),
            "durations": ("STRING", {"default": "[]", "tooltip": "Optional length in seconds of each clip, as a JSON list. Empty uses 'seconds' for all."}),
            **common_inputs()}, "optional": swap_inputs()}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",) * MAX_CLIPS
    RETURN_NAMES = tuple(f"clip_{i + 1}" for i in range(MAX_CLIPS))
    FUNCTION = "compile"
    OUTPUT_NODE = True

    def compile(self, prompt, count, parts, durations, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets, gpu_swap=False):
        import comfy.model_management
        given = [str(part) for part in json.loads(parts or "[]") if str(part).strip()]
        lengths = [float(length) for length in json.loads(durations or "[]")]
        with local_backend(llm_url, llm_model) as backend, asset_refs(assets) as refs, gpu_turn(gpu_swap, llm_url):
            scene, music = "", ""
            if given:
                sections = [given[min(i, len(given) - 1)] for i in range(count)]
                if count > 1:
                    scene, music = plan_shared(backend, prompt, sections, seed)
            elif count == 1:
                sections = [prompt]
            else:
                sections, scene, music = plan_clips(backend, prompt, count, seconds, seed)
            music = shared_music(music, prompt, creativity, no_music)
            print(f"[Swarm] OpenH3-IR shared scene: {scene}\n[Swarm] OpenH3-IR shared music: {music}")
            # One shot per clip unless asked otherwise, so a clip does not cut away from the motion it continues.
            shots = shots or 1
            briefs = []
            done = {}
            for index, section in enumerate(sections):
                # Each clip is slow to write, so allow 'Interrupt' between them.
                comfy.model_management.throw_exception_if_processing_interrupted()
                print(f"[Swarm] OpenH3-IR clip {index + 1}/{count}: {section}")
                # The last clip is usually shorter, and cut times must fall inside the clip.
                length = lengths[index] if index < len(lengths) else seconds
                request, constraints = clip_request(section, scene, briefs[-1] if briefs else "", shots == 1 and count > 1)
                key = (request, tuple(constraints), length)
                if key not in done:
                    brief = compile_brief_for(backend, request, refs, length, aspect, creativity, effort, no_music, shots, seed, direction, constraints)
                    done[key] = with_music(brief, music) if music else brief
                briefs.append(done[key])
        shown = "\n\n".join(f"--- Clip {i + 1} ---\n{brief}" for i, brief in enumerate(briefs))
        return {"ui": {"swarm_openh3ir_prompt": [shown]}, "result": tuple(briefs) + ("",) * (MAX_CLIPS - len(briefs))}


install_guard()
try:
    from server import PromptServer
    PromptServer.instance.add_on_prompt_handler(scrub_remote_compile)
except Exception as ex:
    print(f"[Swarm] OpenH3-IR prompt guard could not be registered: {ex}")

NODE_CLASS_MAPPINGS = {
    "SwarmOpenH3IRPrompt": SwarmOpenH3IRPrompt,
    "SwarmOpenH3IRClipPrompts": SwarmOpenH3IRClipPrompts,
}
