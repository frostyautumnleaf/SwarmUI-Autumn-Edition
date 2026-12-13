"""SwarmUI support for OpenH3-IR (https://github.com/ruashots/open-h3-ir), with a local-only guard.

OpenH3-IR compiles a plain prompt and its reference files into the structured brief MiniMax H3 expects,
by asking a language model. Stock OpenH3-IR will talk to any address it is given, including hosted APIs.
Under SwarmUI every one of those requests must stay on this machine, which this module enforces:
- the OpenH3-IR language model client is replaced with one that refuses any non-loopback host,
  ignores proxy environment variables, and does not follow redirects;
- the third-party pack's 'compile on another machine' field is emptied on every queued prompt.

The 'h3ir' package is only installed via SwarmUI's 'Install OpenH3-IR' button, so it is imported optionally.
"""
import base64, hashlib, ipaddress, json, os, re, tempfile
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


class SwarmOpenH3IRPrompt:
    @classmethod
    def INPUT_TYPES(s):
        return {
            "required": {
                "prompt": ("STRING", {"multiline": True, "default": ""}),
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
        }

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "compile"
    # An output node is always visited, even when cached, so SwarmUI always receives the brief for the metadata.
    OUTPUT_NODE = True
    DESCRIPTION = "Compiles a prompt and its references into a MiniMax H3 brief with OpenH3-IR, using a local language model only."

    def compile(self, prompt, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets):
        if not is_local_url(llm_url):
            raise ValueError(f"OpenH3-IR language model address '{llm_url}' is not local. Use an address on this machine, like http://127.0.0.1:11434/v1")
        try:
            from h3ir.backend import Backend
            from h3ir.compile import compile_brief
            from h3ir.config import Config, LLMConfig
            from h3ir.models import AssetKind, AssetRef, Brief, DialogueLine, Role
            from h3ir.plan import ProfileOptions
        except ImportError as ex:
            raise RuntimeError("OpenH3-IR is not installed. Use the 'Install OpenH3-IR' button under 'Advanced Video' with a MiniMax H3 model selected.") from ex
        spoken = SPEAKS.findall(prompt)
        intent = SPEAKS.sub(lambda m: f'"{m.group(1)}"', prompt)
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
            brief = Brief(intent=intent, assets=refs, seconds=seconds, aspect=aspect, creativity=creativity, effort=effort, silent=no_music,
                          shots=shots or None, dialogue=[DialogueLine(text=line) for line in spoken],
                          director_profile={"name": "Custom", "notes": direction.strip()} if direction.strip() else None)
            config = Config(llm=LLMConfig(base_url=llm_url.strip().rstrip("/"), model=llm_model.strip(), timeout_s=600.0))
            with local_client(config.llm.timeout_s) as client:
                document = compile_brief(brief, backend=Backend(config, client=client), opts=ProfileOptions(name=config.profile), seed=seed,
                                         thinking_prose=effort == "max", thinking_planning=config.llm.default_thinking)
        question = document.provenance.get("clarification")
        if question:
            raise ValueError(f"OpenH3-IR needs a decision before it can write this brief: {question.get('question')}")
        if not document.ok:
            raise ValueError("OpenH3-IR refused this brief: " + "; ".join(str(finding) for finding in document.errors))
        if document.fell_back:
            print(f"[Swarm] OpenH3-IR fell back to a basic draft: {document.fallback_reason}")
        print(f"[Swarm] OpenH3-IR compiled brief:\n{document.prompt}")
        return {"ui": {"swarm_openh3ir_prompt": [document.prompt]}, "result": (document.prompt,)}


install_guard()
try:
    from server import PromptServer
    PromptServer.instance.add_on_prompt_handler(scrub_remote_compile)
except Exception as ex:
    print(f"[Swarm] OpenH3-IR prompt guard could not be registered: {ex}")

NODE_CLASS_MAPPINGS = {
    "SwarmOpenH3IRPrompt": SwarmOpenH3IRPrompt,
}
