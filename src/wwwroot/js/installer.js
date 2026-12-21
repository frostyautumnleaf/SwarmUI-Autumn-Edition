
class InstallerClass {
    parts = ['license', 'skip', 'themes', 'installed_for', 'backends', 'models', 'end'];
    backButton = getRequiredElementById('installer_button_back');
    nextButton = getRequiredElementById('installer_button_next');
    bottomInfo = getRequiredElementById('bottom_info');

    constructor() {
        let amdPart = document.getElementById('installer_section_amd');
        if (amdPart) {
            this.parts.splice(1, 0, 'amd');
        }
        let shortcutPart = document.getElementById('installer_section_shortcut');
        if (shortcutPart) {
            this.parts.splice(this.parts.indexOf('skip') + 1, 0, 'shortcut');
        }
        this.cur_part = 0;
        this.backButton.addEventListener('click', this.back.bind(this));
        this.nextButton.addEventListener('click', this.next.bind(this));
        this.moveToPage(0);
        for (let elem of getRequiredElementById('theme_selection_field').getElementsByClassName('form-check')) {
            let radio = elem.getElementsByTagName('input')[0];
            elem.addEventListener('click', () => {
                if (!radio.checked) {
                    radio.click();
                }
            });
            radio.addEventListener('change', this.themeChanged.bind(this));
        }
        for (let elem of document.getElementsByTagName('fieldset')) {
            elem.addEventListener('change', this.check.bind(this));
        }
        for (let id of ['installer_lan_password', 'installer_lan_password_confirm']) {
            getRequiredElementById(id).addEventListener('input', this.check.bind(this));
        }
        for (let elem of getRequiredElementById('install_path_selection_field').getElementsByClassName('installer-click-radio')) {
            let radio = elem.getElementsByTagName('input')[0];
            elem.addEventListener('click', () => {
                radio.click();
                if (radio.value == 'just_install') {
                    this.moveToPage(this.parts.length - 1);
                    return;
                }
                this.moveToPage(this.parts.findIndex(x => x == 'skip') + 1);
            });
        }
        getRequiredElementById('installer_button_confirm').addEventListener('click', this.submit.bind(this));
        getSession(() => {
            language = language || 'en';
            loadAndApplyTranslations();
        });
    }

    themeChanged() {
        let theme = getRadioSelectionInFieldset('theme_selection_field');
        applyThemeBodyClass(theme);
        // Every installable theme currently shares the Modern Dark stylesheets, variants differ by body class.
        let css_paths = ['/css/themes/modern.css', '/css/themes/modern_dark.css'];
        let isDark = true;
        let themeCss = document.head.querySelectorAll('.theme_sheet_header');
        let oldPaths = Array.from(themeCss).map(x => x.href.split('?')[0]);
        if (css_paths.every(x => oldPaths.some(o => o.endsWith(x)))) {
            return;
        }
        let siteHeader = getRequiredElementById('sitecssheader');
        getRequiredElementById('bs_theme_header').href = isDark ? '/css/bootstrap.min.css' : '/css/bootstrap_light.min.css';
        themeCss.forEach(x => x.remove());
        let newTheme = css_paths.map(path => `<link class="theme_sheet_header" rel="stylesheet" href="${path}?${siteHeader.href.split('?')[1]}" />`).join('\n');
        document.head.insertAdjacentHTML('beforeend', newTheme);
    }

    modelsToDownload() {
        let models = [];
        for (let elem of getRequiredElementById('models_fieldset').getElementsByTagName('input')) {
            if (elem.checked && elem.id.startsWith('downloadmodel_')) {
                models.push(elem.id.substring('downloadmodel_'.length));
            }
        }
        return models;
    }

    getPageElem() {
        return getRequiredElementById(`installer_section_${this.parts[this.cur_part]}`);
    }

    next() {
        this.moveToPage(this.cur_part + 1);
    }

    back() {
        if (this.cur_part == this.parts.length - 1 && getRadioSelectionInFieldset('install_path_selection_field') == 'just_install') {
            this.moveToPage(this.parts.findIndex(x => x == 'skip'));
        }
        this.moveToPage(this.cur_part - 1);
    }

