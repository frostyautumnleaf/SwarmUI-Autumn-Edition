using FreneticUtilities.FreneticExtensions;
using Newtonsoft.Json.Linq;
using SwarmUI.Core;
using SwarmUI.Utils;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Security.Cryptography;

namespace SwarmUI.Builtin_ComfyUIBackend;

/// <summary>Builds and runs Strata-Laminated on this machine, as the GPU language model for OpenH3-IR. Strata runs Qwen4-35B-A3B only.
/// Its server starts with nothing loaded, loads the model with the first request, and gives all of its video memory back when told to unload, which the ComfyUI node does.</summary>
public static class OpenH3IRStrata
{
    /// <summary>Where the source comes from.</summary>
    public const string RepoURL = "https://github.com/frostyautumnleaf/Strata-Laminated";

    /// <summary>The name the server knows the model by.</summary>
    public const string ModelName = "openh3ir-local";

    /// <summary>The GGUF architecture name of the models Strata's Qwen4 engine runs.</summary>
    public const string Architecture = "qwen4exp";

    /// <summary>Folder that holds the source, the builds and the prepared models.</summary>
    public static string Folder => Path.GetFullPath("dlbackend/openh3ir_strata");

    /// <summary>The Strata-Laminated checkout.</summary>
    public static string Source => $"{Folder}/Strata-Laminated";

    /// <summary>File written only after a complete install.</summary>
    public static string MarkerFile => $"{Folder}/installed.json";

    /// <summary>True if the engine, the picture reader and the Python packages are all set up.</summary>
    public static bool IsInstalled => File.Exists(MarkerFile);

    /// <summary>Lock for installing and starting.</summary>
    public static SemaphoreSlim Lock = new(1, 1);

    /// <summary>The running server process, if any.</summary>
    public static Process Server;

    /// <summary>The port the running server listens on.</summary>
    public static int Port;

    /// <summary>The model file the running server was started with.</summary>
    public static string RunningModel;

    /// <summary>The picture token limits the running server was started with, as 'min-max'.</summary>
    public static string RunningImageTokens;

    /// <summary>Runs one step of setting up, and throws with the end of its output if it fails. <paramref name="logName"/> is the prefix of its log lines.</summary>
    public static async Task RunStep(string step, string program, string[] args, string workingDirectory, string logName = "OpenH3-IR Strata")
    {
        Logs.Info($"[{logName}] {step}...");
        ProcessStartInfo start = new(program, args) { UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, WorkingDirectory = workingDirectory };
        Queue<string> tail = new();
        void onLine(object sender, DataReceivedEventArgs e)
        {
            if (e.Data is null)
            {
                return;
            }
            Logs.Verbose($"[{logName}] {e.Data}");
            lock (tail)
            {
                tail.Enqueue(e.Data);
                if (tail.Count > 15)
                {
                    tail.Dequeue();
                }
            }
        }
        Process process;
        try
        {
            process = Process.Start(start);
        }
        catch (Win32Exception)
        {
            throw new SwarmReadableErrorException($"{step} failed: '{program}' is not installed, or not on the PATH.");
        }
        using (process)
        {
            process.OutputDataReceived += onLine;
            process.ErrorDataReceived += onLine;
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            try
            {
                await process.WaitForExitAsync(Program.GlobalProgramCancel);
            }
            finally
            {
                if (!process.HasExited)
                {
                    process.Kill(true);
                }
            }
            if (process.ExitCode != 0)
            {
                throw new SwarmReadableErrorException($"{step} failed (exit code {process.ExitCode}):\n{tail.JoinString("\n")}");
            }
        }
    }

