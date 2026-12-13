
let backend_types = {};

let backends_loaded = {};

let backendsRevisedCallbacks = [];

let hasLoadedBackends = false;

/**
 * ComfyUI launch options offered under a self-starting backend's 'ExtraArgs'.
 * Options sharing a 'one' key replace each other. 'value' names what an option takes, and 'needsValue' means it cannot be on without one.
 */
let comfyLaunchOptionGroups = [
    { title: 'VRAM mode', note: 'pick one', options: [
        { flag: '--gpu-only', one: 'vram', name: 'GPU only', desc: 'Keeps and runs everything, text encoders included, on the GPU. Needs a lot of VRAM.' },
        { flag: '--highvram', one: 'vram', name: 'High VRAM', desc: 'Keeps models in GPU memory after use instead of moving them out to system RAM.' },
        { flag: '--lowvram', one: 'vram', name: 'Low VRAM', desc: 'Only matters with dynamic VRAM off: the text encoders then run on the CPU.' },
        { flag: '--novram', one: 'vram', name: 'No VRAM', desc: 'The most aggressive saving, for when Low VRAM is not enough. Slow.' },
        { flag: '--cpu', one: 'vram', name: 'CPU only', desc: 'Runs everything on the processor. Very slow.' }
    ] },
    { title: 'Memory management', options: [
        { flag: '--disable-smart-memory', name: 'Disable smart memory', desc: 'Moves models out to system RAM aggressively instead of keeping them in VRAM when they could stay.' },
        { flag: '--disable-pinned-memory', name: 'Disable pinned memory', desc: 'Stops locking system RAM for faster transfers. Can help stability; model swaps may be slower.' },
        { flag: '--reserve-vram', value: 'GB', needsValue: true, name: 'Reserve VRAM', desc: 'Leaves this much VRAM free for your desktop and other programs.' },
        { flag: '--vram-headroom', value: 'GB', needsValue: true, name: 'VRAM headroom', desc: 'Extra VRAM that dynamic VRAM tries to keep completely unused.' },
        { flag: '--enable-dynamic-vram', one: 'dynamic', name: 'Enable dynamic VRAM', desc: 'Turns dynamic VRAM on for systems where it is not on by default.' },
        { flag: '--disable-dynamic-vram', one: 'dynamic', name: 'Disable dynamic VRAM', desc: 'Loads models based on size estimates instead of managing memory as it runs.' },
        { flag: '--disable-nvml-pressure', name: 'Disable NVML pressure check', desc: 'Reads memory pressure through CUDA instead of NVML.' },
        { flag: '--async-offload', one: 'offload', value: 'streams', name: 'Async offload', desc: 'Moves model weights in the background while computing. 2 streams by default; already on for NVIDIA.' },
        { flag: '--disable-async-offload', one: 'offload', name: 'Disable async offload', desc: 'Moves model weights only between computation steps.' },
        { flag: '--force-non-blocking', name: 'Force non-blocking transfers', desc: 'May speed up some non-NVIDIA systems, but can break some workflows.' }
    ] },
    { title: 'Disk and model loading', options: [
        { flag: '--fast-disk', one: 'disk', name: 'Fast disk', desc: 'Streams models from disk rather than holding them in unpinned RAM. Good with fast NVMe drives.' },
        { flag: '--disable-fast-disk', one: 'disk', name: 'Disable fast disk', desc: 'Never streams from disk, even if Fast disk is also requested.' },
        { flag: '--disable-mmap', name: 'Disable memory mapping', desc: 'Reads safetensors files fully instead of mapping them into memory.' },
        { flag: '--mmap-torch-files', name: 'Map .ckpt and .pt files', desc: 'Uses memory mapping for older checkpoint formats too.' }
    ] },
    { title: 'Result caching', note: 'pick one', options: [
        { flag: '--cache-ram', one: 'cache', value: 'GB', name: 'RAM-pressure cache', desc: 'The default. Keeps results while RAM allows; optionally set the free space to keep (active, then idle).' },
        { flag: '--cache-classic', one: 'cache', name: 'Classic cache', desc: 'The older, aggressive style of caching.' },
        { flag: '--cache-lru', one: 'cache', value: 'results', needsValue: true, name: 'Limited cache', desc: 'Keeps at most this many node results. Can use more RAM and VRAM.' },
        { flag: '--cache-none', one: 'cache', name: 'No cache', desc: 'Saves memory by running every node again on each generation.' },
        { flag: '--high-ram', one: 'cache', name: 'High RAM', desc: 'Can be a little faster on machines with plenty of RAM.' }
    ] },
    { title: 'Attention', options: [
        { flag: '--use-ck-attention', one: 'attention', name: 'Comfy Kitchen attention', desc: 'Uses the Comfy Kitchen attention kernels.' },
        { flag: '--use-pytorch-cross-attention', one: 'attention', name: 'PyTorch attention', desc: 'Uses the attention built into PyTorch.' },
        { flag: '--use-sage-attention', one: 'attention', name: 'Sage attention', desc: 'Faster attention. Needs the sageattention package installed.' },
        { flag: '--use-flash-attention', one: 'attention', name: 'FlashAttention', desc: 'Faster attention. Needs the flash-attn package installed.' },
        { flag: '--use-split-cross-attention', one: 'attention', name: 'Split attention', desc: 'Uses less VRAM at some cost in speed. Ignored when xformers is used.' },
        { flag: '--use-quad-cross-attention', one: 'attention', name: 'Sub-quadratic attention', desc: 'Another low-memory method. Ignored when xformers is used.' },
        { flag: '--disable-xformers', name: 'Disable xformers', desc: 'Never uses xformers, even if it is installed.' },
        { flag: '--force-upcast-attention', one: 'upcast', name: 'Force attention upcasting', desc: 'Can fix black images.' },
        { flag: '--dont-upcast-attention', one: 'upcast', name: 'Never upcast attention', desc: 'For debugging.' }
    ] },
    { title: 'Precision', note: 'lower uses less memory', options: [
        { flag: '--force-fp32', one: 'force', name: 'Force fp32', desc: 'Full precision everywhere.' },
        { flag: '--force-fp16', one: 'force', name: 'Force fp16', desc: 'Half precision everywhere.' },
        { flag: '--fp16-unet', one: 'unet', name: 'Model in fp16', desc: 'Runs the diffusion model in half precision.' },
        { flag: '--bf16-unet', one: 'unet', name: 'Model in bf16', desc: 'Half precision with a wider number range.' },
        { flag: '--fp32-unet', one: 'unet', name: 'Model in fp32', desc: 'Runs the diffusion model in full precision.' },
        { flag: '--fp64-unet', one: 'unet', name: 'Model in fp64', desc: 'Double precision. Very heavy.' },
        { flag: '--fp8_e4m3fn-unet', one: 'unet', name: 'Model stored in fp8 (e4m3fn)', desc: 'Stores model weights in 8 bits to save memory.' },
        { flag: '--fp8_e5m2-unet', one: 'unet', name: 'Model stored in fp8 (e5m2)', desc: 'The other 8-bit format.' },
        { flag: '--fp16-vae', one: 'vae', name: 'VAE in fp16', desc: 'Faster decoding, but might produce black images.' },
        { flag: '--bf16-vae', one: 'vae', name: 'VAE in bf16', desc: 'Half precision with a wider number range.' },
        { flag: '--fp32-vae', one: 'vae', name: 'VAE in fp32', desc: 'Full precision decoding.' },
        { flag: '--cpu-vae', name: 'VAE on the CPU', desc: 'Frees VRAM during decoding. Slow.' },
        { flag: '--fp16-text-enc', one: 'textenc', name: 'Text encoder in fp16', desc: 'Stores the text encoder in half precision.' },
        { flag: '--bf16-text-enc', one: 'textenc', name: 'Text encoder in bf16', desc: 'Half precision with a wider number range.' },
        { flag: '--fp32-text-enc', one: 'textenc', name: 'Text encoder in fp32', desc: 'Full precision.' },
        { flag: '--fp8_e4m3fn-text-enc', one: 'textenc', name: 'Text encoder in fp8 (e4m3fn)', desc: 'Stores the text encoder in 8 bits to save memory.' },
        { flag: '--fp8_e5m2-text-enc', one: 'textenc', name: 'Text encoder in fp8 (e5m2)', desc: 'The other 8-bit format.' },
        { flag: '--fp16-intermediates', name: 'fp16 between nodes', desc: 'Experimental: passes data between nodes in half precision.' }
    ] },
    { title: 'Speed and compatibility', options: [
        { flag: '--fast', value: 'all', name: 'Experimental speed-ups', desc: 'May lower quality or crash. Leave the box empty for all, or list some of: fp16_accumulation fp8_matrix_mult cublas_ops autotune. Swarm sets its own list on some NVIDIA cards.' },
        { flag: '--deterministic', name: 'Deterministic', desc: 'Uses slower, repeatable algorithms where possible. Does not guarantee identical images.' },
        { flag: '--force-channels-last', name: 'Channels-last layout', desc: 'Changes how tensors are laid out while running models.' },
        { flag: '--supports-fp8-compute', name: 'Assume fp8 compute', desc: 'Treats the GPU as able to calculate in 8 bits.' },
        { flag: '--enable-triton-backend', one: 'triton', name: 'Enable Triton backend', desc: 'Uses Triton in Comfy Kitchen. Off by default.' },
        { flag: '--disable-triton-backend', one: 'triton', name: 'Disable Triton backend', desc: 'Forces Triton off.' },
        { flag: '--disable-cuda-graphs', name: 'Disable CUDA graphs', desc: 'Turns off a speed optimization that can cause trouble.' },
        { flag: '--disable-comfy-compiler', name: 'Disable model compiler', desc: 'Turns off the Comfy model compiler, CUDA graphs included.' },
        { flag: '--cuda-malloc', one: 'malloc', name: 'CUDA async allocator', desc: 'Already on by default with current PyTorch.' },
        { flag: '--disable-cuda-malloc', one: 'malloc', name: 'Disable CUDA async allocator', desc: 'Falls back to the standard GPU memory allocator.' }
    ] },
    { title: 'Privacy, nodes and logging', options: [
        { flag: '--offline', name: 'Offline', desc: 'Blocks the ComfyUI page from reaching the internet and turns off the paid API nodes.' },
        { flag: '--disable-partner-nodes', name: 'No partner nodes', desc: 'Does not load the paid API nodes.' },
        { flag: '--disable-metadata', name: 'No metadata in files', desc: 'ComfyUI stops writing prompt details into the files it saves.' },
        { flag: '--disable-all-custom-nodes', name: 'Disable custom nodes', desc: 'Warning: Swarm relies on custom nodes, so many features stop working. Only for troubleshooting.' },
        { flag: '--enable-manager', name: 'ComfyUI Manager', desc: 'Turns on the ComfyUI-Manager feature.' },
        { flag: '--verbose', value: 'DEBUG', name: 'Verbose logging', desc: 'Prints more detail to the backend log.' },
        { flag: '--dont-print-server', name: 'Quiet server', desc: 'Does not print server output.' },
        { flag: '--debug-hang', name: 'Debug hangs', desc: 'Prints a stack trace on Ctrl-C.' }
    ] }
];

