"""Multi-GPU generation for MiniMax H3: one generation split across every GPU (sequence parallelism).

Every model call of the sampler is shared by all GPUs at once, so a single video is generated faster
(this is not batching, which would only make several videos in the same time).
- Each GPU gets its own copy of the model through ComfyUI's multi-GPU clones, so weights stream to each card
  with the same dynamic VRAM loading as the main model, and LoRAs and other model patches carry over.
- The copies stream their weights from the main model's pinned RAM copy instead of each pinning (and reading from disk) their own,
  so the model is read from disk and held in RAM once, however many GPUs share it.
- The packed token sequence is cut into one contiguous share per GPU. Each GPU runs the norms, projections and
  MLPs of every block on its own share.
- For attention, the GPUs swap queries, keys and values so each one holds the whole sequence for its own share
  of the attention heads (Ulysses-style all-to-all), computes exact full attention for those heads, and swaps
  the results back. Heads are independent, so this is the same math as a single-GPU run: nothing is skipped,
  approximated or quantized beyond what the single-GPU run does.
- The swaps run on side streams in chunks of heads, so while a GPU computes attention for one chunk the next chunk
  is still being copied in and the previous chunk's results are being copied out.
- Token and head shares follow each GPU's measured speed, so a slower or thermally throttled card does not hold up the others.
"""
import functools, logging, threading, time, weakref

import torch

import comfy.ldm.minimax.model as h3
import comfy.model_management, comfy.model_prefetch, comfy.multigpu, comfy.patcher_extension, comfy.pinned_memory, comfy.quant_ops
from comfy_api.latest import io

try:
    # comfyui-autumn-edition has its own, faster version of this file's code. What is here serves other ComfyUI versions.
    import comfy.ldm.minimax.parallel as native_split
except ImportError:
    native_split = None

KEY = "swarm_multigpu_sequence_parallel"
# How many pieces each GPU's attention heads are cut into, so copies of one piece overlap attention on another.
HEAD_CHUNKS = 4
# Every this many blocks, each GPU times its share of the work, to balance the next model call.
TIMED_BLOCK_INTERVAL = 8


def split_ranges(total, parts):
    """Splits 'total' items into 'parts' contiguous (start, stop) ranges whose sizes differ by at most one."""
    base, extra = divmod(total, parts)
    ranges = []
    start = 0
    for i in range(parts):
        size = base + (1 if i < extra else 0)
        ranges.append((start, start + size))
        start += size
    return ranges


def weighted_ranges(total, weights):
    """Splits 'total' items into contiguous (start, stop) ranges sized in proportion to 'weights', at least one item each."""
    count = len(weights)
    weight_sum = sum(weights)
    ranges = []
    start = 0
    used = 0.0
    for i, weight in enumerate(weights):
        used += weight
        stop = total if i == count - 1 else int(round(total * used / weight_sum))
        stop = max(stop, start + 1)
        stop = min(stop, total - (count - 1 - i))
        ranges.append((start, stop))
        start = stop
    return ranges


class Balancer:
    """Tracks how fast each GPU does its share, to size the shares of the next model call.

    GPUs record CUDA timing events around their own attention work, which waits on neither another GPU nor weight loading, so the times show
    each card's real speed (cards that run hot clock down, sometimes a lot). The same speed applies to their share of tokens."""

    def __init__(self, count):
        self.count = count
        # relative speed of each GPU, averaging 1
        self.speeds = [1.0] * count
        # per GPU: (heads, start event, end event) of timed attention chunks
        self.samples = [[] for _ in range(count)]
        # the head split last written to the log
        self.logged_heads = None

    def update(self):
        """Folds in the timings of the previous model call."""
        rates = []
        for rank in range(self.count):
            samples = self.samples[rank]
            self.samples[rank] = []
            heads = 0
            elapsed = 0.0
            for units, start, end in samples:
                try:
                    end.synchronize()
                    elapsed += start.elapsed_time(end)
                    heads += units
                except RuntimeError:
                    # not recorded: that call failed partway
                    continue
            rates.append(heads / elapsed if elapsed > 0 else None)
        if None in rates:
            return
        mean = sum(rates) / self.count
        for rank in range(self.count):
            # smooth over calls, and never give one GPU less than a quarter or more than four times an even share
            speed = 0.5 * self.speeds[rank] + 0.5 * rates[rank] / mean
            self.speeds[rank] = min(max(speed, 0.25), 4.0)
        mean = sum(self.speeds) / self.count
        self.speeds = [speed / mean for speed in self.speeds]

    def record(self, rank, heads, stream):
        """Starts timing attention for 'heads' heads on 'stream'. Returns the end event, to record after that attention is queued."""
        start = torch.cuda.Event(enable_timing=True)
        end = torch.cuda.Event(enable_timing=True)
        start.record(stream)
        self.samples[rank].append((heads, start, end))
        return end


