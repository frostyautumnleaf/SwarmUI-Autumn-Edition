"""SwarmUI support for OpenH3-IR (https://github.com/ruashots/open-h3-ir), with a local-only guard.

OpenH3-IR compiles a plain prompt and its reference files into the structured brief MiniMax H3 expects,
by asking a language model. Stock OpenH3-IR will talk to any address it is given, including hosted APIs.
Under SwarmUI every one of those requests must stay on this machine, which this module enforces:
- the OpenH3-IR language model client is replaced with one that refuses any non-loopback host,
  ignores proxy environment variables, and does not follow redirects;
- the third-party pack's 'compile on another machine' field is emptied on every queued prompt.

The 'h3ir' package is only installed via SwarmUI's 'Install OpenH3-IR' button, so it is imported optionally.
"""
import base64, contextlib, dataclasses, hashlib, html, ipaddress, itertools, json, os, re, tempfile
from pathlib import Path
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


def install_card_repair():
    """Has the cards OpenH3-IR loads from its cache repaired, so one stored in a wrong shape by an earlier run cannot fail later runs."""
    try:
        from h3ir import analyse
    except ImportError:
        return
    load_cached = analyse.load_cached

    def repaired(ref, model):
        card = load_cached(ref, model)
        return None if card is None else plain_card(card)

    analyse.load_cached = repaired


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


def optional_inputs():
    """Optional settings of both OpenH3-IR nodes."""
    return {
        "gpu_swap": ("BOOLEAN", {"default": False, "tooltip": "Only for SwarmUI's GPU language model server: unload ComfyUI's models while it works, then unload it."}),
        "loras": ("STRING", {"default": "[]", "tooltip": "JSON list describing the LoRAs on the video model: name, trigger, description, usage."}),
    }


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


# Writing models often do not stop when a brief is finished, and write its last sections again. Asking for a marker to end on prevents that.
# Wording that names the sections, or only says not to repeat them, does not help. The reply is cut at the marker here rather than with a
# 'stop' string, which some servers would also apply to the model's reasoning.
END_MARK = "<<END>>"
END_ASK = f"When your answer is complete, write {END_MARK} on a line of its own."


def writes_brief(messages: list) -> bool:
    """Whether this request is answered with a whole brief."""
    system = messages[0]
    content = system.get("content")
    # OpenH3-IR's writing prompts name the music section, and its correction prompt says 'H3 brief'. Its other prompts do neither.
    return system.get("role") == "system" and isinstance(content, str) and ("non_diegetic_music" in content or "H3 brief" in content)


SCHEMA_WORDS = {"type", "title", "description", "items", "enum", "properties", "required", "additionalProperties"}
JSON_TYPES = ("string", "array", "object", "integer", "number", "boolean")


def is_schema_echo(value) -> bool:
    """Whether a model answered a field with a piece of the schema it was shown, eg {"type": "string"}, instead of a value."""
    return isinstance(value, dict) and value.get("type") in JSON_TYPES and set(value) <= SCHEMA_WORDS


def plain_words(value) -> str:
    """Text for an answer that should have been one phrase but came as an object or a list."""
    if is_schema_echo(value):
        # Nothing was observed. An empty field is how OpenH3-IR reads that, where the word 'string' would end up in the brief.
        return ""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        return ", ".join(part for part in (plain_words(item) for item in value) if part)
    return "" if value is None else str(value).strip()


def plain_fields(answer, schema):
    """Makes an answer match its schema's text and list fields, at any depth, when the model answered with something else:
    an object or a list for text, or a single text for a list. OpenH3-IR calls string methods on these,
    eg on a video's camera or a subject's description, so a clip whose answer came back structured failed with an error."""
    kind = schema.get("type") if isinstance(schema, dict) else None
    if kind == "array" and is_schema_echo(answer):
        return []
    if kind == "string":
        return plain_words(answer) if isinstance(answer, (dict, list, tuple, int, float)) and not isinstance(answer, bool) else answer
    if kind == "object" and isinstance(answer, str) and "descriptor" in (schema.get("properties") or {}):
        # A subject written as just its description.
        answer = {"kind": "object", "descriptor": answer, "attributes": [], "pose": []}
    if kind == "object" and isinstance(answer, dict):
        for name, spec in (schema.get("properties") or {}).items():
            if name in answer:
                answer[name] = plain_fields(answer[name], spec)
    elif kind == "array":
        if isinstance(answer, str) or (isinstance(answer, dict) and answer):
            answer = [answer] if isinstance(answer, str) else list(answer.values())
        if isinstance(answer, list):
            return [plain_fields(item, schema.get("items") or {}) for item in answer]
    return answer