/** Splits a launch argument string into its parts, keeping quoted text together. */
function splitLaunchArgs(text) {
    return text.match(/(?:[^\s"']|"[^"]*"|'[^']*')+/g) ?? [];
}

/** Returns where the given option sits within split launch arguments, or -1. */
function findLaunchArg(args, flag) {
    return args.findIndex(arg => arg == flag || arg.startsWith(`${flag}=`));
}

/** Returns the argument string with the given option (and its value) removed. */
function removeLaunchArg(args, option) {
    for (let i = findLaunchArg(args, option.flag); i != -1; i = findLaunchArg(args, option.flag)) {
        let count = 1;
        while (option.value && !args[i].includes('=') && i + count < args.length && !args[i + count].startsWith('-')) {
            count++;
        }
        args.splice(i, count);
    }
    return args;
}

/** Builds the menu of launch option switches that edits the given 'ExtraArgs' text box. */
function buildLaunchOptionsMenu(textbox, editButton) {
    let menu = createDiv(null, 'sui-args');
    menu.innerHTML = `<button type="button" class="basic-button sui-args-open"><span class="translate">Launch options</span><span class="sui-args-count"></span></button>`
        + `<div class="sui-args-panel" style="display: none;"><div class="sui-args-top"><input type="text" class="sui-args-search" placeholder="Search options..." autocomplete="off">`
        + `<span class="sui-args-note"><span class="sui-args-locked"><span class="translate">Press Edit to change these.</span> <button type="button" class="basic-button sui-args-edit translate">Edit</button></span>`
        + `<span class="sui-args-unlocked translate">Save applies the changes and restarts the backend.</span></span></div></div>`;
    let panel = menu.querySelector('.sui-args-panel');
    let count = menu.querySelector('.sui-args-count');
    let allOptions = comfyLaunchOptionGroups.flatMap(group => group.options);
    let rows = [];
    let sync = () => {
        let args = splitLaunchArgs(textbox.value);
        let active = 0;
        for (let row of rows) {
            let index = findLaunchArg(args, row.option.flag);
            row.toggle.checked = index != -1;
            row.toggle.disabled = textbox.disabled;
            row.elem.classList.toggle('sui-args-option-on', index != -1);
            active += index != -1 ? 1 : 0;
            if (row.input) {
                row.input.disabled = textbox.disabled;
                if (index != -1 && document.activeElement != row.input) {
                    let values = [];
                    if (args[index].includes('=')) {
                        values.push(args[index].substring(args[index].indexOf('=') + 1));
                    }
                    for (let i = index + 1; i < args.length && !args[i].startsWith('-') && !args[index].includes('='); i++) {
                        values.push(args[i]);
                    }
                    row.input.value = values.join(' ');
                }
            }
        }
        count.innerText = active > 0 ? `${active} on` : '';
        menu.classList.toggle('sui-args-readonly', textbox.disabled);
    };
    let apply = (row) => {
        let option = row.option;
        let value = row.input ? row.input.value.trim() : '';
        if (row.toggle.checked && option.needsValue && !value) {
            row.input.focus();
            row.toggle.checked = false;
            return;
        }
        let args = splitLaunchArgs(textbox.value);
        removeLaunchArg(args, option);
        if (row.toggle.checked) {
            if (option.one) {
                for (let other of allOptions.filter(o => o.one == option.one)) {
                    removeLaunchArg(args, other);
                }
            }
            args.push(option.flag, ...splitLaunchArgs(value));
        }
        textbox.value = args.join(' ');
        triggerChangeFor(textbox);
        sync();
    };
    for (let group of comfyLaunchOptionGroups) {
        let section = createDiv(null, 'sui-args-group');
        section.innerHTML = `<div class="sui-args-group-title"><span>${escapeHtml(group.title)}</span>${group.note ? `<small>${escapeHtml(group.note)}</small>` : ''}</div>`;
        for (let option of group.options) {
            let elem = createDiv(null, 'sui-args-option');
            elem.innerHTML = `<span class="sui-args-text"><span class="sui-args-name">${escapeHtml(option.name)}</span> <code>${escapeHtml(option.flag)}</code><span class="sui-args-desc">${escapeHtml(option.desc)}</span></span>`
                + (option.value ? `<input type="text" class="sui-args-value" placeholder="${escapeHtmlNoBr(option.value)}" autocomplete="off">` : '')
                + `<span class="form-check form-switch"><input type="checkbox" class="form-check-input sui-args-switch" autocomplete="off"></span>`;
            let row = { option: option, elem: elem, toggle: elem.querySelector('.sui-args-switch'), input: elem.querySelector('.sui-args-value'), search: `${option.name} ${option.flag} ${option.desc}`.toLowerCase() };
            row.toggle.setAttribute('aria-label', option.name);
            row.toggle.addEventListener('change', () => apply(row));
            if (row.input) {
                row.input.addEventListener('change', () => {
                    // Typing a value turns the option on.
                    if (row.input.value.trim()) {
                        row.toggle.checked = true;
                    }
                    else if (option.needsValue) {
                        row.toggle.checked = false;
                    }
                    if (row.toggle.checked || option.needsValue) {
                        apply(row);
                    }
                });
            }
            rows.push(row);
            section.appendChild(elem);
        }
        panel.appendChild(section);
    }
    let search = menu.querySelector('.sui-args-search');
    search.addEventListener('input', () => {
        let filter = search.value.trim().toLowerCase();
        for (let row of rows) {
            row.elem.style.display = row.search.includes(filter) ? '' : 'none';
        }
        for (let section of panel.querySelectorAll('.sui-args-group')) {
            section.style.display = [...section.querySelectorAll('.sui-args-option')].some(e => e.style.display != 'none') ? '' : 'none';
        }
    });
    menu.querySelector('.sui-args-open').addEventListener('click', () => {
        panel.style.display = panel.style.display == 'none' ? '' : 'none';
        sync();
    });
    menu.querySelector('.sui-args-edit').addEventListener('click', () => editButton.click());
    editButton.addEventListener('click', () => setTimeout(sync, 0));
    textbox.addEventListener('input', sync);
    sync();
    return menu;
}

function addNewBackend(type_id) {
    if (confirm(`Are you sure you want to add a new backend of type ${backend_types[type_id].name}?`)) {
        if (backend_types[type_id].is_standard || confirm('This backend type is labeled as Advanced users only. This is likely not a backend you want to use. Are you sure you want to continue?')) {
            genericRequest('AddNewBackend', {'type_id': type_id}, data => {
                backends_loaded[data.id] = data;
                addBackendToHtml(data, false);
            });
        }
    }
}

function addBackendToHtml(backend, disable, spot = null) {
    if (spot == null) {
        spot = createDiv(`backend-wrapper-spot-${backend.id}`, 'backend-wrapper-spot');
        document.getElementById('backends_list').appendChild(spot);
    }
    spot.innerHTML = '';
    let type = backend_types[backend.type];
    let cardBase = createDiv(`backend-card-${backend.id}`, `card backend-${backend.status} backend-card`);
    let cardHeader = createDiv(null, 'card-header');
    let togglerSpan = document.createElement('span');
    togglerSpan.className = 'form-check form-switch display-inline-block';
    let toggleSwitch = document.createElement('input');
    toggleSwitch.type = 'checkbox';
    toggleSwitch.className = 'form-check-input backend-toggle-switch';
    toggleSwitch.title = 'Enable/Disable backend';
    toggleSwitch.checked = backend.enabled;
    toggleSwitch.addEventListener('change', () => {
        backend.enabled = toggleSwitch.checked;
        genericRequest('ToggleBackend', {'backend_id': backend.id, 'enabled': toggleSwitch.checked}, data => {
            loadBackendsList();
        });
    });
    togglerSpan.appendChild(toggleSwitch);
    cardHeader.appendChild(togglerSpan);
    let cardTitleSpan = document.createElement('span');
    cardTitleSpan.className = 'backend-card-title';
    let cardTitleStatus = document.createElement('span');
    cardTitleStatus.className = 'card-title-status';
    cardTitleStatus.innerText = backend.status;
    cardTitleSpan.appendChild(cardTitleStatus);
    let cardTitleCenter = document.createElement('span');
    cardTitleCenter.className = 'backend-title-filler';
    cardTitleCenter.innerText = ` backend: (`;
    cardTitleSpan.appendChild(cardTitleCenter);
    let cardTitleCenterID = document.createElement('span');
    cardTitleCenterID.className = 'backend-title-id';
    cardTitleCenterID.title = 'Backend ID';
    cardTitleCenterID.innerText = `${backend.id}`;
    cardTitleSpan.appendChild(cardTitleCenterID);
    let cardTitleCenter3 = document.createElement('span');
    cardTitleCenter3.className = 'backend-title-filler';
    cardTitleCenter3.innerText = `): `;
    cardTitleSpan.appendChild(cardTitleCenter3);
    let actualCardTitle = document.createElement('span');
    actualCardTitle.className = 'backend-title-name';
    actualCardTitle.innerText = backend.title || type.name;
    cardTitleSpan.appendChild(actualCardTitle);
    cardHeader.appendChild(cardTitleSpan);
    let deleteButton = document.createElement('button');
    deleteButton.className = 'backend-delete-button';
    deleteButton.innerText = '✕';
    deleteButton.title = 'Delete';
    let editButton = document.createElement('button');
    editButton.className = 'backend-edit-button';
    editButton.innerText = '✎';
    editButton.title = 'Edit';
    editButton.disabled = !disable;
    let saveButton = document.createElement('button');
    saveButton.className = 'backend-save-button';
    saveButton.innerText = 'Save';
    saveButton.title = 'Save changes';
    saveButton.style.display = disable ? 'none' : 'inline-block';
    cardHeader.appendChild(deleteButton);
    cardHeader.appendChild(editButton);
    cardHeader.appendChild(saveButton);
    deleteButton.addEventListener('click', () => {
        if (confirm(`Are you sure you want to delete backend ${backend.id} (${type.name})?`)) {
            genericRequest('DeleteBackend', {'backend_id': backend.id}, data => {
                cardBase.remove();
            });
        }
    });
    let cardBody = createDiv(null, 'card-body');
    let buttons = document.createElement('div');
    let isLogAvailable = serverLogs.matchIdentifier(`backend-${backend.id}`) != null;
    buttons.innerHTML = `<button class="basic-button backend-restart-button" disabled onclick="restart_backend('${backend.id}')">Restart</button> <button class="basic-button backend-log-view-button"${isLogAvailable ? '' : ' disabled'} onclick="serverLogs.showLogsForIdentifier('backend-${backend.id}')">View Logs</button> <span class="backend-last-used-time">Last used: <code>${backend.time_since_used}</code></span>`;
    cardBody.appendChild(buttons);
    for (let setting of type.settings) {
        let input = document.createElement('div');
        let pop = makeInfoPopover(`setting_${backend.id}_${setting.name}`, `<b>${escapeHtml(setting.name)}</b>`, setting.type, escapeHtml(setting.description));
        if (setting.is_secret) {
            input.innerHTML = makeSecretInput(null, `setting_${backend.id}_${setting.name}`, '', setting.name, setting.description, backend.settings[setting.name], setting.placeholder) + pop;
        }
        else if (setting.type == 'text') {
            input.innerHTML = makeTextInput(null, `setting_${backend.id}_${setting.name}`, '', setting.name, setting.description, backend.settings[setting.name], 'normal', setting.placeholder) + pop;
        }
        else if (setting.type == 'dropdown') {
            input.innerHTML = makeDropdownInput(null, `setting_${backend.id}_${setting.name}`, '', setting.name, setting.description, setting.values, backend.settings[setting.name], false, true, setting.value_names) + pop;
        }
        else if (setting.type == 'integer') {
            input.innerHTML = makeNumberInput(null, `setting_${backend.id}_${setting.name}`, '', setting.name, setting.description, backend.settings[setting.name], 0, 1000, 1) + pop;
        }
        else if (setting.type == 'decimal') {
            input.innerHTML = makeNumberInput(null, `setting_${backend.id}_${setting.name}`, '', setting.name, setting.description, backend.settings[setting.name], 0, 1000, 1) + pop;
        }
        else if (setting.type == 'boolean') {
            input.innerHTML = makeCheckboxInput(null, `setting_${backend.id}_${setting.name}`, '', setting.name, setting.description, backend.settings[setting.name]) + pop;
        }
        else {
            console.log(`Cannot create input slot of type ${setting.type}`);
        }
        cardBody.appendChild(input);
    }
    cardBase.appendChild(cardHeader);
    cardBase.appendChild(cardBody);
    spot.appendChild(cardBase);
    for (let entry of cardBody.querySelectorAll('[data-name]')) {
        entry.disabled = disable;
    }
    let extraArgsBox = backend.type == 'comfyui_selfstart' ? cardBody.querySelector('textarea[data-name="ExtraArgs"]') : null;
    if (extraArgsBox) {
        findParentOfClass(extraArgsBox, 'auto-input').after(buildLaunchOptionsMenu(extraArgsBox, editButton));
    }
    if (!disable) {
        actualCardTitle.contentEditable = true;
        actualCardTitle.classList.add('backend-title-editable');
        cardTitleCenterID.contentEditable = true;
        cardTitleCenterID.classList.add('backend-title-editable');
    }
    actualCardTitle.addEventListener('keydown', e => {
        if (e.key == 'Enter') {
            e.preventDefault();
        }
    });
    cardTitleCenterID.addEventListener('keydown', e => {
        if (e.key == 'Enter') {
            e.preventDefault();
        }
    });
    editButton.addEventListener('click', () => {
        saveButton.style.display = 'inline-block';
        editButton.disabled = true;
        actualCardTitle.contentEditable = true;
        actualCardTitle.classList.add('backend-title-editable');
        cardTitleCenterID.contentEditable = true;
        cardTitleCenterID.classList.add('backend-title-editable');
        for (let entry of cardBody.querySelectorAll('[data-name]')) {
            entry.disabled = false;
        }
    });
    saveButton.addEventListener('click', () => {
        saveButton.style.display = 'none';
        actualCardTitle.contentEditable = false;
        actualCardTitle.classList.remove('backend-title-editable');
        cardTitleCenterID.contentEditable = false;
        cardTitleCenterID.classList.remove('backend-title-editable');
        for (let entry of cardBody.querySelectorAll('[data-name]')) {
            let name = entry.dataset.name;
            let value = entry.type == 'checkbox' ? entry.checked : entry.value;
            backend.settings[name] = value;
            entry.disabled = true;
        }
        let dataIn = {
            'backend_id': backend.id,
            'title': actualCardTitle.textContent,
            'settings': backend.settings
        };
        if (cardTitleCenterID.textContent && cardTitleCenterID.textContent != backend.id) {
            dataIn['new_id'] = parseInt(cardTitleCenterID.textContent);
        }
        genericRequest('EditBackend', dataIn, data => {
            addBackendToHtml(data, true, spot);
            if (dataIn['new_id']) {
                clearBackendsList();
                loadBackendsList();
            }
        }, 0, e => {
            console.error(e);
            showError(e);
            clearBackendsList();
            loadBackendsList();
        });
    });
}

function clearBackendsList() {
    for (let oldBack of Object.values(backends_loaded)) {
        let spot = document.getElementById(`backend-wrapper-spot-${oldBack.id}`);
        spot.remove();
    }
    backends_loaded = {};
}

function loadBackendsList() {
    reviseStatusBar();
    genericRequest('ListBackends', {}, data => {
        hasLoadedBackends = true;
        for (let oldBack of Object.values(backends_loaded)) {
            let spot = document.getElementById(`backend-wrapper-spot-${oldBack.id}`);
            let newBack = data[oldBack.id];
            if (!newBack) {
                delete backends_loaded[oldBack.id];
                spot.remove();
            }
            else {
                let card = document.getElementById(`backend-card-${oldBack.id}`);
                if (oldBack.status != newBack.status) {
                    card.classList.remove(`backend-${oldBack.status}`);
                    card.classList.add(`backend-${newBack.status}`);
                    card.querySelector('.card-title-status').innerText = newBack.status;
                }
                card.querySelector('.backend-restart-button').disabled = newBack.status != 'errored' && newBack.status != 'running';
                card.querySelector('.backend-log-view-button').disabled = serverLogs.matchIdentifier(`backend-${newBack.id}`) == null;
                card.querySelector('.backend-last-used-time').innerHTML = `Last used: <code>${newBack.time_since_used}</code>`;
                if (newBack.modcount > oldBack.modcount) {
                    addBackendToHtml(newBack, true, spot);
                }
            }
        }
        for (let newBack of Object.values(data)) {
            let oldBack = backends_loaded[newBack.id];
            if (!oldBack) {
                addBackendToHtml(newBack, true);
            }
        }
        backends_loaded = data;
        hideUnsupportableParams();
        for (let callback of backendsRevisedCallbacks) {
            callback();
        }
        reviseStatusBar();
    });
}

function countBackendsByStatus(status) {
    return Object.values(backends_loaded).filter(x => x.enabled && x.status == status).length;
}

function toggleShowAdvancedBackends() {
    let showAdvanced = document.getElementById('backends_show_advanced').checked;
    for (let button of document.querySelectorAll('#backend_add_buttons button')) {
        if (button.dataset.isStandard == 'false') {
            button.style.display = showAdvanced ? 'inline-block' : 'none';
        }
    }
}

function loadBackendTypesMenu() {
    let addButtonsSection = document.getElementById('backend_add_buttons');
    genericRequest('ListBackendTypes', {}, data => {
        backend_types = {};
        addButtonsSection.innerHTML = '';
        for (let type of data.list) {
            backend_types[type.id] = type;
            let button = document.createElement('button');
            button.dataset.isStandard = type.is_standard;
            button.title = type.description;
            button.innerText = type.name;
            if (!type.is_standard) {
                button.style.display = 'none';
            }
            let id = type.id;
            button.addEventListener('click', () => { addNewBackend(id); });
            addButtonsSection.appendChild(button);
        }
        loadBackendsList();
    });
}

let backendsListView = document.getElementById('backends_list');
let backendsCheckRateCounter = 0;

function isVisible(element) {
    // DOM Element visibility isn't supported in all browsers
    // https://caniuse.com/mdn-api_element_checkvisibility
    if (typeof element.checkVisibility != "undefined") {
        return element.checkVisibility();
    } else {
        return !(element.offsetParent === null);
    }
}

function backendLoopUpdate() {
    if (isVisible(backendsListView)) {
        serverLogs.onTabButtonClick();
        if (backendsCheckRateCounter++ % 3 == 0) {
            loadBackendsList();
        }
    }
    else {
        backendsCheckRateCounter = 0;
    }
}

function restart_backend(id) {
    if (confirm(`Are you sure you want to restart backend ${id}?`)) {
        genericRequest('RestartBackends', {backend: `${id}`}, data => {
            loadBackendsList();
        });
    }
}

function restart_all_backends() {
    if (confirm('Are you sure you want to restart all backends?')) {
        genericRequest('RestartBackends', {}, data => {
            loadBackendsList();
        });
    }
}
