namespace SwarmUI.Core;

/// <summary>Handler for registries of installable features.</summary>
public static class InstallableFeatures
{
    /// <summary>Represents a comfy based feature you can install.</summary>
    /// <param name="DisplayName">Human-readable display name for this feature.</param>
    /// <param name="ID">Internal registration identifier. Keep it short, simple, lowercase, no spaces.</param>
    /// <param name="Author">Name of the author of the relevant comfy nodes.</param>
    /// <param name="HtmlButtonElem">Optional HTML ID for a button element that handles this installer normally.</param>
    public record class ComfyInstallableFeature(string DisplayName, string ID, string URL, string Author, string Notice = null, bool SkipPipCache = false, bool AutoInstall = false);

    /// <summary>Mapping of all known installable comfy based features.</summary>
    public static Dictionary<string, ComfyInstallableFeature> ComfyFeatures = [];

    /// <summary>Register a new installable comfy based features.</summary>
    public static void RegisterInstallableFeature(ComfyInstallableFeature feature)
    {
        if (string.IsNullOrWhiteSpace(feature.Notice))
        {
            feature = feature with { Notice = $"This will install {feature.URL} which is a third-party extension maintained by community developer '{feature.Author}'.\nWe cannot make any guarantees about it.\nDo you wish to install?" };
        }
        ComfyFeatures[feature.ID] = feature;
    }