    /// <summary>Downloads Strata-Laminated, builds its Qwen4 engine and GPU picture reader, and installs its Python packages into its own folder.</summary>
    public static async Task Install()
    {
        if (!OperatingSystem.IsLinux())
        {
            throw new SwarmReadableErrorException("The GPU language model is built from source, which is only set up for Linux.");
        }
        await Lock.WaitAsync(Program.GlobalProgramCancel);
        try
        {
            if (IsInstalled)
            {
                return;
            }
            Directory.CreateDirectory(Folder);
            if (Directory.Exists($"{Source}/.git"))
            {
                await RunStep("Updating Strata-Laminated", "git", ["pull", "--ff-only"], Source);
            }
            else
            {
                await RunStep("Downloading Strata-Laminated", "git", ["clone", "--depth", "1", RepoURL, Source], Folder);
            }
            // The engine is compiled for Qwen4's shape, for the graphics cards in this computer.
            await RunStep("Configuring the Qwen4 engine", "cmake", ["-S", "engine", "-B", "build-q4lite", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                "-DSTRATA_ENABLE_CUDA=ON", "-DSTRATA_NATIVE_EXPERTS=ON", "-DSTRATA_BUILD_TESTS=OFF", "-DSTRATA_GEOMETRY=q4_lite", "-DCMAKE_CUDA_ARCHITECTURES=native"], Source);
            await RunStep("Building the Qwen4 engine (several minutes)", "cmake", ["--build", "build-q4lite", "--target", "strata", "-j8"], Source);
            await RunStep("Configuring the GPU picture reader", "cmake", ["-S", "terminal/tools/vision", "-B", "build-vision", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                "-DSTRATA_PORTABLE=OFF", "-DSTRATA_VISION_CUDA=ON", "-DCMAKE_CUDA_ARCHITECTURES=native"], Source);
            await RunStep("Building the GPU picture reader", "cmake", ["--build", "build-vision", "--target", "strata-vision", "-j8"], Source);
            await RunStep("Creating a Python environment", "python3", ["-m", "venv", ".venv"], Source);
            await RunStep("Installing Strata's Python packages", $"{Source}/.venv/bin/python", ["-m", "pip", "install", "-r", "terminal/requirements.txt"], Source);
            File.WriteAllText(MarkerFile, new JObject() { ["commit"] = (await Utilities.QuickRunProcess("git", ["rev-parse", "HEAD"], Source)).Trim() }.ToString());
            Logs.Info("[OpenH3-IR Strata] Installed.");
        }
        finally
        {
            Lock.Release();
        }
    }

    /// <summary>Reads 'general.architecture' from a GGUF file's header, or null if it is not where GGUF files normally put it.</summary>
    public static string ReadArchitecture(string model)
    {
        using BinaryReader reader = new(File.OpenRead(model));
        if (!reader.ReadBytes(4).SequenceEqual("GGUF"u8.ToArray()))
        {
            return null;
        }
        reader.ReadBytes(4 + 8 + 8); // Version, tensor count, metadata count.
        string readText() => System.Text.Encoding.UTF8.GetString(reader.ReadBytes((int)Math.Min(reader.ReadUInt64(), 256)));
        return readText() == "general.architecture" && reader.ReadUInt32() == 8 ? readText() : null;
    }

    /// <summary>Makes Strata's small index for a model (under 1 GiB, the model itself is not copied), once per model file, and returns its folder.</summary>
    public static async Task<string> Prepare(string model)
    {
        FileInfo info = new(model);
        string key = Convert.ToHexString(SHA256.HashData(System.Text.Encoding.UTF8.GetBytes($"{model}\n{info.Length}\n{info.LastWriteTimeUtc.Ticks}")))[..16];
        string pack = $"{Folder}/packs/{key}";
        if (File.Exists($"{pack}/ready"))
        {
            return pack;
        }
        if (Directory.Exists(pack))
        {
            Directory.Delete(pack, true); // Left over from a preparation that did not finish.
        }
        Directory.CreateDirectory($"{Folder}/packs");
        string python = $"{Source}/.venv/bin/python";
        await RunStep("Preparing the model (only needed once per model)", python, ["terminal/tools/iq_pack.py", "--gguf", model, "--out", pack, "--compat-bf16"], Source);
        await RunStep("Writing the expert profile", python, ["-c", "import sys; sys.path.insert(0, 'terminal'); from strata_control import qwen4_family as q; q.write_uniform_profile(sys.argv[1])", $"{Folder}/expert-profile.bin"], Source);
        File.WriteAllText($"{pack}/ready", "");
        return pack;
    }

