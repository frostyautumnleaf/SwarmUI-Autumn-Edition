using System.IO;
using System.Security.Cryptography;
using System.Text;
using FreneticUtilities.FreneticExtensions;
using Newtonsoft.Json.Linq;
using SwarmUI.Media;
using SwarmUI.Text2Image;
using SwarmUI.Utils;

namespace SwarmUI.Builtin_ComfyUIBackend;

/// <summary>Automatic long-video generation with the ComfyUI_MiniMax_H3_Extender custom nodes: chains clips with motion context until the requested length is reached.</summary>
public partial class WorkflowGenerator
{
    /// <summary>MiniMax H3's fixed frame rate.</summary>
    public const int H3ExtenderFPS = 24;

    /// <summary>Rounds a frame count up to the H3 frame grid (17n+5).</summary>
    public static int H3ExtenderAlignFrames(int frames)
    {
        frames = Math.Max(5, frames);
        return frames + ((5 - frames % 17) + 17) % 17;
    }

    /// <summary>Plans clip durations (in seconds) so that the joined video reaches the target length.
    /// Every clip after the first repeats 'context' frames of the previous one, which get trimmed off.</summary>
    public static List<double> H3ExtenderPlanClips(double targetSeconds, double clipSeconds, int context)
    {
        int target = (int)Math.Round(targetSeconds * H3ExtenderFPS);
        // A clip must be longer than the context it repeats, or the video would never grow.
        int clip = H3ExtenderAlignFrames(Math.Max((int)Math.Round(clipSeconds * H3ExtenderFPS), context + 17));
        int total = Math.Min(clip, H3ExtenderAlignFrames(target));
        List<double> clips = [total / (double)H3ExtenderFPS];
        while (total < target && clips.Count < 512)
        {
            // The last clip is only as long as needed, but long enough to add something beyond its context.
            int next = Math.Min(clip, H3ExtenderAlignFrames(Math.Max(context + 17, target - total + context)));
            clips.Add(next / (double)H3ExtenderFPS);
            total += next - context;
        }
        return clips;
    }

    /// <summary>True if the H3 Extender group is enabled and usable for the current model.</summary>
    public bool UsesH3Extender()
    {
        return IsMiniMaxH3() && Features.Contains("h3_extender") && !RestrictCustomNodes && UserInput.TryGet(ComfyUIBackendExtension.H3ExtenderLength, out double _);
    }