    /** Returns true if the 'just yourself, with LAN access' option is selected and the password switch under it is on. */
    isLanPasswordRequested() {
        return getRadioSelectionInFieldset('installed_for_selection_field') == 'just_self_lan' && getRequiredElementById('installer_lan_password_enable').checked;
    }

    /** Returns a message describing what is wrong with the entered LAN password, or an empty string if it is acceptable. */
    getLanPasswordProblem() {
        let password = getRequiredElementById('installer_lan_password').value;
        let confirm = getRequiredElementById('installer_lan_password_confirm').value;
        if (password.length < 8) {
            return 'The password must be at least 8 characters long.';
        }
        if (password.length > 200) {
            return 'The password must be at most 200 characters long.';
        }
        if (password != confirm) {
            return 'The two passwords do not match.';
        }
        return '';
    }

    /** Shows or hides the password options to match the current choices, and reports any problem with the entered password. */
    updateLanPasswordUi() {
        let isLan = getRadioSelectionInFieldset('installed_for_selection_field') == 'just_self_lan';
        let wanted = this.isLanPasswordRequested();
        getRequiredElementById('installer_lan_password_block').style.display = isLan ? 'block' : 'none';
        getRequiredElementById('installer_lan_password_fields').style.display = wanted ? 'block' : 'none';
        getRequiredElementById('installer_lan_password_warn').style.display = isLan && !wanted ? 'block' : 'none';
        let anyTyped = getRequiredElementById('installer_lan_password').value.length > 0 || getRequiredElementById('installer_lan_password_confirm').value.length > 0;
        getRequiredElementById('installer_lan_password_status').innerText = wanted && anyTyped ? this.getLanPasswordProblem() : '';
    }

    /** After a successful install, signs in as the new administrator (when a password was set) so the user is not asked to type it again, then opens the main page. */
    finishInstall(loginName, prehashedPassword) {
        let openMain = () => {
            window.location.href = 'Text2Image';
        };
        if (!prehashedPassword) {
            openMain();
            return;
        }
        // If this fails for any reason, the main page just sends the user to the login page.
        sendJsonToServer('API/Login', { username: loginName, password: prehashedPassword }, openMain, openMain);
    }

    isPageComplete() {
        switch (this.parts[this.cur_part]) {
            case 'license':
                return true;
            case 'amd':
                return getRadioSelectionInFieldset('amd_selection_field') != null;
            case 'shortcut':
                return getRadioSelectionInFieldset('shortcut_selection_field') != null;
            case 'skip':
                return false;
            case 'themes':
                return getRadioSelectionInFieldset('theme_selection_field') != null;
            case 'installed_for':
                if (getRadioSelectionInFieldset('installed_for_selection_field') == null) {
                    return false;
                }
                return !this.isLanPasswordRequested() || this.getLanPasswordProblem() == '';
            case 'backends':
                let backend = getRadioSelectionInFieldset('backend_selection_field');
                if (backend == null) {
                    return false;
                }
                return true;
            case 'models':
                return true;
            case 'end':
                return true;
        }
    }

    moveToPage(page) {
        this.getPageElem().style.display = 'none';
        this.cur_part = Math.min(this.parts.length - 1, Math.max(0, page));
        this.getPageElem().style.display = 'block';
        this.check();
    }

