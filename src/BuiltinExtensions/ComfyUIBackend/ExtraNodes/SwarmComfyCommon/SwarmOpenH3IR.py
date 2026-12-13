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


def compile_brief_for(backend, prompt, refs, seconds, aspect, creativity, effort, no_music, shots, seed, direction):
    """Compiles one prompt into one H3 brief."""
    import copy
    from h3ir.compile import compile_brief
    from h3ir.models import Brief, DialogueLine
    from h3ir.plan import ProfileOptions
    spoken = SPEAKS.findall(prompt)
    intent = SPEAKS.sub(lambda m: f'"{m.group(1)}"', prompt)
    brief = Brief(intent=intent, assets=copy.deepcopy(refs), seconds=seconds, aspect=aspect, creativity=creativity, effort=effort, silent=no_music,
                  shots=shots or None, dialogue=[DialogueLine(text=line) for line in spoken],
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


def split_into_parts(backend, prompt: str, count: int, seconds: float, seed: int):
    """Asks the language model to divide one video idea into consecutive parts, one per generated clip."""
    ask = (f"A single continuous video is generated as {count} consecutive clips of about {seconds:.0f} seconds each. "
           f"Split the idea below into exactly {count} parts, in order, one per clip. Each part is one or two plain sentences saying what happens "
           "during that clip. Together they must tell the idea from start to end without repeating actions. Name the same subjects and setting "
           "the same way in every part, because each part is read on its own. Do not write timestamps, shot numbers, or camera jargon. "
           'Keep every @speaks("...") exactly as written, in exactly one part.\n'
           f"Answer with only {count} lines, in the form 'PART 1: ...' to 'PART {count}: ...', and nothing else.\n\nIdea:\n" + prompt)
    backend.require_available()
    # Plain lines rather than JSON: smaller models often repeat a JSON schema back instead of just answering.
    try:
        answer = backend.chat([{"role": "user", "content": ask}], thinking=False, temperature=0.4, seed=seed, max_tokens=8000).content
    except Exception as ex:
        print(f"[Swarm] OpenH3-IR could not split the prompt, so every clip gets the whole prompt: {ex}")
        answer = ""
    return fit_parts(parse_parts(answer, count), count, prompt)


PART_LINE = re.compile(r"^[\s>*#-]*part\s*(\d+)\s*\**\s*[:.)\u2013\u2014-]+\s*\**\s*(.*)$", re.IGNORECASE)


def parse_parts(answer: str, count: int):
    """Reads 'PART n: ...' lines from the model's answer. Anything before the first one is ignored,
    wrapped lines are joined, and if the model starts over, its last version of a part wins."""
    parts = {}
    current = None
    for line in str(answer or "").splitlines():
        match = PART_LINE.match(line)
        if match:
            number = int(match.group(1))
            current = number if 1 <= number <= count else None
            if current:
                parts[current] = match.group(2).strip()
        elif not line.strip():
            current = None
        elif current:
            parts[current] = f"{parts[current]} {line.strip()}".strip()
    return [parts[n] for n in sorted(parts) if parts[n]]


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


class SwarmOpenH3IRPrompt:
    @classmethod
    def INPUT_TYPES(s):
        return {"required": {"prompt": ("STRING", {"multiline": True, "default": ""}), **common_inputs()}}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "compile"
    # An output node is always visited, even when cached, so SwarmUI always receives the brief for the metadata.
    OUTPUT_NODE = True
    DESCRIPTION = "Compiles a prompt and its references into a MiniMax H3 brief with OpenH3-IR, using a local language model only."

    def compile(self, prompt, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets):
        with local_backend(llm_url, llm_model) as backend, asset_refs(assets) as refs:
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
            **common_inputs()}}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",) * MAX_CLIPS
    RETURN_NAMES = tuple(f"clip_{i + 1}" for i in range(MAX_CLIPS))
    FUNCTION = "compile"
    OUTPUT_NODE = True

    def compile(self, prompt, count, parts, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets):
        import comfy.model_management
        given = [str(part) for part in json.loads(parts or "[]") if str(part).strip()]
        with local_backend(llm_url, llm_model) as backend, asset_refs(assets) as refs:
            if given:
                sections = [given[min(i, len(given) - 1)] for i in range(count)]
            elif count == 1:
                sections = [prompt]
            else:
                sections = split_into_parts(backend, prompt, count, seconds, seed)
            briefs = []
            done = {}
            for index, section in enumerate(sections):
                # Each clip is slow to write, so allow 'Interrupt' between them.
                comfy.model_management.throw_exception_if_processing_interrupted()
                print(f"[Swarm] OpenH3-IR clip {index + 1}/{count}: {section}")
                if section not in done:
                    intent = section if index == 0 else f"This continues seamlessly from the previous moment of the same video. {section}"
                    # One shot per clip unless asked otherwise, so a clip does not cut away from the motion it continues.
                    done[section] = compile_brief_for(backend, intent, refs, seconds, aspect, creativity, effort, no_music, shots or 1, seed, direction)
                briefs.append(done[section])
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