# main diffusion model -> its Balancer
_balancers = weakref.WeakKeyDictionary()


def local_segments(mod_segments, start, stop, device):
    """Clips the packed sequence's (start, stop, mod_row) modulation segments to one GPU's token range, in local positions."""
    result = []
    for a, b, row in mod_segments:
        lo = max(a, start)
        hi = min(b, stop)
        if lo >= hi:
            continue
        if isinstance(row, torch.Tensor):
            row = row[lo - a:hi - a].to(device)
        result.append((lo - start, hi - start, row))
    return result


_copy_streams = {}
_copy_streams_lock = threading.Lock()


def copy_streams(source, dest):
    """The (send, receive) side streams for copies from device 'source' to device 'dest', made once and reused."""
    with _copy_streams_lock:
        streams = _copy_streams.get((source, dest))
        if streams is None:
            streams = (torch.cuda.Stream(device=source), torch.cuda.Stream(device=dest))
            _copy_streams[(source, dest)] = streams
        return streams


class Exchange:
    """All-to-all swaps between the per-GPU threads of one model call.

    Every buffer is allocated and freed by the thread of the GPU it lives on, on that GPU's compute stream, inside the block that made it (ComfyUI may
    be recording the main thread's allocations per block). Copies run on side streams and are ordered with CUDA events, so no thread blocks on GPU work:
    - a receiver allocates its buffers up front, then queues copies that wait for the sender's pieces and for its own buffers;
    - compute reads a received buffer only after that copy's event;
    - a sender keeps its pieces until release(), which makes its compute stream wait for every receiver's copies before the pieces are freed."""

    def __init__(self, devices):
        self.devices = devices
        self.count = len(devices)
        self.barrier = threading.Barrier(self.count)
        # slots[source] = (pieces[dest][chunk], ready[chunk]): what 'source' sends in the current swap
        self.slots = [None] * self.count
        # done[source][dest] = event that passes once every copy 'dest' made of the pieces of 'source' has finished
        self.done = [[None] * self.count for _ in range(self.count)]

    def swap(self, rank, outgoing, ready, buffers, buffers_ready):
        """'outgoing[dest][c]' is piece c for rank 'dest', on this rank's device, written once CUDA event 'ready[c]' (recorded on this rank's
        compute stream) has passed. 'buffers[source][c]' is where piece c from 'source' lands (None for this rank), allocated on this rank's compute
        stream before 'buffers_ready' was recorded on it. Returns 'events[source][c]': compute must wait for it before reading 'buffers[source][c]'."""
        self.slots[rank] = (outgoing, ready)
        self.barrier.wait()
        device = self.devices[rank]
        compute = torch.cuda.current_stream(device)
        events = [None] * self.count
        # start with the next rank, so the senders are spread out instead of everyone reading rank 0 first
        for step in range(1, self.count):
            source = (rank + step) % self.count
            pieces, piece_ready = self.slots[source]
            send, receive = copy_streams(self.devices[source], device)
            receive.wait_event(buffers_ready)
            received = []
            for c, piece in enumerate(pieces[rank]):
                target = buffers[source][c]
                if target is None or target.shape != piece.shape or target.dtype != piece.dtype:
                    # unexpected shape or dtype: allocate now, which makes this copy wait for everything already queued on compute
                    target = torch.empty(piece.shape, dtype=piece.dtype, device=device)
                    buffers[source][c] = target
                    receive.wait_stream(compute)
                send.wait_event(piece_ready[c])
                # a cross-device copy runs on the source device's current stream and syncs with the destination's: point both at the side streams
                with torch.cuda.stream(send), torch.cuda.stream(receive):
                    target.copy_(piece, non_blocking=True)
                event = torch.cuda.Event()
                event.record(receive)
                received.append(event)
            piece = pieces = None
            events[source] = received
            # copies on one receive stream finish in order, so the last event covers them all
            self.done[source][rank] = received[-1] if len(received) > 0 else None
        return events

    def release(self, rank):
        """After a swap: once every rank has queued its copies, makes this rank's compute stream wait for the copies of its pieces and drops them
        from the exchange. The caller then drops its own references, so the pieces are freed on this thread, in stream order after the copies."""
        self.barrier.wait()
        compute = torch.cuda.current_stream(self.devices[rank])
        for dest in range(self.count):
            event = self.done[rank][dest]
            if event is not None:
                compute.wait_event(event)
            self.done[rank][dest] = None
        self.slots[rank] = None

    def abort(self):
        self.barrier.abort()