    check() {
        this.updateLanPasswordUi();
        let isComplete = this.isPageComplete();
        this.backButton.disabled = this.cur_part == 0;
        this.nextButton.innerText = this.cur_part == 0 ? "Agree" : "Next";
        this.nextButton.disabled = this.cur_part == this.parts.length - 1 || !isComplete;
        this.bottomInfo.innerText = `Step ${this.cur_part + 1} of ${this.parts.length}`;
        getRequiredElementById('installer_steps_fill').style.width = `${(this.cur_part + 1) / this.parts.length * 100}%`;
        if (!isComplete) {
            if (this.parts[this.cur_part] == 'installed_for' && getRadioSelectionInFieldset('installed_for_selection_field') != null) {
                this.bottomInfo.innerText += ' (Must set a valid password, or turn the password option off)';
            }
            else {
                this.bottomInfo.innerText += ' (Must choose an option)';
            }
        }
        let data = this.getSubmittable();
        getRequiredElementById('theme_val_info').innerText = data.theme;
        getRequiredElementById('installed_for_val_info').innerText = data.installed_for;
        getRequiredElementById('login_val_row').style.display = this.isLanPasswordRequested() ? 'inline' : 'none';
        getRequiredElementById('login_val_info').innerText = `user '${getRequiredElementById('installer_local_user').value}' with the password you set`;
        getRequiredElementById('backend_val_info').innerText = data.backend;
        getRequiredElementById('model_val_info').innerText = data.models;
    }

    getSubmittable() {
        let amd_section = document.getElementById('amd_selection_field');
        let install_amd = false;
        if (amd_section) {
            install_amd = getRadioSelectionInFieldset('amd_selection_field') == 'yes';
        }
        let shortcut_section = document.getElementById('shortcut_selection_field');
        let make_shortcut = false;
        if (shortcut_section) {
            make_shortcut = getRadioSelectionInFieldset('shortcut_selection_field') == 'yes';
        }
        let models = this.modelsToDownload();
        return {
            theme: getRadioSelectionInFieldset('theme_selection_field'),
            installed_for: getRadioSelectionInFieldset('installed_for_selection_field'),
            backend: getRadioSelectionInFieldset('backend_selection_field'),
            models: models.length == 0 ? 'none' : this.modelsToDownload().join(', '),
            language: document.getElementById('installer_language').value,
            install_amd: install_amd,
            make_shortcut: make_shortcut
        };
    }

    /** Sends the install request to the server, including the chosen password (prehashed) if one was set. */
    async submit() {
        let output = getRequiredElementById('install_output');
        let progress = getRequiredElementById('install_progress_spot');
        let bar = getRequiredElementById('install_progress_bar');
        let stepBar = getRequiredElementById('install_progress_step_bar');
        output.innerText = 'Sending...\n';
        let data = this.getSubmittable();
        let loginName = getRequiredElementById('installer_local_user').value;
        // Same client-side prehash the login page uses, so the server normally never receives the typed password itself.
        data.password = '';
        if (this.isLanPasswordRequested()) {
            data.password = await doPasswordClientPrehash(loginName, getRequiredElementById('installer_lan_password').value);
        }
        getRequiredElementById('installer_button_confirm').disabled = true;
        document.body.dataset.t2iState = 'generating';
        let timeLastRestart = 0;
        makeWSRequest('InstallConfirmWS', data, (response) => {
            if (response.info) {
                output.innerText += response.info + "\n";
            }
            else if ('progress' in response) {
                progress.style.display = 'block';
                if (response.progress == 0) {
                    progress.innerText = `Step ${response.steps} / ${response.total_steps}`;
                    bar.style.width = '0%';
                    timeLastRestart = Date.now();
                }
                else {
                    if (timeLastRestart == 0) {
                        timeLastRestart = Date.now();
                    }
                    let perSecond = response.progress / (Date.now() - timeLastRestart) * 1000;
                    let percent = response.total == 0 ? 0 : (Math.round(response.progress / response.total * 10000) / 100);
                    progress.innerText = `Progress: ${fileSizeStringify(response.progress)} / ${fileSizeStringify(response.total)} (${percent}%) (Step ${response.steps} / ${response.total_steps}) ... ${fileSizeStringify(perSecond)}/s`;
                    bar.style.width = `${percent}%`;
                }
                let stepPercent = Math.round(response.steps / response.total_steps * 10000) / 100;
                stepBar.style.width = `${stepPercent}%`;
            }
            else if (response.success) {
                document.body.dataset.t2iState = 'success';
                this.finishInstall(loginName, data.password);
            }
        }, 0, (e) => {
            getRequiredElementById('installer_button_confirm').disabled = false;
            document.body.dataset.t2iState = 'error';
            showError(e);
        });
    }
}

let installer = new InstallerClass();
