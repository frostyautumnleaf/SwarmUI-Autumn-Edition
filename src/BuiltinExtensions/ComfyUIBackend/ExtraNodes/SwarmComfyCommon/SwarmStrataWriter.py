"""Writes text with the MiniMax H3 text encoder and its generation tail on every GPU at once, through the strata-qwen3vl engine.

The engine (https://github.com/frostyautumnleaf/strata-autumn-edition, engine/src/qwen3vl) is a separate program that SwarmUI builds on request. It reads the same two model
files that ComfyUI does, splits every layer over the GPUs, and gives all of its video memory back when it ends, which is as soon as the text is written.
"""
import collections
import gc
import json
import os
import queue
import struct
import subprocess
import threading
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), *[".."] * 5))
STOP_TOKENS = (151643, 151645)
KV_BYTES_PER_TOKEN = 64 * 8 * 128 * 2 * 2
# The least video memory the engine takes on each GPU besides its share of the weights and of the text: its CUDA context, its work buffers and its reserve.
OVERHEAD_BYTES = 400 * 1024 ** 2


class StrataUnavailable(Exception):
    """The engine cannot write this text here, so ComfyUI has to."""


def engine_path() -> str:
    """Where the engine's program is, whether or not it is installed."""
    return os.environ.get("SWARM_STRATA_QWEN3VL") or os.path.join(ROOT, "dlbackend", "strata_qwen3vl", "strata-autumn-edition", "build-qwen3vl", "strata-qwen3vl")


def weight_bytes(path: str) -> int:
    """How many bytes of a model file the engine puts on the GPUs: the language layers, the final norm and the head."""
    with open(path, "rb") as file:
        header = json.loads(file.read(struct.unpack("<Q", file.read(8))[0]))
    ranges = [entry["data_offsets"] for name, entry in header.items() if name.startswith(("model.layers.", "model.norm.", "model.lm_head."))]
    return sum(end - start for start, end in ranges)


def split_weights(total: int, room: list[int]) -> list[float]:
    """Each GPU's share of the weights: the same for all if they fit, else the smaller GPUs are filled and the others take the rest."""
    if sum(room) < total or min(room) <= 0:
        raise StrataUnavailable(f"the model needs {total / 1024 ** 3:.1f} GiB of free video memory, and the GPUs have room for {sum(max(0, r) for r in room) / 1024 ** 3:.1f} GiB of it")
    shares = [0.0] * len(room)
    left, open_gpus = float(total), sorted(range(len(room)), key=lambda i: room[i])
    while open_gpus:
        gpu = open_gpus.pop(0)
        shares[gpu] = min(room[gpu], left / (len(open_gpus) + 1))
        left -= shares[gpu]
    return shares


def model_files(clip, tail_name: str) -> list[str]:
    """The files of the connected text encoder and of the tail."""
    import folder_paths
    source = getattr(clip.patcher, "cached_patcher_init", None)
    paths = source[1][0] if source else None
    if isinstance(paths, str):
        paths = [paths]
    if not paths or len(paths) != 1 or not str(paths[0]).endswith(".safetensors"):
        raise StrataUnavailable("the text encoder was not loaded from one '.safetensors' file")
    if clip.patcher.patches:
        raise StrataUnavailable("the text encoder has LoRAs applied")
    return [str(paths[0]), folder_paths.get_full_path_or_raise("text_encoders", tail_name)]


def read_prompt(clip, tokens):
    """The prompt as the engine takes it: the header lines and the raw arrays. Pictures go through ComfyUI's vision tower first."""
    import comfy.model_management
    import torch
    batches = next(iter(tokens.values())) if isinstance(tokens, dict) else tokens
    if len(batches) != 1:
        raise StrataUnavailable("the prompt has several batches")
    entries = [entry[0] for entry in batches[0]]
    ids = [int(entry) for entry in entries if not isinstance(entry, dict) and not torch.is_tensor(entry)]
    if len(ids) == len(entries):
        return {"tokens": len(ids)}, [torch.tensor(ids, dtype=torch.int32)]
    stage = clip.cond_stage_model
    wrapper = getattr(stage, stage.clip)
    device = clip.patcher.load_device
    comfy.model_management.load_models_gpu([clip.patcher])
    previous = wrapper.execution_device
    wrapper.execution_device = device
    try:
        embeds, _, _, info = wrapper.process_tokens([entries], device)
        positions, _, deepstack = wrapper.transformer.build_image_inputs(embeds, info)
    finally:
        wrapper.execution_device = previous
    if positions is None or deepstack is None or any(part.get("type") != "image" for part in info):
        raise StrataUnavailable("the prompt has other inputs than text and pictures")
    rows = []
    for part in sorted(info, key=lambda part: part["index"]):
        ids[part["index"]:part["index"]] = [0] * part["size"]
        rows.extend(range(part["index"], part["index"] + part["size"]))
    positions = positions.reshape(3, -1)
    if len(ids) != embeds.shape[1] or positions.shape[1] != len(ids) or any(layer.shape[0] != len(rows) for layer in deepstack):
        raise StrataUnavailable("the pictures in the prompt could not be lined up with its text")
    arrays = [torch.tensor(ids, dtype=torch.int32), positions.to("cpu", torch.int32), torch.tensor(rows, dtype=torch.int32), embeds[0][rows].to("cpu", torch.float32)]
    arrays.extend(layer.to("cpu", torch.float32) for layer in deepstack)
    return {"tokens": len(ids), "positions": 1, "visual": len(rows), "deepstack": len(deepstack)}, arrays