class ParallelAttention:
    """Drop-in for one DiT block's attention: exact full-sequence attention, with heads split across the GPUs."""

    def __init__(self, attn, rank, exchange, token_ranges, head_chunks, balancer=None):
        self.attn = attn
        self.rank = rank
        self.exchange = exchange
        self.token_ranges = token_ranges
        self.head_chunks = head_chunks
        # set on the blocks that time their work
        self.balancer = balancer

    def __call__(self, x, rope_freqs=None, transformer_options={}):
        attn = self.attn
        rank = self.rank
        exchange = self.exchange
        balancer = self.balancer
        s = x.shape[0]
        heads, head_dim = attn.heads, attn.head_dim
        q, k, v = attn.qkv_proj(x).split(heads * head_dim, dim=-1)
        v = v.view(s, heads, head_dim)
        # same per-token RMSNorm + rope as the stock block, applied to this GPU's tokens
        if rope_freqs is not None:
            q = q.view(1, s, heads, head_dim)
            k = k.view(1, s, heads, head_dim)
            rot = rope_freqs.shape[-3] * 2
            if comfy.model_management.in_training:
                with attn.q_norm.cast_weight(q) as (qw, _), attn.k_norm.cast_weight(k) as (kw, _):
                    q, k = h3.eager.rms_rope_split_half(q, k, rope_freqs, qw, kw, epsilon=attn.q_norm.eps, rot_dim=rot)
            else:
                qw = comfy.model_management.cast_to(attn.q_norm.weight, device=x.device)
                kw = comfy.model_management.cast_to(attn.k_norm.weight, device=x.device)
                comfy.quant_ops.ck.rms_rope_split_half_(q, k, rope_freqs, qw, kw, epsilon=attn.q_norm.eps, rot_dim=rot)
            q = q[0]
            k = k[0]
        else:
            q = attn.q_norm(q.view(s, heads, head_dim))
            k = attn.k_norm(k.view(s, heads, head_dim))
        compute = torch.cuda.current_stream(x.device)
        my_chunks = self.head_chunks[rank]
        # send every GPU this GPU's tokens for each chunk of that GPU's heads, as [tokens, 3 * chunk heads, head_dim] pieces
        outgoing = [[torch.cat([q[:, a:b], k[:, a:b], v[:, a:b]], dim=1) for a, b in chunks] for chunks in self.head_chunks]
        dtype = outgoing[rank][0].dtype
        del q, k, v
        # this GPU's heads for every GPU's tokens
        qkv_in = []
        for source, (start, stop) in enumerate(self.token_ranges):
            if source == rank:
                qkv_in.append(outgoing[rank])
            else:
                qkv_in.append([torch.empty((stop - start, 3 * (b - a), head_dim), dtype=dtype, device=x.device) for a, b in my_chunks])
        ready = torch.cuda.Event()
        ready.record(compute)
        qkv_events = exchange.swap(rank, outgoing, [ready] * HEAD_CHUNKS, qkv_in, ready)
        # where the other GPUs' heads for this GPU's tokens land, allocated before the attention work is queued so copies into them need not wait for it
        start, stop = self.token_ranges[rank]
        results_in = []
        for source, chunks in enumerate(self.head_chunks):
            results_in.append(None if source == rank else [torch.empty((stop - start, (b - a) * head_dim), dtype=dtype, device=x.device) for a, b in chunks])
        results_ready = torch.cuda.Event()
        results_ready.record(compute)
        results = [[] for _ in self.token_ranges]
        result_events = []
        for c, (a, b) in enumerate(my_chunks):
            chunk_heads = b - a
            for source in range(len(qkv_in)):
                if qkv_events[source] is not None:
                    compute.wait_event(qkv_events[source][c])
            timer = None if balancer is None else balancer.record(rank, chunk_heads, compute)
            qkv = torch.cat([chunks[c] for chunks in qkv_in], dim=0)
            q = qkv[:, :chunk_heads].transpose(0, 1).unsqueeze(0)
            k = qkv[:, chunk_heads:2 * chunk_heads].transpose(0, 1).unsqueeze(0)
            v = qkv[:, 2 * chunk_heads:].transpose(0, 1).unsqueeze(0)
            del qkv
            out = h3.optimized_attention(h3.AttentionTensorContainer(q), h3.AttentionTensorContainer(k), h3.AttentionTensorContainer(v), chunk_heads,
                                         preferred_attention=attn.comfy_attention, mask=None, skip_reshape=True, transformer_options=transformer_options)
            del q, k, v
            if timer is not None:
                timer.record(compute)
            out = out.squeeze(0)
            # each GPU gets its own tokens of this chunk's heads back
            for owner, (token_start, token_stop) in enumerate(self.token_ranges):
                results[owner].append(out[token_start:token_stop].contiguous())
            del out
            event = torch.cuda.Event()
            event.record(compute)
            result_events.append(event)
        exchange.release(rank)
        del outgoing, qkv_in
        result_events_in = exchange.swap(rank, results, result_events, results_in, results_ready)
        # rank order, then chunk order, is head order
        pieces = []
        for source in range(len(results_in)):
            if source == rank:
                pieces.extend(results[rank])
                continue
            for c, piece in enumerate(results_in[source]):
                compute.wait_event(result_events_in[source][c])
                pieces.append(piece)
        out = torch.cat(pieces, dim=1)
        del pieces, results_in
        exchange.release(rank)
        del results
        return attn.out_proj(out)