    /// <summary>Generates the whole video through the H3 Extender and saves it.</summary>
    public void CreateH3ExtendedVideo()
    {
        if (Features.Contains("h3guide") && UserInput.TryGet(ComfyUIBackendExtension.H3GuideStyle, out string _))
        {
            throw new SwarmUserErrorException("The 'MiniMax H3 Guide' group cannot be used with the H3 Extender yet. Disable one of them, or use 'OpenH3 IR' with the Extender.");
        }
        int context = int.Parse(UserInput.Get(ComfyUIBackendExtension.H3ExtenderContextFrames, "22"));
        double clipSeconds = UserInput.Get(ComfyUIBackendExtension.H3ExtenderClipLength, 10);
        List<double> durations = H3ExtenderPlanClips(UserInput.Get(ComfyUIBackendExtension.H3ExtenderLength, 30), clipSeconds, context);
        PromptRegion region = new(UserInput.Get(T2IParamTypes.Prompt, ""));
        string mainPrompt = string.IsNullOrWhiteSpace(region.VideoPrompt) ? region.GlobalPrompt.Trim() : region.VideoPrompt.Trim();
        // Optional per-clip prompts, separated by lines of '---'. The last one repeats for the remaining clips.
        string[] clipPrompts = UserInput.Get(ComfyUIBackendExtension.H3ExtenderClipPrompts, "")
            .Replace("\r", "").Split("\n---\n", StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries);
        long seed = Math.Max(0, UserInput.Get(T2IParamTypes.Seed, 0));
        JArray clips = [];
        for (int i = 0; i < durations.Count; i++)
        {
            clips.Add(new JObject()
            {
                ["id"] = $"clip_{i + 1}",
                ["prompt"] = clipPrompts.Length == 0 ? mainPrompt : clipPrompts[Math.Min(i, clipPrompts.Length - 1)],
                ["seed"] = seed + i,
                ["seed_mode"] = "fixed",
                ["duration"] = durations[i],
                ["validated"] = false
            });
        }
        string clipsJson = new JObject() { ["version"] = 2, ["generation_mode"] = "ref2va", ["motion_context"] = true, ["clips"] = clips }.ToString(Newtonsoft.Json.Formatting.None);
        int width = UserInput.GetImageWidth(), height = UserInput.GetImageHeight();
        int steps = UserInput.Get(T2IParamTypes.Steps, 20);
        string sampler = UserInput.Get(ComfyUIBackendExtension.SamplerParam, "res_multistep", sectionId: T2IParamInput.SectionID_Video);
        string scheduler = UserInput.Get(ComfyUIBackendExtension.SchedulerParam, "simple", sectionId: T2IParamInput.SectionID_Video);
        StringBuilder identity = new($"{clipsJson}|{width}x{height}|{steps}|{sampler}|{scheduler}|{FinalLoadedModel?.Name}|{UserInput.Get(T2IParamTypes.Loras)?.JoinString(",")}|{UserInput.Get(T2IParamTypes.LoraWeights)?.JoinString(",")}");
        JObject inputs = new()
        {
            ["model"] = CurrentModel.Path,
            ["clip"] = CurrentTextEnc.Path,
            ["vae"] = CurrentVae.Path,
            ["audio_vae"] = CurrentAudioVae.Path,
            ["run_mode"] = "full_batch",
            ["width"] = width,
            ["height"] = height,
            ["ref_image_size"] = "match",
            ["steps"] = steps,
            ["sampler_name"] = sampler,
            ["scheduler"] = scheduler,
            ["denoise"] = 1.0,
            ["context_length"] = $"{context}",
            ["audio_context_length"] = 0,
            ["clips_json"] = clipsJson,
            ["resolution_mode"] = "manual",
            ["megapixels"] = width * height / 1_000_000.0,
            ["refs_json"] = "{\"version\":1,\"refs\":[]}",
            ["generation_mode"] = "ref2va",
            ["motion_context"] = true,
            ["refine_enabled"] = false,
            ["refine_scale"] = 1.5,
            ["refine_steps"] = 4,
            ["refine_denoise"] = 0.3
        };
        // References: the prompt's images, videos and audio. With no prompt images, the Init Image is used as the first picture reference.
        List<Image> images = [];
        string imageParam = "promptimages.";
        if (UserInput.TryGet(T2IParamTypes.PromptImages, out List<Image> promptImages))
        {
            images.AddRange(promptImages.Take(9));
        }
        if (images.Count == 0 && UserInput.TryGet(T2IParamTypes.InitImage, out Image initImage))
        {
            images.Add(initImage);
            imageParam = "initimage";
        }
        if (images.Count > 0)
        {
            JObject pack = [];
            for (int i = 0; i < images.Count; i++)
            {
                identity.Append($"|{Utilities.HashSHA256(images[i].RawData)}");
                pack[$"ref_{i + 1}"] = LoadImage(images[i], "${" + (imageParam == "initimage" ? imageParam : imageParam + i) + "}", false).Path;
            }
            inputs["ref_pack"] = new JArray() { CreateNode("MiniMaxH3ReferencePackBridge", pack), 0 };
        }
        if (UserInput.TryGet(T2IParamTypes.PromptVideos, out List<VideoFile> videos))
        {
            for (int i = 0; i < videos.Count && i < 3; i++)
            {
                identity.Append($"|{Utilities.HashSHA256(videos[i].RawData)}");
                WGNodeData video = LoadVideo(videos[i], "${promptvideos." + i + "}", false);
                string resample = CreateNode("SwarmVideoResampleFPS", new JObject()
                {
                    ["images"] = video.Path,
                    ["fps_in"] = video.FPS,
                    ["fps_out"] = H3ExtenderFPS,
                    ["method"] = "linear"
                });
                inputs[$"ref_video_{i + 1}"] = new JArray() { resample, 0 };
            }
        }
        if (UserInput.TryGet(T2IParamTypes.PromptAudios, out List<AudioFile> audios))
        {
            for (int i = 0; i < audios.Count && i < 3; i++)
            {
                identity.Append($"|{Utilities.HashSHA256(audios[i].RawData)}");
                inputs[$"ref_audio_{i + 1}"] = new JArray() { CreateAudioLoadNode(audios[i], "${promptaudios." + i + "}"), 0 };
            }
        }
        if (UserInput.TryGet(ComfyUIBackendExtension.OpenH3IRCreativity, out string creativity) && Features.Contains("openh3ir"))
        {
            // OpenH3-IR's briefs replace the clip prompts through the Extender's prompt input.
            int clipFrames = H3ExtenderAlignFrames((int)Math.Round(clipSeconds * H3ExtenderFPS));
            if (durations.Count > 128)
            {
                throw new SwarmUserErrorException($"With OpenH3 IR, the H3 Extender supports at most 128 clips, but this needs {durations.Count}. Use longer clips or a shorter video.");
            }
            int count = durations.Count;
            JObject prompts = [];
            if (UserInput.Get(ComfyUIBackendExtension.H3ExtenderShotPerClip, false))
            {
                // The language model splits the prompt into one part per clip, and each part gets its own shot brief.
                JObject irInputs = CreateOpenH3IRInputs(creativity, clipFrames);
                irInputs["prompt"] = mainPrompt;
                irInputs["count"] = count;
                irInputs["parts"] = new JArray(clipPrompts).ToString(Newtonsoft.Json.Formatting.None);
                irInputs["durations"] = new JArray(durations).ToString(Newtonsoft.Json.Formatting.None);
                string clipsNode = CreateNode("SwarmOpenH3IRClipPrompts", irInputs);
                for (int i = 0; i < count; i++)
                {
                    prompts[$"prompt_{i + 1}"] = new JArray() { clipsNode, i };
                }
                identity.Append($"|ir-split|{irInputs.ToString(Newtonsoft.Json.Formatting.None)}");
            }
            else
            {
                for (int i = 0; i < count; i++)
                {
                    string text = clipPrompts.Length == 0 ? mainPrompt : clipPrompts[Math.Min(i, clipPrompts.Length - 1)];
                    prompts[$"prompt_{i + 1}"] = CreateOpenH3IRPrompt(text, (int)Math.Round(durations[i] * H3ExtenderFPS));
                    identity.Append($"|ir|{text}|{creativity}|{UserInput.Get(ComfyUIBackendExtension.OpenH3IRSeed, 7)}");
                }
            }
            inputs["prompt_pack"] = new JArray() { CreateNode("MiniMaxH3PromptPackBridge", prompts), 0 };
        }
        // The Extender keeps its clip cache on disk under the node's ID. A per-settings ID means other settings never reuse stale clips,
        // while re-running identical settings after an interrupt resumes where it stopped.
        string owner = "swarmh3_" + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(identity.ToString())))[..16].ToLowerInvariant();
        CleanH3ExtenderCache();
        CreateNode("MiniMaxH3Extender", inputs, owner);
        string decode = CreateNode("MiniMaxH3MotionContextDiskFinalDecode", new JObject()
        {
            ["cache"] = new JArray() { owner, 0 },
            ["vae"] = CurrentVae.Path,
            ["audio_vae"] = CurrentAudioVae.Path,
            ["fps"] = (double)H3ExtenderFPS,
            ["filename_prefix"] = "swarm_h3_extender",
            ["output_directory"] = "",
            ["codec"] = "H.264",
            ["crf"] = 19,
            ["preset"] = "fast",
            ["audio_bitrate"] = "192k",
            ["autoplay"] = false,
            ["auto_save_project"] = false,
            ["save_individual_clips"] = false,
            // These download extra models on first use, so they are left off.
            ["relayvsr_x2"] = false,
            ["relayvsr_detail"] = 50,
            ["face_refine_enabled"] = false,
            ["face_refine_settings"] = "{}"
        });
        CreateNode("SwarmSaveVideoFileWS", new JObject()
        {
            ["video"] = new JArray() { decode, 0 }
        });
    }

    /// <summary>Deletes clip caches from SwarmUI runs that have not been touched for two days.</summary>
    public static void CleanH3ExtenderCache()
    {
        string folder = $"{ComfyUIBackendExtension.Folder}/DLNodes/ComfyUI_MiniMax_H3_Extender/cache";
        if (!Directory.Exists(folder))
        {
            return;
        }
        try
        {
            foreach (string path in Directory.EnumerateFileSystemEntries(folder, "chain_extender_swarmh3_*"))
            {
                if (DateTime.UtcNow - File.GetLastWriteTimeUtc(path) > TimeSpan.FromDays(2))
                {
                    if (Directory.Exists(path))
                    {
                        Directory.Delete(path, true);
                    }
                    else
                    {
                        File.Delete(path);
                    }
                }
            }
        }
        catch (Exception ex)
        {
            Logs.Warning($"Could not clean old H3 Extender cache files: {ex.Message}");
        }
    }
}