# The text and list fields of an OpenH3-IR analysis card.
CARD_TEXT = ("summary", "environment", "lighting", "framing", "style", "motion", "camera", "composition")
CARD_LISTS = ("subjects", "palette", "visible_text")


def plain_card(card):
    """Makes an analysis card that OpenH3-IR loaded from its cache match its schema, as plain_fields does for a fresh answer.
    OpenH3-IR keeps every card it makes, for any later run with the same file, and a card made from a misbehaving answer is kept as it was.
    It is not checked on the way back in, so such a card failed every run that attached that file, with the same errors as before."""
    from h3ir.analyse import IMAGE_SCHEMA
    for name in CARD_TEXT:
        value = getattr(card, name, "")
        if not isinstance(value, str):
            setattr(card, name, plain_words(value))
    for name in CARD_LISTS:
        setattr(card, name, plain_fields(getattr(card, name, None) or [], IMAGE_SCHEMA["properties"][name]))
    return card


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
    class WritingBackend(Backend):
        def json_call(self, messages, schema, **kwargs):
            return plain_fields(super().json_call(messages, schema, **kwargs), schema)

        def chat(self, messages, **kwargs):
            if not writes_brief(messages):
                return super().chat(messages, **kwargs)
            # OpenH3-IR turns reasoning off. It stays off for its JSON questions, which it only answers reliably that way.
            kwargs["thinking"] = True
            system = {**messages[0], "content": f"{messages[0]['content']}\n\n{END_ASK}"}
            reply = super().chat([system, *messages[1:]], **kwargs)
            reply.content = reply.content.split(END_MARK, 1)[0].rstrip()
            return reply

    with local_client(config.llm.timeout_s) as client:
        yield WritingBackend(config, client=client)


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


def merge_views(subjects: list, manifest: list, views: set) -> list:
    """Makes further pictures of a replacement part of the first picture's subject.
    OpenH3-IR makes its own subject for every picture, so several pictures of one newcomer would read as several newcomers."""
    from h3ir.models import Role
    first = next((entry for entry in manifest if entry.role is Role.REPLACEMENT_SUBJECT), None)
    newcomer = next((subject for subject in subjects if first and first.label in subject.sources), None)
    if newcomer is None:
        return subjects
    extra = [entry.label for entry in manifest if entry.sha256 in views and entry is not first]
    details = [list(newcomer.attributes)]
    for label in extra:
        shown = [subject for subject in subjects if label in subject.sources]
        # Anything else in that picture is left out, as it is only there to show the newcomer.
        view = next((subject for subject in shown if subject.kind == newcomer.kind), shown[0] if shown else None)
        details.append(view.attributes if view else [])
        newcomer.sources.append(label)
    # One detail from each picture in turn, so the limit cannot use up all the room on the first views.
    merged = {}
    for turn in itertools.zip_longest(*details):
        for attribute in turn:
            if attribute:
                merged.setdefault(attribute.lower(), attribute)
    newcomer.attributes = list(merged.values())[:MAX_VIEW_ATTRIBUTES]
    kept = [subject for subject in subjects if subject is newcomer or not set(subject.sources) <= set(extra)]
    for number, subject in enumerate(kept, 1):
        subject.label = f"<Subject {number}>"
    return kept


@contextlib.contextmanager
def replacement_views(views: set):
    """While active, OpenH3-IR treats the pictures with these hashes as more views of the replacement."""
    if not views:
        yield
        return
    from h3ir import plan
    build = plan.build_subjects
    plan.build_subjects = lambda manifest, cards: merge_views(build(manifest, cards), manifest, views)
    try:
        yield
    finally:
        plan.build_subjects = build