# On a multi-GPU copy's module: weakref to the main model's module whose pinned weights it reads.
PIN_SOURCE = "_swarm_multigpu_pin_source"
# On a pinned weight buffer: (event, weight) recorded when it was last filled, with the weight it was filled from.
PIN_FILLED = "_swarm_multigpu_pin_filled"


class PinSharing:
    """Lets the multi-GPU copies stream weights from the main model's pinned RAM (ComfyUI otherwise pins, and reads from disk, a copy per GPU).

    A copy uses a pin only after the transfer that filled it has finished on the GPU, which means the RAM side is complete. Until then the copy reads
    that weight from the model file, without pinning. Before ComfyUI frees or reuses pins (under RAM pressure), sharing pauses and every transfer
    already queued from a pin finishes."""
    lock = threading.RLock()
    # thread id -> pin handed to a weight load that has not queued its transfer yet
    pending = {}
    # thread id -> True right after a copy was refused its own pin, so the lookup that follows returns nothing either
    refused = {}
    paused = False
    installed = False


def sharing_source(module):
    """The main model module whose pins 'module' (part of a multi-GPU copy) reads, or None to use ComfyUI's own pin handling."""
    ref = module.__dict__.get(PIN_SOURCE)
    pin_state = module.__dict__.get("_pin_state")
    if ref is None or pin_state is None or pin_state.get("writable", False):
        return None
    return ref()


def shared_pin(module, source, subset):
    """'source''s pin for 'subset' if it is registered and completely filled from the weight it holds now, else None."""
    thread = threading.get_ident()
    with PinSharing.lock:
        PinSharing.pending.pop(thread, None)
        if PinSharing.refused.pop(thread, False) or PinSharing.paused:
            return None
        source_state = source.__dict__.get("_pin_state")
        pins = source.__dict__.get("_pins")
        module_pin = None if pins is None else pins.get(subset)
        if source_state is None or source_state.get("writable", False) or module_pin is None or not module_pin.get("registered", False):
            return None
        pin = module_pin.get("pin")
        filled = getattr(pin, PIN_FILLED, None)
        if filled is None or filled[1] is not source.weight or not filled[0].query():
            return None
        PinSharing.pending[thread] = pin
        return pin


def stop_sharing():
    """ComfyUI is about to free or reuse pinned weights: stop handing them out, and let every transfer already queued from them finish."""
    thread = threading.get_ident()
    with PinSharing.lock:
        PinSharing.paused = True
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with PinSharing.lock:
            waiting = any(t != thread for t in PinSharing.pending)
        if not waiting:
            break
        time.sleep(0.001)
    for index in range(torch.cuda.device_count()):
        torch.cuda.synchronize(index)


