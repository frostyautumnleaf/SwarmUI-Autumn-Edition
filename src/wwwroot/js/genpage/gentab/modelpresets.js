/** Ready-made resolutions and sampling settings for some model types, keyed by compat class. */
const modelPresets = {
    // MiniMax H3 is trained at about 1 megapixel, sized as ComfyUI does it: 768 on the short side, at most 1344x768 pixels.
    // Sampling follows ComfyUI's H3 template, which has no CFG (the same as CFG 1), and its guide on step counts.
    'minimax-h3': {
        resolutions: {
            'Trained size': [[1344, 768, '16:9'], [768, 1344, '9:16'], [1152, 768, '3:2'], [768, 1152, '2:3'], [1024, 768, '4:3'], [768, 1024, '3:4'], [768, 768, '1:1'], [1536, 672, '21:9']],
            'Draft (faster)': [[864, 480, '16:9'], [480, 864, '9:16']],
            'Above trained size': [[1600, 896, '16:9'], [896, 1600, '9:16'], [1920, 1088, '16:9'], [1088, 1920, '9:16']]
        },
        sampling: {
            'Full model': [
                { name: 'Standard (20 steps)', steps: 20, cfg: 1, sampler: 'res_multistep', scheduler: 'simple' },
                { name: 'Quick (12 steps)', steps: 12, cfg: 1, sampler: 'res_multistep', scheduler: 'simple' },
                { name: 'High detail (40 steps)', steps: 40, cfg: 1, sampler: 'res_multistep', scheduler: 'simple' }
            ],
            'Turbo LoRA (add the LoRA yourself)': [
                { name: '8-step Turbo LoRA', steps: 8, cfg: 1, sampler: 'res_multistep', scheduler: 'simple' },
                { name: '4-step Turbo LoRA', steps: 4, cfg: 1, sampler: 'res_multistep', scheduler: 'simple' }
            ],
            'FastH3 distilled model': [
                { name: 'FastH3 8-step V2', steps: 8, cfg: 1, sampler: 'res_multistep', scheduler: 'simple', shift: 10 },
                { name: 'FastH3 OmniRef 8-step', steps: 8, cfg: 1, sampler: 'euler', scheduler: 'simple', shift: 12 }
            ]
        }
    },
    // Anima's model card: 512x512 to 1536x1536 pixels, 30-50 steps at CFG 4-5, and CFG 1 with 8-12 steps for Anima Turbo.
    'anima': {
        resolutions: {
            'Standard (about 1 MP)': [[1024, 1024, '1:1'], [896, 1152, '7:9'], [1152, 896, '9:7'], [832, 1216, '2:3'], [1216, 832, '3:2'], [768, 1344, '9:16'], [1344, 768, '16:9'], [640, 1536, '9:21'], [1536, 640, '21:9']],
            'Large (up to 1536x1536 pixels)': [[1536, 1536, '1:1'], [1344, 1728, '7:9'], [1728, 1344, '9:7'], [1216, 1856, '2:3'], [1856, 1216, '3:2'], [1152, 2048, '9:16'], [2048, 1152, '16:9']]
        },
        sampling: {
            'Base and Aesthetic': [
                { name: 'Standard (ER SDE, 30 steps)', steps: 30, cfg: 4.5, sampler: 'er_sde', scheduler: 'simple' },
                { name: 'High detail (ER SDE, 50 steps)', steps: 50, cfg: 4.5, sampler: 'er_sde', scheduler: 'simple' },
                { name: 'Euler Ancestral', steps: 30, cfg: 5, sampler: 'euler_ancestral', scheduler: 'simple' },
                { name: 'DPM++ 2M SDE', steps: 30, cfg: 4.5, sampler: 'dpmpp_2m_sde_gpu', scheduler: 'simple' }
            ],
            'Turbo': [
                { name: 'Turbo, fast (8 steps)', steps: 8, cfg: 1, sampler: 'euler', scheduler: 'simple' },
                { name: 'Turbo (10 steps)', steps: 10, cfg: 1, sampler: 'euler', scheduler: 'simple' },
                { name: 'Turbo, more detail (12 steps)', steps: 12, cfg: 1, sampler: 'euler', scheduler: 'simple' }
            ]
        }
    }
};

/** Returns a model type's sampling presets as one list, in the order the dropdown shows them. */
function getSamplingPresets(presets) {
    return Object.values(presets.sampling).flat();
}

/** Sets a main generation parameter, ticking its box if it has one. */
function setModelPresetParam(id, value) {
    let param = gen_param_types.find(p => p.id == id);
    let input = document.getElementById(`input_${id}`);
    if (!param || !input) {
        return;
    }
    setDirectParamValue(param, value, input);
    let toggle = document.getElementById(`input_${id}_toggle`);
    if (toggle) {
        toggle.checked = true;
        doToggleEnable(input.id);
    }
}

/** Sets the resolution from a preset value such as '1344x768'. */
function applyResolutionPreset(value) {
    let [width, height] = value.split('x');
    // The aspect ratio goes first, as anything but 'Custom' recalculates the width and height.
    setModelPresetParam('aspectratio', 'Custom');
    setModelPresetParam('width', width);
    setModelPresetParam('height', height);
}