@contextlib.contextmanager
def asset_refs(assets: str):
    """Writes the attached files to a temporary folder and describes them to OpenH3-IR."""
    from h3ir.models import AssetKind, AssetRef, Role
    with tempfile.TemporaryDirectory(prefix="swarm_openh3ir_") as folder:
        refs = []
        views = set()
        for index, item in enumerate(json.loads(assets or "[]")):
            raw = base64.b64decode(item["data"])
            extension = re.sub(r"[^a-z0-9]", "", str(item.get("ext", "")).lower()) or "bin"
            path = os.path.join(folder, f"{index}.{extension}")
            with open(path, "wb") as file:
                file.write(raw)
            length, frames = (None, None) if item["kind"] == "image" else media_length(path)
            refs.append(AssetRef(kind=AssetKind(item["kind"]), role=Role(item["role"]), sha256=hashlib.sha256(raw).hexdigest(), path=path, seconds=length, frames=frames, role_stated=True, replaces=item.get("replaces", "")))
            if item.get("view"):
                views.add(refs[-1].sha256)
        with replacement_views(views):
            yield refs


# Most visible details to list for a replacement shown in several pictures.
MAX_VIEW_ATTRIBUTES = 32
# A trigger phrase is a few words. Anything much longer is a list of training tags, which must not all be forced into the prompt.
MAX_TRIGGER_CHARS = 200
# Most of a description to pass on, per LoRA.
MAX_LORA_TEXT_CHARS = 600


def plain_text(value) -> str:
    """One line of plain text from a LoRA's metadata, which is often HTML."""
    text = html.unescape(re.sub(r"<[^>]*>", " ", str(value or "")))
    return " ".join(text.split())