def before_ram_unload(patcher):
    stop_sharing()


def install_pin_sharing():
    """Wraps ComfyUI's pin lookups, pinning, pin reuse and gathered casts (once per process) so multi-GPU copies can share the main model's pins."""
    if PinSharing.installed:
        return
    PinSharing.installed = True
    original_get_pin = comfy.pinned_memory.get_pin
    original_pin_memory = comfy.pinned_memory.pin_memory
    original_steal_pin = comfy.pinned_memory._steal_pin
    original_cast_to_gathered = comfy.model_management.cast_to_gathered

    def get_pin(module, subset="weights"):
        source = sharing_source(module)
        if source is None:
            return original_get_pin(module, subset)
        return shared_pin(module, source, subset)

    def pin_memory(module, subset="weights", size=None):
        if sharing_source(module) is None:
            return original_pin_memory(module, subset, size)
        with PinSharing.lock:
            PinSharing.refused[threading.get_ident()] = True
        return None

    def steal_pin(*args, **kwargs):
        # the victim's pin is about to be refilled with another weight
        stop_sharing()
        return original_steal_pin(*args, **kwargs)

    def cast_to_gathered(tensors, r, non_blocking=False, stream=None, r2=None):
        if r is not None and r.device.type == "cpu" and getattr(r.untyped_storage(), "_comfy_hostbuf", None) is not None:
            # a pin is being filled: not readable by the copies until this fill's transfer has finished
            with PinSharing.lock:
                if hasattr(r, PIN_FILLED):
                    delattr(r, PIN_FILLED)
            original_cast_to_gathered(tensors, r, non_blocking=non_blocking, stream=stream, r2=r2)
            event = torch.cuda.Event()
            if stream is not None:
                event.record(stream)
            else:
                event.record(torch.cuda.current_stream(r2.device if r2 is not None else None))
            setattr(r, PIN_FILLED, (event, tensors[0]))
            with PinSharing.lock:
                # only the main model fills pins, and any eviction that paused sharing has finished by now
                PinSharing.paused = False
            return
        try:
            return original_cast_to_gathered(tensors, r, non_blocking=non_blocking, stream=stream, r2=r2)
        finally:
            thread = threading.get_ident()
            pending = PinSharing.pending.get(thread)
            if pending is not None and len(tensors) > 0 and tensors[0] is pending:
                with PinSharing.lock:
                    PinSharing.pending.pop(thread, None)

    comfy.pinned_memory.get_pin = get_pin
    comfy.pinned_memory.pin_memory = pin_memory
    comfy.pinned_memory._steal_pin = steal_pin
    comfy.model_management.cast_to_gathered = cast_to_gathered


def share_pins(main_model, clones):
    """Points every weight module of the multi-GPU copies at the matching module of the main model."""
    main_modules = dict(main_model.named_modules())
    for clone in clones:
        for name, module in clone.named_modules():
            source = main_modules.get(name)
            if source is not None and source is not module and type(source) is type(module) and "weight" in module._parameters:
                module.__dict__[PIN_SOURCE] = weakref.ref(source)


def check_supported(dm, transformer_options):
    """Returns a reason the stock single-GPU path must run instead, or None. Raises for setups that cannot be split correctly."""
    if transformer_options.get("seamless_tiling"):
        return "seamless tiling"
    blocks_replace = transformer_options.get("patches_replace", {}).get("dit", {})
    if len(blocks_replace) > 0:
        return "block replace patches"
    for block in dm.blocks:
        if "forward" in block.__dict__ or "forward" in block.attn.__dict__:
            raise RuntimeError("Multi-GPU generation cannot run with nodes that replace MiniMax H3 block code (such as H3 Optimizations' memory optimization or sparse attention). Disable those, or disable multi-GPU generation.")
    return None