/** Sets steps, CFG scale, sampler, scheduler and sigma shift from a preset. A preset without a sigma shift leaves the model's own default. */
function applySamplingPreset(preset) {
    setModelPresetParam('steps', preset.steps);
    setModelPresetParam('cfgscale', preset.cfg);
    setModelPresetParam('sampler', preset.sampler);
    setModelPresetParam('scheduler', preset.scheduler);
    let shiftToggle = document.getElementById('input_sigmashift_toggle');
    if (preset.shift) {
        setModelPresetParam('sigmashift', preset.shift);
    }
    else if (shiftToggle && shiftToggle.checked) {
        shiftToggle.checked = false;
        doToggleEnable('input_sigmashift');
    }
}

/** Returns true if a main generation parameter is in use and has this value. */
function modelPresetParamIs(id, value) {
    let input = document.getElementById(`input_${id}`);
    let toggle = document.getElementById(`input_${id}_toggle`);
    return !!input && (!toggle || toggle.checked) && input.value == `${value}`;
}

/** Makes each preset dropdown show the preset that matches the current settings, or none. */
function syncModelPresets() {
    let presets = modelPresets[currentModelHelper.curCompatClass];
    if (!presets) {
        return;
    }
    let resolution = document.querySelector('.model-preset-resolution select');
    if (resolution) {
        let current = `${document.getElementById('input_width')?.value}x${document.getElementById('input_height')?.value}`;
        let listed = modelPresetParamIs('aspectratio', 'Custom') && [...resolution.options].some(o => o.value == current);
        resolution.value = listed ? current : '';
    }
    let sampling = document.querySelector('.model-preset-sampling select');
    if (sampling) {
        let shiftToggle = document.getElementById('input_sigmashift_toggle');
        let index = getSamplingPresets(presets).findIndex(p => modelPresetParamIs('steps', p.steps) && modelPresetParamIs('cfgscale', p.cfg)
            && modelPresetParamIs('sampler', p.sampler) && modelPresetParamIs('scheduler', p.scheduler)
            && (p.shift ? modelPresetParamIs('sigmashift', p.shift) : !shiftToggle?.checked));
        sampling.value = index == -1 ? '' : `${index}`;
    }
}

/** Adds an empty preset dropdown before the given parameter. */
function addModelPresetBox(beforeInputId, kind, name, onPick) {
    let before = document.getElementById(beforeInputId)?.closest('.auto-input');
    if (!before) {
        return;
    }
    let box = document.createElement('div');
    box.className = `auto-input auto-dropdown-box auto-input-flex model-preset-${kind}`;
    box.innerHTML = `<label><span class="auto-input-name">${translateableHtml(name)}</span></label><select class="auto-dropdown" autocomplete="off"></select>`;
    before.parentElement.insertBefore(box, before);
    box.querySelector('select').addEventListener('change', event => {
        if (event.target.value) {
            onPick(event.target.value);
            syncModelPresets();
        }
    });
}

/** Shows the preset dropdowns that fit the current model, and hides them for models without presets. */
function updateModelPresets() {
    let presets = modelPresets[currentModelHelper.curCompatClass];
    for (let box of document.querySelectorAll('.model-preset-resolution, .model-preset-sampling')) {
        box.style.display = presets ? '' : 'none';
        let select = box.querySelector('select');
        if (!presets || select.dataset.compat == currentModelHelper.curCompatClass) {
            continue;
        }
        select.dataset.compat = currentModelHelper.curCompatClass;
        select.innerHTML = '';
        select.add(new Option('Choose a preset...', ''));
        if (box.classList.contains('model-preset-resolution')) {
            for (let [label, sizes] of Object.entries(presets.resolutions)) {
                let group = document.createElement('optgroup');
                group.label = label;
                for (let [width, height, aspect] of sizes) {
                    group.appendChild(new Option(`${width}x${height} (${aspect})`, `${width}x${height}`));
                }
                select.appendChild(group);
            }
        }
        else {
            let index = 0;
            for (let [label, list] of Object.entries(presets.sampling)) {
                let group = document.createElement('optgroup');
                group.label = label;
                for (let preset of list) {
                    group.appendChild(new Option(preset.name, `${index++}`));
                }
                select.appendChild(group);
            }
        }
    }
    syncModelPresets();
}

/** Builds the preset dropdowns once the parameter inputs exist. */
function setupModelPresets() {
    addModelPresetBox('input_aspectratio', 'resolution', 'Resolution Preset', applyResolutionPreset);
    addModelPresetBox('input_steps', 'sampling', 'Sampling Preset', index => {
        applySamplingPreset(getSamplingPresets(modelPresets[currentModelHelper.curCompatClass])[parseInt(index)]);
    });
    for (let id of ['aspectratio', 'width', 'height', 'width_rangeslider', 'height_rangeslider', 'steps', 'steps_rangeslider', 'cfgscale', 'cfgscale_rangeslider',
            'sampler', 'sampler_toggle', 'scheduler', 'scheduler_toggle', 'sigmashift', 'sigmashift_rangeslider', 'sigmashift_toggle']) {
        let input = document.getElementById(`input_${id}`);
        input?.addEventListener('input', syncModelPresets);
        input?.addEventListener('change', syncModelPresets);
    }
    updateModelPresets();
}