def lora_notes(loras: str):
    """What the writer is told about the LoRAs, and the trigger phrases that must be in the brief letter for letter.
    A LoRA with trigger words is described by them, one without by its description."""
    from h3ir.lora import trigger_problem
    lines, triggers = [], []
    entries = json.loads(loras or "[]")
    # Share the room between LoRAs, so that many long descriptions don't push the last ones out.
    limit = min(MAX_LORA_TEXT_CHARS, 2000 // max(1, len(entries)))
    for lora in entries:
        name = plain_text(lora.get("name"))
        # A trigger is not HTML, and has to stay letter for letter.
        trigger = " ".join(str(lora.get("trigger") or "").split()).replace(";", ",").strip(" ,")
        description = plain_text(lora.get("description"))[:limit]
        usage = plain_text(lora.get("usage"))[:limit]
        if trigger and len(trigger) <= MAX_TRIGGER_CHARS:
            line = f"- {name}: its trigger words are: {trigger} . Write them exactly like that, letter for letter, where the prompt describes what they stand for."
            if not trigger_problem(trigger):
                clash = trigger_clash(triggers + [trigger])
                if clash:
                    print(f"[Swarm] OpenH3-IR: the LoRA trigger {trigger!r} is not forced into the brief, because {clash}. The writer is told about it instead.")
                    line = f"- {name}: it was trained on these tags, use only the ones that fit: {trigger}"
                else:
                    triggers.append(trigger)
        elif trigger:
            line = f"- {name}: it was trained on these tags, use only the ones that fit: {trigger[:MAX_LORA_TEXT_CHARS]}"
        else:
            line = f"- {name}: it has no trigger words. Its description: {description or 'none'}"
        lines.append(f"{line} Usage: {usage}" if usage else line)
    if not lines:
        return "", []
    head = ("LoRAs are loaded into the video model. Write the prompt so that each one has something to act on, going by its note, "
            "without going against the request. A note that is only about speed or quality needs nothing in the prompt.")
    return "\n".join([head, *lines]), triggers


# The trigger phrases of the compile in progress. OpenH3-IR renders them into the style sentence, where they have to keep their letters.
ACTIVE_TRIGGERS = ()
# OpenH3-IR's own style sentence function, kept when it is replaced.
original_style_sentence = None


def lower_first(text: str) -> str:
    """Lowercases a leading capital, except in an acronym like 'CGI'."""
    return text[0].lower() + text[1:] if text and text[0].isupper() and not text[:3].isupper() else text


def style_sentence_with_triggers(original, phrase: str, triggers) -> str:
    """OpenH3-IR's one-sentence style opening, with the LoRA trigger phrases kept as they were typed.
    A trigger goes first in the style list, and OpenH3-IR then (1) lowercases its first letter and drops a closing 'style' from it, so a trigger like 'Ghibli' is
    no longer in the brief and the LoRA does nothing, and (2) leaves the reference's own style, now second in the list, with its capital after 'with',
    which its own validator rejects as a malformed opening."""
    holders = {}
    protected = phrase or ""
    for trigger in sorted(set(triggers), key=len, reverse=True):
        if trigger in protected:
            holder = f"swarmtrigger{len(holders)}x"
            protected = protected.replace(trigger, holder)
            holders[holder] = trigger
    if not holders:
        return original(phrase)
    head, comma, rest = protected.partition(",")
    items = [lower_first(item.strip()) for item in rest.split(",") if item.strip()]
    sentence = original(f"{head}, {', '.join(items)}" if items else head)
    for holder, trigger in holders.items():
        if re.search(r"\bstyles?$", trigger, re.I):
            # The sentence adds 'style' after the first item itself.
            sentence = sentence.replace(f"{holder} style", holder, 1)
        sentence = sentence.replace(holder, trigger)
    return sentence


def install_style_sentence_fix():
    """Has OpenH3-IR's style sentence keep LoRA triggers as typed, and lowercase the style that a trigger pushed to second place."""
    try:
        from h3ir import render
    except ImportError:
        return
    global original_style_sentence
    original = original_style_sentence = render.style_sentence

    def style_sentence(phrase):
        return style_sentence_with_triggers(original, phrase, ACTIVE_TRIGGERS) if ACTIVE_TRIGGERS else original(phrase)

    render.style_sentence = style_sentence


def trigger_clash(triggers):
    """Why the last of these LoRA trigger phrases cannot go into the brief's style sentence, or None.
    OpenH3-IR puts a trigger in that sentence as it is, and then rejects the whole brief if the sentence reads as malformed or the trigger reads as on-screen text."""
    if original_style_sentence is None:
        return None
    from h3ir.validate import STYLE_OPENING_FAULTS, UNICODE_HAZARDS
    if '"' in triggers[-1]:
        return "a double quote reads as on-screen text"
    hazard = next((char for char in triggers[-1] if char in UNICODE_HAZARDS), None)
    if hazard:
        return f"U+{ord(hazard):04X} changes how text is tokenized"
    sentence = style_sentence_with_triggers(original_style_sentence, f"{' '.join(triggers)}, soft light", triggers)
    fault = next((why for pattern, why in STYLE_OPENING_FAULTS if pattern.search(sentence)), None)
    return f"it makes the style sentence malformed ({fault})" if fault else None


@contextlib.contextmanager
def lora_registry(triggers):
    """Lists the trigger phrases in OpenH3-IR's own LoRA registry for one compile, which makes it place them in the brief letter for letter."""
    global ACTIVE_TRIGGERS
    if not triggers:
        yield []
        return
    from h3ir.config import get_config, set_config
    config = get_config()
    with tempfile.TemporaryDirectory(prefix="swarm_openh3ir_lora_") as folder:
        chosen = []
        for index, trigger in enumerate(triggers):
            os.mkdir(os.path.join(folder, str(index)))
            with open(os.path.join(folder, str(index), "howtouse.md"), "w", encoding="utf-8") as file:
                file.write(f'---\nid: swarm{index}\ntriggers:\n  - text: "{trigger}"\n---\n')
            chosen.append({"id": f"swarm{index}"})
        set_config(dataclasses.replace(config, paths=dataclasses.replace(config.paths, lora_dirs=(Path(folder),))))
        ACTIVE_TRIGGERS = tuple(triggers)
        try:
            yield chosen
        finally:
            ACTIVE_TRIGGERS = ()
            set_config(config)


def cite_views(brief: str, subjects: list) -> str:
    """Adds back any picture of the replacement that the language model left out of its definition."""
    newcomers = {subject.taken_over_by for subject in subjects if subject.taken_over_by}
    for newcomer in [subject for subject in subjects if subject.label in newcomers]:
        pictures = [source for source in newcomer.sources if source.startswith("<Picture")]
        line = re.search(rf"^<Subject \d+> is\b.*{re.escape(pictures[0])}.*$", brief, re.MULTILINE) if len(pictures) > 1 else None
        missing = [picture for picture in pictures if line and picture not in line.group(0)]
        if missing:
            brief = f"{brief[:line.end()]} It is also shown from other views in {', '.join(missing)}.{brief[line.end():]}"
    return brief


def compile_brief_for(backend, prompt, refs, seconds, aspect, creativity, effort, no_music, shots, seed, direction, constraints=(), loras="[]"):
    """Compiles one prompt into one H3 brief."""
    import copy
    from h3ir.compile import CompilerInvariantError, compile_brief
    from h3ir.models import Brief, DialogueLine
    from h3ir.plan import ProfileOptions
    spoken = SPEAKS.findall(prompt)
    intent = SPEAKS.sub(lambda m: f'"{m.group(1)}"', prompt)
    notes, triggers = lora_notes(loras)
    direction = direction.strip()
    if notes:
        # The director's notes reach both the planner and the writer. OpenH3-IR refuses more than 5000 characters of them,
        # so the LoRA notes only get the room that the user's own direction leaves.
        direction = f"{direction}\n\n{notes}".strip()[:max(5000, len(direction))]
    def compile_with(forced):
        with lora_registry(forced) as chosen:
            brief = Brief(intent=intent, assets=copy.deepcopy(refs), seconds=seconds, aspect=aspect, creativity=creativity, effort=effort, silent=no_music,
                          shots=shots or None, constraints=list(constraints), dialogue=[DialogueLine(text=line) for line in spoken], loras=chosen,
                          director_profile={"name": "Custom", "notes": direction} if direction else None)
            return compile_brief(brief, backend=backend, opts=ProfileOptions(name=backend_profile()), seed=seed,
                                 thinking_prose=effort == "max", thinking_planning=False)

    try:
        document = compile_with(triggers)
    except CompilerInvariantError as ex:
        if not triggers:
            raise
        # Whatever it is about the triggers that OpenH3-IR's own checks reject, the LoRA is still loaded in the video model, so the video is better made than refused.
        print(f"[Swarm] OpenH3-IR could not write a brief with the LoRA trigger(s) {triggers!r} in it ({ex}). Compiling again without forcing them in.")
        document = compile_with([])
    question = document.provenance.get("clarification")
    if question:
        raise ValueError(f"OpenH3-IR needs a decision before it can write this brief: {question.get('question')}")
    if not document.ok:
        raise ValueError("OpenH3-IR refused this brief: " + "; ".join(str(finding) for finding in document.errors))
    if document.fell_back:
        print(f"[Swarm] OpenH3-IR fell back to a basic draft: {document.fallback_reason}")
    written = cite_views(document.prompt, document.plan.subjects)
    print(f"[Swarm] OpenH3-IR compiled brief:\n{written}")
    return written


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
        return backend.chat([{"role": "user", "content": ask}], thinking=True, temperature=0.4, seed=seed, max_tokens=11000).content
    except Exception as ex:
        print(f"[Swarm] OpenH3-IR could not plan the clips, continuing without it: {ex}")
        return ""


def plan_clips(backend, prompt: str, count: int, seconds: float, seed: int, notes: str = ""):
    """Asks the language model to describe what stays the same, and to divide one video idea into consecutive parts, one per clip.
    Returns (parts, scene, music)."""
    ask = (f"A single continuous video is generated as {count} consecutive clips of about {seconds:.0f} seconds each, without any camera cuts. "
           f"{SHARED_ASK} Then split the idea below into exactly {count} parts, in order, one per clip. Each part is one or two plain sentences saying "
           "what happens during that clip, starting where the part before it ends. Together they must tell the idea from start to end without repeating "
           "actions. Do not write timestamps, shot numbers, or camera jargon. "
           'Keep every @speaks("...") exactly as written, in exactly one part.\n'
           f"Answer with only these lines, 'SCENE: ...', 'MUSIC: ...', then 'PART 1: ...' to 'PART {count}: ...', and nothing else.") + (f"\n\n{notes}" if notes else "") + f"\n\nIdea:\n{prompt}"
    parts, scene, music = parse_plan(ask_model(backend, ask, seed), count)
    return fit_parts(parts, count, prompt), scene, music


def plan_shared(backend, prompt: str, sections, seed: int, notes: str = ""):
    """(scene, music) for clips whose prompts the user already wrote."""
    ask = (f"A single continuous video is generated clip by clip, without any camera cuts. {SHARED_ASK}\n"
           "Answer with only those two lines, and nothing else.") + (f"\n\n{notes}" if notes else "") + "\n\nVideo:\n" + "\n".join(dict.fromkeys([prompt, *sections]))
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
        return {"required": {"prompt": ("STRING", {"multiline": True, "default": ""}), **common_inputs()}, "optional": optional_inputs()}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("prompt",)
    FUNCTION = "compile"
    # An output node is always visited, even when cached, so SwarmUI always receives the brief for the metadata.
    OUTPUT_NODE = True
    DESCRIPTION = "Compiles a prompt and its references into a MiniMax H3 brief with OpenH3-IR, using a local language model only."

    def compile(self, prompt, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets, gpu_swap=False, loras="[]"):
        with local_backend(llm_url, llm_model) as backend, asset_refs(assets) as refs, gpu_turn(gpu_swap, llm_url):
            brief = compile_brief_for(backend, prompt, refs, seconds, aspect, creativity, effort, no_music, shots, seed, direction, loras=loras)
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
            **common_inputs()}, "optional": optional_inputs()}

    CATEGORY = "SwarmUI/video"
    RETURN_TYPES = ("STRING",) * MAX_CLIPS
    RETURN_NAMES = tuple(f"clip_{i + 1}" for i in range(MAX_CLIPS))
    FUNCTION = "compile"
    OUTPUT_NODE = True

    def compile(self, prompt, count, parts, durations, seconds, aspect, creativity, effort, no_music, shots, seed, llm_url, llm_model, direction, assets, gpu_swap=False, loras="[]"):
        import comfy.model_management
        given = [str(part) for part in json.loads(parts or "[]") if str(part).strip()]
        lengths = [float(length) for length in json.loads(durations or "[]")]
        with local_backend(llm_url, llm_model) as backend, asset_refs(assets) as refs, gpu_turn(gpu_swap, llm_url):
            scene, music = "", ""
            # The shared scene fixes the place, light and look for every clip, so it has to know about the LoRAs too.
            notes = lora_notes(loras)[0]
            if given:
                sections = [given[min(i, len(given) - 1)] for i in range(count)]
                if count > 1:
                    scene, music = plan_shared(backend, prompt, sections, seed, notes)
            elif count == 1:
                sections = [prompt]
            else:
                sections, scene, music = plan_clips(backend, prompt, count, seconds, seed, notes)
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
                    brief = compile_brief_for(backend, request, refs, length, aspect, creativity, effort, no_music, shots, seed, direction, constraints, loras)
                    done[key] = with_music(brief, music) if music else brief
                briefs.append(done[key])
        shown = "\n\n".join(f"--- Clip {i + 1} ---\n{brief}" for i, brief in enumerate(briefs))
        return {"ui": {"swarm_openh3ir_prompt": [shown]}, "result": tuple(briefs) + ("",) * (MAX_CLIPS - len(briefs))}


install_guard()
install_card_repair()
install_style_sentence_fix()
try:
    from server import PromptServer
    PromptServer.instance.add_on_prompt_handler(scrub_remote_compile)
except Exception as ex:
    print(f"[Swarm] OpenH3-IR prompt guard could not be registered: {ex}")

NODE_CLASS_MAPPINGS = {
    "SwarmOpenH3IRPrompt": SwarmOpenH3IRPrompt,
    "SwarmOpenH3IRClipPrompts": SwarmOpenH3IRClipPrompts,
}