def run_blocks_parallel(dm, devices, models, pool, h, t_emb, mod_segments, layout, transformer_options):
    """Replacement for MiniMaxH3Model._run_blocks that runs every block on all GPUs at once."""
    reason = check_supported(dm, transformer_options)
    count = len(devices)
    if reason is not None or h.shape[0] < count * 2:
        if reason is not None:
            logging.warning(f"Swarm Multi-GPU: {reason} active, running this model call on one GPU.")
        return type(dm)._run_blocks(dm, h, t_emb, mod_segments, layout, transformer_options)
    heads = dm.blocks[0].attn.heads
    balancer = _balancers.get(dm)
    if balancer is None or balancer.count != count:
        balancer = Balancer(count)
        _balancers[dm] = balancer
    balancer.update()
    token_ranges = weighted_ranges(h.shape[0], balancer.speeds)
    head_ranges = weighted_ranges(heads, balancer.speeds)
    if head_ranges != balancer.logged_heads:
        balancer.logged_heads = head_ranges
        logging.info(f"Swarm Multi-GPU: attention heads per GPU {[b - a for a, b in head_ranges]}, tokens per GPU {[b - a for a, b in token_ranges]} (relative GPU speeds {[round(speed, 2) for speed in balancer.speeds]})")
    head_chunks = []
    for a, b in head_ranges:
        head_chunks.append([(a + x, a + y) for x, y in split_ranges(b - a, min(HEAD_CHUNKS, b - a))])
    angles = dm.rope_freqs(layout.position_ids, h.device)
    rope = h3.rope_rotation_table(angles, h.dtype)
    exchange = Exchange(devices)
    inference = torch.is_inference_mode_enabled()

    def run_rank(rank):
        device = devices[rank]
        model = models[rank]
        start, stop = token_ranges[rank]
        try:
            with torch.inference_mode() if inference else torch.no_grad():
                if rank != 0:
                    comfy.model_management.set_torch_device(device)
                # each rank pulls its own share, so every allocation happens on the thread that owns the device
                x = h[start:stop].to(device)
                local_rope = rope[:, start:stop].to(device)
                local_t_emb = t_emb.to(device)
                segments = local_segments(mod_segments, start, stop, device)
                options = dict(transformer_options)
                prefetch_queue = comfy.model_prefetch.make_prefetch_queue(list(model.blocks), device, options)
                for i, block in enumerate(model.blocks):
                    comfy.model_prefetch.prefetch_queue_pop(prefetch_queue, device, block, malloc_scope="block")
                    options["block_index"] = i
                    attention = ParallelAttention(block.attn, rank, exchange, token_ranges, head_chunks, balancer if i % TIMED_BLOCK_INTERVAL == 0 else None)
                    x = block(x, local_t_emb, segments, local_rope, transformer_options=options, attention=attention)
                comfy.model_prefetch.prefetch_queue_pop(prefetch_queue, device, None, malloc_scope="block")
                return x
        except BaseException:
            exchange.abort()
            raise

    with PinSharing.lock:
        # no pins are being freed while the main thread runs the model, so an earlier pause is over
        PinSharing.paused = False
    for rank in range(1, count):
        pool.submit(devices[rank], run_rank, rank)
    errors = []
    outputs = [None] * count
    try:
        outputs[0] = run_rank(0)
    except BaseException as e:
        errors.append(e)
    for rank in range(1, count):
        result, error = pool.get_result(devices[rank])
        if error is not None:
            errors.append(error)
        outputs[rank] = result
    if len(errors) > 0:
        # a broken barrier only means another rank failed first: report the real cause
        real = [e for e in errors if not isinstance(e, threading.BrokenBarrierError)]
        raise (real[0] if len(real) > 0 else errors[0])
    return torch.cat([out.to(h.device) for out in outputs], dim=0)


def calc_cond_batch_wrapper(executor, model, conds, x_in, timestep, model_options):
    """Runs the conds one at a time on the main GPU path (instead of ComfyUI's cond-per-GPU split) and hands the per-GPU model copies to the block runner."""
    clones = model_options.get("multigpu_clones")
    pool = model_options.get("multigpu_thread_pool")
    if not clones or pool is None:
        return executor(model, conds, x_in, timestep, model_options)
    model_options = dict(model_options)
    model_options.pop("multigpu_clones")
    main_device = model.current_patcher.load_device if getattr(model, "current_patcher", None) is not None else x_in.device
    devices = [main_device] + sorted([d for d in clones.keys() if d != main_device], key=lambda d: (d.type, d.index or 0))
    transformer_options = dict(model_options.get("transformer_options", {}))
    transformer_options[KEY] = (devices, [clones[d].model.diffusion_model for d in devices], pool)
    model_options["transformer_options"] = transformer_options
    return executor(model, conds, x_in, timestep, model_options)