def write_tokens(clip, tail_name: str, tokens, options: dict) -> list[int]:
    """Writes the answer to a prompt and returns its token ids. Takes the same arguments as the Guide's own function for this."""
    import comfy.model_management
    import comfy.utils
    import torch
    engine = engine_path()
    if not os.path.isfile(engine):
        raise StrataUnavailable("its engine is not installed. Click 'Set up multi-GPU enhancement' in SwarmUI's 'MiniMax H3 Guide' group")
    started = time.perf_counter()
    files = model_files(clip, tail_name)
    head, arrays = read_prompt(clip, tokens)
    max_new = int(options.get("max_length", 128))
    head.update({
        "max_new": max_new,
        "sample": int(bool(options.get("do_sample", True))),
        "temperature": float(options.get("temperature", 1.0)),
        "top_k": int(options.get("top_k", 64)),
        "top_p": float(options.get("top_p", 0.95)),
        "min_p": float(options.get("min_p", 0.0)),
        "repetition_penalty": float(options.get("repetition_penalty", 1.0)),
        "presence_penalty": float(options.get("presence_penalty", 0.0)),
        "seed": int(options.get("seed", 0)) & 0xFFFFFFFFFFFFFFFF,
        "stop": " ".join(str(token) for token in STOP_TOKENS),
    })
    request = ("".join(f"{key} {value}\n" for key, value in head.items()) + "end\n").encode()
    request += b"".join(array.contiguous().numpy().tobytes() for array in arrays)
    # The engine needs the GPUs to itself. ComfyUI loads its models again when it next uses them.
    if hasattr(comfy.model_management, "reset_cast_buffers"):
        comfy.model_management.reset_cast_buffers()
    comfy.model_management.unload_all_models()
    gc.collect()
    comfy.model_management.soft_empty_cache(True)
    count = torch.cuda.device_count()
    text_bytes = (head["tokens"] + max_new) * KV_BYTES_PER_TOKEN // max(1, count)
    room = [torch.cuda.mem_get_info(gpu)[0] - OVERHEAD_BYTES - text_bytes for gpu in range(count)]
    shares = split_weights(sum(weight_bytes(path) for path in files), room)
    command = [engine, "--die-with-parent", "--cards", ",".join(str(gpu) for gpu in range(count)), "--shares", ",".join(f"{share / max(shares):.4f}" for share in shares)]
    for path in files:
        command += ["--model", path]
    lines, log = queue.Queue(), collections.deque(maxlen=20)

    def read_answers(stream):
        for line in stream:
            lines.put(line.decode("utf-8", "replace").strip())
        lines.put(None)

    def read_log(stream):
        for line in stream:
            log.append(line.decode("utf-8", "replace").rstrip())

    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        threading.Thread(target=read_answers, args=(process.stdout,), daemon=True).start()
        threading.Thread(target=read_log, args=(process.stderr,), daemon=True).start()
        try:
            process.stdin.write(request)
            process.stdin.close()
        except OSError:
            pass # It ended early, and says why in its answers.
        written, times = [], {}
        progress = comfy.utils.ProgressBar(max_new)
        while True:
            comfy.model_management.throw_exception_if_processing_interrupted()
            try:
                line = lines.get(timeout=0.1)
            except queue.Empty:
                continue
            if line is None:
                raise StrataUnavailable("its engine stopped unexpectedly: " + (" | ".join(list(log)[-3:]) or "no message"))
            kind, _, rest = line.partition(" ")
            if kind == "tok":
                written.append(int(rest))
                progress.update(1)
            elif kind == "error":
                raise StrataUnavailable("its engine reported: " + rest)
            elif kind in ("ready", "prompt"):
                times[kind] = time.perf_counter() - started
            elif kind == "done":
                break
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
    total = time.perf_counter() - started
    print(f"[Swarm] Multi-GPU enhancement: {len(written)} tokens on {count} GPUs in {total:.1f}s (model ready after {times.get('ready', 0):.1f}s, {head['tokens']} prompt tokens read after "
          f"{times.get('prompt', 0):.1f}s, then {len(written) / max(0.001, total - times.get('prompt', 0)):.1f} tokens per second).")
    return written