    /// <summary>Writes the run config for a model, with its picture reader if there is a vision file beside it.
    /// <paramref name="minImageTokens"/> and <paramref name="maxImageTokens"/> are the fewest and most tokens the reader turns a picture into.</summary>
    public static string WriteConfig(string model, string pack, int minImageTokens, int maxImageTokens)
    {
        string projector = OpenH3IRLocalLLM.FindMMProj(model);
        JArray args = new("--pack", pack, "--native", model, "--expert-profile", $"{Folder}/expert-profile.bin", "--expert-cache", "auto",
            "--prefill", "4096", "--max-context", $"{OpenH3IRLocalLLM.ContextSize}", "--kv", "fp16", "--spec", "2", "--vram-reserve-mib", "512",
            // Read the n-gram table from the drive, so it takes no RAM.
            "--ple-io", "direct");
        JObject config = new()
        {
            ["exe"] = $"{Source}/build-q4lite/strata",
            ["arch"] = "qwen4exp_q4_lite",
            ["model_name"] = ModelName,
            ["tokenizer"] = $"{pack}/tokenizer",
            ["args"] = args,
            // For the requests that reason: a short think, so a brief does not take much longer. Earlier reasoning is kept, which is Strata's default.
            ["reasoning_effort"] = "low",
            ["reasoning_budget_tokens"] = 4096,
            ["env"] = new JObject() { ["STRATA_NO_ARENA_THP"] = "1" }
        };
        if (projector is not null)
        {
            args.Add("--vision");
            // 'elastic' off: the reader takes its video memory before the engine sizes itself. Started later, it finds the card full and falls back to the CPU.
            config["vision"] = new JObject() { ["exe"] = $"{Source}/build-vision/bin/strata-vision", ["mmproj"] = projector, ["model"] = model, ["gpu"] = true, ["elastic"] = false, ["min_tokens"] = minImageTokens, ["max_tokens"] = maxImageTokens };
            Logs.Info($"[OpenH3-IR Strata] Using vision file {Path.GetFileName(projector)}");
        }
        else
        {
            Logs.Warning($"[OpenH3-IR Strata] No mmproj file beside '{model}', so it cannot read attached pictures or videos.");
        }
        string path = $"{Folder}/config.json";
        File.WriteAllText(path, config.ToString());
        return path;
    }