def diffusion_model_wrapper(executor, x, timestep, context, transformer_options, *args, **kwargs):
    """Swaps in the multi-GPU block runner for the duration of one MiniMax H3 model call."""
    setup = transformer_options.get(KEY)
    dm = executor.class_obj
    if setup is None or "_run_blocks" in dm.__dict__:
        return executor(x, timestep, context, transformer_options, *args, **kwargs)
    devices, models, pool = setup
    models = [dm] + models[1:]
    dm._run_blocks = functools.partial(run_blocks_parallel, dm, devices, models, pool)
    try:
        return executor(x, timestep, context, transformer_options, *args, **kwargs)
    finally:
        del dm._run_blocks


def visible_gpus():
    """How many CUDA (or ROCm) GPUs this ComfyUI can see."""
    try:
        return len([device for device in comfy.model_management.get_all_torch_devices(exclude_current=False) if device.type == "cuda"])
    except Exception:
        return 0


class SwarmMiniMaxH3MultiGPU(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="SwarmMiniMaxH3MultiGPU",
            display_name="Swarm MiniMax H3 Multi-GPU",
            category="SwarmUI/video",
            description="Splits every MiniMax H3 model call across several GPUs (sequence parallelism), so one generation uses all of them at once. Output is the same as a single-GPU run.",
            inputs=[
                io.Model.Input("model"),
                # SwarmUI reads 'swarm_visible_gpus' to only offer multi-GPU generation where there is more than one GPU
                io.Int.Input("max_gpus", default=0, min=0, max=64, tooltip="How many GPUs to use, counting the model's own. 0 uses every GPU this ComfyUI can see.", extra_dict={"swarm_visible_gpus": visible_gpus()}),
            ],
            outputs=[io.Model.Output()],
        )

    @classmethod
    def execute(cls, model, max_gpus=0) -> io.NodeOutput:
        if not isinstance(model.get_model_object("diffusion_model"), h3.MiniMaxH3Model):
            raise ValueError("Swarm MiniMax H3 Multi-GPU only supports MiniMax H3 models.")
        if native_split is not None:
            return io.NodeOutput(native_split.split_model(model, max_gpus))
        devices = comfy.model_management.get_all_torch_devices(exclude_current=False)
        count = len(devices) if max_gpus <= 0 else min(max_gpus, len(devices))
        if any(device.type != "cuda" for device in devices[:count]):
            logging.warning("Swarm Multi-GPU: only CUDA (and ROCm) GPUs are supported, running on one GPU.")
            return io.NodeOutput(model)
        if count < 2:
            logging.warning(f"Swarm Multi-GPU: only {len(devices)} GPU(s) visible to this ComfyUI, running on one GPU. SwarmUI gives a single self-start backend every Nvidia GPU (not on Windows); with several backends, or on Windows, set this backend's GPU ID to a list such as '0,1,2'.")
            return io.NodeOutput(model)
        result = comfy.multigpu.create_multigpu_deepclones(model, count, reuse_loaded=True)
        install_pin_sharing()
        share_pins(result.model.diffusion_model, [clone.model.diffusion_model for clone in result.get_additional_models_with_key("multigpu")])
        result.remove_callbacks_with_key(comfy.patcher_extension.CallbacksMP.ON_UNLOAD_RAM, KEY)
        result.add_callback_with_key(comfy.patcher_extension.CallbacksMP.ON_UNLOAD_RAM, KEY, before_ram_unload)
        result.remove_wrappers_with_key(comfy.patcher_extension.WrappersMP.CALC_COND_BATCH, KEY)
        result.remove_wrappers_with_key(comfy.patcher_extension.WrappersMP.DIFFUSION_MODEL, KEY)
        result.add_wrapper_with_key(comfy.patcher_extension.WrappersMP.CALC_COND_BATCH, KEY, calc_cond_batch_wrapper)
        result.add_wrapper_with_key(comfy.patcher_extension.WrappersMP.DIFFUSION_MODEL, KEY, diffusion_model_wrapper)
        logging.info(f"Swarm Multi-GPU: MiniMax H3 generations will be split across {count} GPUs.")
        return io.NodeOutput(result)


NODE_CLASS_MAPPINGS = {
    "SwarmMiniMaxH3MultiGPU": SwarmMiniMaxH3MultiGPU,
}
