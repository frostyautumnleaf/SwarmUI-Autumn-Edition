
/** The bottom bar's Prompts tab: named positive and negative prompt pairs, saved on the user's account. */
class SavedPromptHelpers {

    constructor() {
        this.dragType = 'text/x-swarm-saved-prompt';
        this.editingName = null;
        this.nameElem = getRequiredElementById('save_prompt_name');
        this.positiveElem = getRequiredElementById('save_prompt_positive');
        this.negativeElem = getRequiredElementById('save_prompt_negative');
        this.errorElem = getRequiredElementById('save_prompt_modal_error');
        this.browser = new GenPageBrowserClass('saved_prompt_list', this.listFoldersAndFiles.bind(this), 'savedprompts', 'Cards', this.describe.bind(this), (file) => this.use(file.data),
            `<button type="button" class="basic-button translate" onclick="savedPrompts.openEditor()">Save Current Prompt</button> <span class="translate">Drag a card onto the prompt box to use it.</span>`);
        this.browser.showDisplayFormat = false;
        // The Generate tab's layout switches these tabs itself, so there is no Bootstrap 'shown' event to wait for.
        getRequiredElementById('promptstabheader').addEventListener('click', () => {
            if (!this.browser.everLoaded) {
                this.browser.navigate('');
            }
        });
        this.addDropTarget(getRequiredElementById('alt_prompt_region'));
    }

    /** Lets a saved prompt card be dropped onto the given area to fill the prompt boxes. */
    addDropTarget(region) {
        let isSavedPrompt = (e) => e.dataTransfer.types.includes(this.dragType);
        let clear = () => region.classList.remove('sui-prompt-drop');
        region.addEventListener('dragover', (e) => {
            if (isSavedPrompt(e)) {
                e.preventDefault();
                region.classList.add('sui-prompt-drop');
            }
        });
        region.addEventListener('dragleave', (e) => {
            if (!region.contains(e.relatedTarget)) {
                clear();
            }
        });
        // Capture phase, so the image-prompt drop handlers never see a saved prompt.
        region.addEventListener('drop', (e) => {
            if (!isSavedPrompt(e)) {
                return;
            }
            e.preventDefault();
            e.stopPropagation();
            clear();
            this.use(JSON.parse(e.dataTransfer.getData(this.dragType)));
        }, true);
        document.addEventListener('dragend', clear);
    }

    /** Lists the saved prompts under a folder path, for the browser. */
    listFoldersAndFiles(path, isRefresh, callback, depth) {
        genericRequest('ListSavedPrompts', {}, data => {
            let prefix = path == '' ? '' : (path.endsWith('/') ? path : `${path}/`);
            let folders = [];
            let files = [];
            for (let prompt of data.prompts.sort((a, b) => a.name.localeCompare(b.name))) {
                if (!prompt.name.startsWith(prefix)) {
                    continue;
                }
                let parts = prompt.name.substring(prefix.length).split('/');
                for (let i = 1; i < parts.length && i <= depth; i++) {
                    let folder = parts.slice(0, i).join('/');
                    if (!folders.includes(folder)) {
                        folders.push(folder);
                    }
                }
                if (parts.length <= depth) {
                    files.push({ name: prompt.name, data: prompt });
                }
            }
            callback(folders, files);
        });
    }

    /** Builds the browser card for one saved prompt. */
    describe(file) {
        let prompt = file.data;
        let name = prompt.name.substring(prompt.name.lastIndexOf('/') + 1);
        return {
            name,
            description: escapeHtml(`${prompt.positive}\n${prompt.negative}`),
            card: { title: name, path: prompt.name, facts: [['Prompt', escapeHtml(prompt.positive)], ['Negative', escapeHtml(prompt.negative)]] },
            buttons: [
                { label: 'Use', onclick: () => this.use(prompt) },
                { label: 'Edit', onclick: () => this.openEditor(prompt) },
                { label: 'Delete', onclick: () => this.remove(prompt) }
            ],
            image: '',
            className: 'sui-prompt-card',
            searchable: `${prompt.name}\n${prompt.positive}\n${prompt.negative}`,
            dragData: { type: this.dragType, value: JSON.stringify(prompt) }
        };
    }

    /** Fills both prompt boxes from a saved prompt. */
    use(prompt) {
        for (let [id, value] of [['alt_prompt_textbox', prompt.positive], ['alt_negativeprompt_textbox', prompt.negative]]) {
            let box = getRequiredElementById(id);
            box.value = value;
            triggerChangeFor(box);
        }
    }

    /** Opens the save dialog, either for an existing saved prompt or for what is in the prompt boxes now. */
    openEditor(prompt = null) {
        let folder = this.browser.folder.replace(/\/+$/, '');
        this.editingName = prompt ? prompt.name : null;
        this.nameElem.value = prompt ? prompt.name : (folder ? `${folder}/` : '');
        this.positiveElem.value = prompt ? prompt.positive : getRequiredElementById('alt_prompt_textbox').value;
        this.negativeElem.value = prompt ? prompt.negative : getRequiredElementById('alt_negativeprompt_textbox').value;
        this.errorElem.innerText = '';
        $('#save_prompt_modal').modal('show');
    }

    /** Saves what is in the save dialog. */
    save() {
        let name = this.nameElem.value.trim();
        let positive = this.positiveElem.value;
        let negative = this.negativeElem.value;
        if (!name || name.endsWith('/')) {
            this.errorElem.innerText = 'Give the prompt a name.';
            return;
        }
        if (!positive.trim() && !negative.trim()) {
            this.errorElem.innerText = 'There is no prompt text to save.';
            return;
        }
        let data = { name, positive, negative };
        if (this.editingName) {
            data.editing = this.editingName;
        }
        genericRequest('SavePrompt', data, result => {
            if (result.prompt_fail) {
                this.errorElem.innerText = result.prompt_fail;
                return;
            }
            $('#save_prompt_modal').modal('hide');
            this.browser.lightRefresh();
        });
    }

    /** Deletes a saved prompt, after confirming. */
    remove(prompt) {
        if (!confirm(`Delete the saved prompt "${prompt.name}"?`)) {
            return;
        }
        genericRequest('DeleteSavedPrompt', { name: prompt.name }, () => this.browser.lightRefresh());
    }
}

let savedPrompts = new SavedPromptHelpers();