    /// <summary>Starts the server if it is not already running that model, and returns its OpenAI-style base URL. Nothing is loaded onto the GPU until the first request.
    /// <paramref name="customModel"/> is the first file of a Qwen4-35B-A3B GGUF.
    /// <paramref name="minImageTokens"/> and <paramref name="maxImageTokens"/> limit how many tokens a picture is read with. The server is restarted if they differ from the running one.</summary>
    public static async Task<string> EnsureRunning(string customModel, int minImageTokens = OpenH3IRLocalLLM.DefaultMinImageTokens, int maxImageTokens = OpenH3IRLocalLLM.DefaultMaxImageTokens)
    {
        await Lock.WaitAsync(Program.GlobalProgramCancel);
        try
        {
            if (string.IsNullOrWhiteSpace(customModel))
            {
                customModel = Environment.GetEnvironmentVariable("SWARM_OPENH3_MODEL");
            }
            if (string.IsNullOrWhiteSpace(customModel))
            {
                throw new SwarmUserErrorException("'OpenH3 IR Use GPU' runs Qwen4-35B-A3B only. Set 'OpenH3 IR Model Path' to its '.gguf' file.");
            }
            string model = Path.GetFullPath(customModel.Trim().Trim('"'));
            if (!model.EndsWith(".gguf", StringComparison.OrdinalIgnoreCase) || !File.Exists(model) || ReadArchitecture(model) != Architecture)
            {
                throw new SwarmUserErrorException($"'OpenH3 IR Use GPU' needs a Qwen4-35B-A3B '.gguf' file (the first one, if split) in 'OpenH3 IR Model Path', got '{customModel}'.");
            }
            string imageTokens = $"{minImageTokens}-{maxImageTokens}";
            if (Server is not null && !Server.HasExited)
            {
                if (RunningModel == model && RunningImageTokens == imageTokens)
                {
                    return $"http://127.0.0.1:{Port}/v1";
                }
                Stop();
            }
            if (!IsInstalled)
            {
                throw new SwarmUserErrorException("The GPU language model is not set up. Click 'Set up local GPU LLM' in the OpenH3 IR group, or turn 'OpenH3 IR Use GPU' off.");
            }
            // The CPU server has no use while this one is in charge, and its model takes RAM that Strata can put to use.
            OpenH3IRLocalLLM.Stop();
            string config = WriteConfig(model, await Prepare(model), minImageTokens, maxImageTokens);
            using (TcpListener listener = new(IPAddress.Loopback, 0))
            {
                listener.Start();
                Port = ((IPEndPoint)listener.LocalEndpoint).Port;
                listener.Stop();
            }
            // '--offline' keeps the server from fetching picture URLs or starting tool programs.
            ProcessStartInfo start = new($"{Source}/.venv/bin/python", ["terminal/serve/server.py", "--engine", "strata", "--config", config,
                "--host", "127.0.0.1", "--port", $"{Port}", "--lazy", "--offline"])
            {
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WorkingDirectory = Source
            };
            start.Environment["PYTHONUNBUFFERED"] = "1";
            // A key meant for another Strata server would make this one refuse SwarmUI's requests.
            start.Environment.Remove("STRATA_API_KEY");
            Logs.Info("[OpenH3-IR Strata] Starting the local GPU language model server...");
            Server = Process.Start(start);
            RunningModel = model;
            RunningImageTokens = imageTokens;
            Server.OutputDataReceived += (_, e) => Logs.Verbose($"[OpenH3-IR Strata] {e.Data}");
            Server.ErrorDataReceived += (_, e) => Logs.Verbose($"[OpenH3-IR Strata] {e.Data}");
            Server.BeginOutputReadLine();
            Server.BeginErrorReadLine();
            using HttpClient local = new(new HttpClientHandler() { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(5) };
            Stopwatch waited = Stopwatch.StartNew();
            while (waited.Elapsed < TimeSpan.FromMinutes(5))
            {
                if (Server.HasExited)
                {
                    throw new SwarmReadableErrorException($"The GPU language model server stopped while starting (exit code {Server.ExitCode}). Enable Verbose logs to see why.");
                }
                try
                {
                    using HttpResponseMessage health = await local.GetAsync($"http://127.0.0.1:{Port}/health", Program.GlobalProgramCancel);
                    if (health.IsSuccessStatusCode)
                    {
                        return $"http://127.0.0.1:{Port}/v1";
                    }
                }
                catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
                {
                    Program.GlobalProgramCancel.ThrowIfCancellationRequested();
                }
                await Task.Delay(500, Program.GlobalProgramCancel);
            }
            Stop();
            throw new SwarmReadableErrorException("The GPU language model server did not become ready within 5 minutes.");
        }
        finally
        {
            Lock.Release();
        }
    }

    /// <summary>Stops the server and its engine, if running.</summary>
    public static void Stop()
    {
        if (Server is not null && !Server.HasExited)
        {
            Server.Kill(true);
        }
        Server = null;
    }
}