    static InstallableFeatures()
    {
        RegisterInstallableFeature(new("IP Adapter", "ipadapter", "https://github.com/cubiq/ComfyUI_IPAdapter_plus", "cubiq"));
        RegisterInstallableFeature(new("ControlNet Preprocessors", "controlnet_preprocessors", "https://github.com/Fannovel16/comfyui_controlnet_aux", "Fannovel16"));
        RegisterInstallableFeature(new("Frame Interpolation Utilities", "frame_interpolation", "https://github.com/Fannovel16/ComfyUI-Frame-Interpolation", "Fannovel16"));
        RegisterInstallableFeature(new("GIMM Video Frame Interpolator", "gimm_vfi", "https://github.com/kijai/ComfyUI-GIMM-VFI", "kijai"));
        RegisterInstallableFeature(new("TensorRT", "comfyui_tensorrt", "https://github.com/comfyanonymous/ComfyUI_TensorRT", "comfyanonymous + NVIDIA", "This will install TensorRT support developed by Comfy and NVIDIA.\nDo you wish to install?", true));
        RegisterInstallableFeature(new("Segment Anything 2", "sam2", "https://github.com/kijai/ComfyUI-segment-anything-2", "kijai"));
        RegisterInstallableFeature(new("Bits-n-Bytes NF4", "bnb_nf4", "https://github.com/silveroxides/ComfyUI_bnb_nf4_fp4_Loaders", "silveroxides", "This will install BnB NF4 support developed by silveroxides, comfyanonymous, and lllyasviel (AGPL License).\nDo you wish to install?"));
        RegisterInstallableFeature(new("GGUF", "gguf", "https://github.com/city96/ComfyUI-GGUF", "city96", "This will install GGUF support developed by city96.\nDo you wish to install?"));
        RegisterInstallableFeature(new("ExtraModels", "extramodels", "https://github.com/city96/ComfyUI_ExtraModels", "city96", "This will install ExtraModels support developed by city96.\nDo you wish to install?"));
        RegisterInstallableFeature(new("Nunchaku", "nunchaku", "https://github.com/mit-han-lab/ComfyUI-nunchaku", "mit-han-lab"));
        RegisterInstallableFeature(new("OpenH3-IR", "openh3ir", "https://github.com/ruashots/ComfyUI-OpenH3-IR", "ruashots", "This will install OpenH3-IR (a prompt compiler for MiniMax H3), a third-party extension by community developer 'ruashots', pinned to a reviewed version.\nIt downloads code from GitHub and Python packages from PyPI once, and ComfyUI will be restarted.\nAfter that, SwarmUI only lets it talk to a language model on this machine.\nDo you wish to install?"));
        RegisterInstallableFeature(new("OpenH3-IR Local CPU LLM", "openh3ir_llm", "https://github.com/ggml-org/llama.cpp", "ggml-org", "This will download the newest CPU build of llama.cpp from GitHub (about 25 MB).\nIt runs on your CPU only, on this machine only.\nNo model is downloaded: use 'Download default model', or point 'OpenH3 IR Model Path' at your own.\nDo you wish to install?"));
        RegisterInstallableFeature(new("OpenH3-IR Local GPU LLM", "openh3ir_llm_gpu", "https://github.com/frostyautumnleaf/Strata-Laminated", "frostyautumnleaf", "This will download the source of Strata-Laminated from GitHub, build its Qwen4 engine and GPU picture reader on this machine, and install its Python packages from PyPI into its own folder.\nNeeds Linux, an NVIDIA card, the CUDA toolkit, CMake, Ninja, a C++ compiler, git and Python 3.10+. Building takes several minutes.\nNo model is downloaded: point 'OpenH3 IR Model Path' at your own Qwen4-35B-A3B files.\nDo you wish to install?"));
        RegisterInstallableFeature(new("OpenH3-IR Default Model", "openh3ir_model", "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF", "Qwen", "This will download the Qwen3-VL 4B model and its vision file (about 3 GB, Apache-2.0) from Hugging Face.\nIt uses several GB of RAM while running. The download can take a while.\nDo you wish to download?"));
        RegisterInstallableFeature(new("MiniMax H3 Guide", "h3guide", "https://github.com/ethanfel/ComfyUI-MiniMax-H3-Guide", "ethanfel", "This will install the MiniMax H3 Guide (a prompt compiler for MiniMax H3, an alternative to OpenH3-IR), a third-party extension by community developer 'ethanfel' under the GPL-3.0 license, pinned to a reviewed version.\nIt downloads code from GitHub once, needs no extra Python packages, and ComfyUI will be restarted.\nIts optional prompt enhancement needs a generation tail file that you provide yourself, see 'MiniMax H3 Guide Tail'.\nDo you wish to install?"));
        RegisterInstallableFeature(new("MiniMax H3 Guide Multi-GPU Enhancement", "h3guide_multigpu", "https://github.com/frostyautumnleaf/strata-autumn-edition", "frostyautumnleaf", "This will download the source of Strata from GitHub and build its Qwen3-VL engine on this machine, which writes the MiniMax H3 Guide's enhanced prompt on all your GPUs at once.\nNeeds Linux, NVIDIA cards, the CUDA toolkit, CMake, Ninja, a C++ compiler and git. Building takes about a minute.\nNo model is downloaded or copied: it reads the text encoder and generation tail files you already have.\nDo you wish to install?"));
        RegisterInstallableFeature(new("MiniMax H3 Extender", "h3_extender", "https://github.com/tritant/ComfyUI_MiniMax_H3_Extender", "tritant", "This will install MiniMax H3 Extender (automatic long video generation), a third-party extension by community developer 'tritant', pinned to a reviewed version.\nIt also installs its Python requirements, and ComfyUI will be restarted.\nDo you wish to install?"));
        RegisterInstallableFeature(new("TeaCache", "teacache", "https://github.com/welltop-cn/ComfyUI-TeaCache", "welltop-cn"));
        RegisterInstallableFeature(new("H3 Optimizations", "h3_optimizations", "https://github.com/Zironic/H3-Optimizations", "Zironic", "This will install H3 Optimizations (memory and sparse-attention nodes for MiniMax H3), a third-party extension maintained by community developer 'Zironic'.\nIt requires a recent ComfyUI, and ComfyUI will be restarted after the install.\nWe cannot make any guarantees about it.\nDo you wish to install?"));
    }
}
