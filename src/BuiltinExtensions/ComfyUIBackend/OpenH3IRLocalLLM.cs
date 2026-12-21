using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using Newtonsoft.Json.Linq;
using SwarmUI.Core;
using SwarmUI.Utils;

namespace SwarmUI.Builtin_ComfyUIBackend;

/// <summary>Installs and runs a CPU-only llama.cpp server on this machine, as the local language model for OpenH3-IR.
/// The program comes from the newest llama.cpp release build, the model is a fixed version, and every file is checked against its SHA-256.</summary>
public static class OpenH3IRLocalLLM
{
    /// <summary>Releases listing of llama.cpp.</summary>
    public const string ReleasesURL = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15";

    /// <summary>Pinned location of the official Qwen3-VL 4B GGUF files (Apache-2.0, can read images).</summary>
    public const string ModelBaseURL = "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/1cd86afb9a95c410a6038ab3b40d8b578c892266/";

    /// <summary>The model weights and vision projector files, with their SHA-256 hashes.</summary>
    public static (string File, string Hash)[] ModelFiles =
    [
        ("Qwen3VL-4B-Instruct-Q4_K_M.gguf", "66358cb18bb6b3b1b6675aa412c7a88ef01d228f481184d13668e5201c730a0a"),
        ("mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf", "30ba2c7dd3127a4561b6cba9d13d0f711c91bdb38742e2f56d73c8cb596bd06d")
    ];

    /// <summary>Folder that holds the program and model.</summary>
    public static string Folder => Path.GetFullPath("dlbackend/openh3ir_llm");

    /// <summary>File written only after a complete install, naming the server program's folder.</summary>
    public static string MarkerFile => $"{Folder}/installed.json";

    /// <summary>True if the server program is installed.</summary>
    public static bool IsInstalled => File.Exists(MarkerFile);

    /// <summary>True if the default model files are downloaded. They only get their final names once verified.</summary>
    public static bool IsModelDownloaded => ModelFiles.All(m => File.Exists($"{Folder}/models/{m.File}"));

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

    /// <summary>Default for the fewest tokens a picture is read with. Qwen-VL grounding wants at least 1024.</summary>
    public const int DefaultMinImageTokens = 1024;

    /// <summary>Default for the most tokens a picture is read with, which is also Strata's own default.</summary>
    public const int DefaultMaxImageTokens = 4096;

    /// <summary>The highest picture token limit that can be set.</summary>
    public const int LimitImageTokens = 16384;

    /// <summary>Throws a readable error if the picture token limits contradict each other.</summary>
    public static void CheckImageTokens(int minImageTokens, int maxImageTokens)
    {
        if (minImageTokens > maxImageTokens)
        {
            throw new SwarmUserErrorException($"'OpenH3 IR Min Image Tokens' ({minImageTokens}) cannot be above 'OpenH3 IR Max Image Tokens' ({maxImageTokens}).");
        }
    }

    /// <summary>Context size. OpenH3-IR's writing calls ask for up to 20000 output tokens on top of prompts of over 10000, so this leaves room for both.</summary>
    public const int ContextSize = 40960;

    /// <summary>Number of physical CPU cores, or 0 if unknown (only Linux is read).</summary>
    public static int PhysicalCores()
    {
        const string cpus = "/sys/devices/system/cpu";
        if (!Directory.Exists(cpus))
        {
            return 0;
        }
        // Hardware threads of one core report the same sibling list, so the distinct lists count the cores.
        return Directory.EnumerateDirectories(cpus, "cpu*").Select(d => $"{d}/topology/thread_siblings_list")
            .Where(File.Exists).Select(f => File.ReadAllText(f).Trim()).Distinct().Count();
    }

    /// <summary>Finds the vision projector beside a model file, or null if the folder has none. With several, the one whose name best matches the model wins.</summary>
    public static string FindMMProj(string model)
    {
        string name = Path.GetFileNameWithoutExtension(model).ToLowerInvariant();
        static int commonLength(string a, string b) => Enumerable.Range(0, Math.Min(a.Length, b.Length)).TakeWhile(i => a[i] == b[i]).Count();
        return Directory.EnumerateFiles(Path.GetDirectoryName(model), "*.gguf")
            .Where(f => Path.GetFileName(f).Contains("mmproj", StringComparison.OrdinalIgnoreCase))
            .OrderByDescending(f => commonLength(name, Path.GetFileNameWithoutExtension(f).ToLowerInvariant().Replace("mmproj-", "").Replace("mmproj_", "")))
            .ThenBy(f => f, StringComparer.OrdinalIgnoreCase)
            .FirstOrDefault();
    }

    /// <summary>Name of the llama.cpp release archive for this machine.</summary>
    public static string AssetName(string tag)
    {
        string arch = RuntimeInformation.OSArchitecture == Architecture.Arm64 ? "arm64" : "x64";
        if (OperatingSystem.IsWindows())
        {
            return $"llama-{tag}-bin-win-cpu-{arch}.zip";
        }
        if (OperatingSystem.IsMacOS())
        {
            return $"llama-{tag}-bin-macos-{arch}.tar.gz";
        }
        return $"llama-{tag}-bin-ubuntu-{arch}.tar.gz";
    }

    /// <summary>Downloads and verifies the server program. Does nothing if already installed.</summary>
    public static async Task Install()
    {
        await Lock.WaitAsync(Program.GlobalProgramCancel);
        try
        {
            if (IsInstalled)
            {
                return;
            }
            Directory.CreateDirectory(Folder);
            Logs.Info("[OpenH3-IR LLM] Looking for the newest llama.cpp build...");
            using HttpRequestMessage request = new(HttpMethod.Get, ReleasesURL);
            request.Headers.TryAddWithoutValidation("User-Agent", "SwarmUI");
            request.Headers.TryAddWithoutValidation("Accept", "application/vnd.github+json");
            using HttpResponseMessage response = await Utilities.UtilWebClient.SendAsync(request, Program.GlobalProgramCancel);
            response.EnsureSuccessStatusCode();
            JArray releases = JArray.Parse(await response.Content.ReadAsStringAsync(Program.GlobalProgramCancel));
            JToken asset = null;
            string tag = null;
            foreach (JToken release in releases)
            {
                tag = $"{release["tag_name"]}";
                if (tag.Length < 2 || tag[0] != 'b' || !tag[1..].All(char.IsAsciiDigit) || (bool)release["draft"])
                {
                    continue;
                }
                asset = release["assets"].FirstOrDefault(a => $"{a["name"]}" == AssetName(tag) && $"{a["digest"]}".StartsWith("sha256:"));
                if (asset is not null)
                {
                    break;
                }
            }
            if (asset is null)
            {
                throw new SwarmReadableErrorException("No recent llama.cpp release has a CPU build for this computer.");
            }
            string archive = $"{Folder}/{AssetName(tag)}";
            Logs.Info($"[OpenH3-IR LLM] Downloading llama.cpp {tag}...");
            await Download($"{asset["browser_download_url"]}", archive, $"{asset["digest"]}"["sha256:".Length..]);
            string programFolder = $"{Folder}/llama-{tag}";
            if (Directory.Exists(programFolder))
            {
                Directory.Delete(programFolder, true);
            }
            Directory.CreateDirectory(programFolder);
            // 'tar' reads both the tar.gz builds and, on Windows, the zip build.
            using (Process unpack = Process.Start(new ProcessStartInfo("tar", ["-xf", archive, "-C", programFolder]) { UseShellExecute = false }))
            {
                await unpack.WaitForExitAsync(Program.GlobalProgramCancel);
                if (unpack.ExitCode != 0)
                {
                    throw new SwarmReadableErrorException($"Unpacking llama.cpp failed with exit code {unpack.ExitCode}.");
                }
            }
            File.Delete(archive);
            string serverName = OperatingSystem.IsWindows() ? "llama-server.exe" : "llama-server";
            string server = Directory.EnumerateFiles(programFolder, serverName, SearchOption.AllDirectories).FirstOrDefault()
                ?? throw new SwarmReadableErrorException("The llama.cpp download holds no llama-server.");
            File.WriteAllText(MarkerFile, new JObject() { ["tag"] = tag, ["server"] = server }.ToString());
            Logs.Info("[OpenH3-IR LLM] Installed.");
        }
        finally
        {
            Lock.Release();
        }
    }

    /// <summary>Downloads and verifies the default model files. Files already present are kept.</summary>
    public static async Task DownloadModel()
    {
        await Lock.WaitAsync(Program.GlobalProgramCancel);
        try
        {
            Directory.CreateDirectory($"{Folder}/models");
            foreach ((string file, string hash) in ModelFiles)
            {
                string target = $"{Folder}/models/{file}";
                if (File.Exists(target))
                {
                    continue;
                }
                Logs.Info($"[OpenH3-IR LLM] Downloading model file {file}...");
                await Download($"{ModelBaseURL}{file}", target, hash);
            }
        }
        finally
        {
            Lock.Release();
        }
    }

    /// <summary>Downloads to a temporary name, verifies the hash, and only then moves into place.</summary>
    public static async Task Download(string url, string target, string hash)
    {
        string part = $"{target}.part";
        long lastLogged = 0;
        await Utilities.DownloadFile(url, part, (done, total, perSecond) =>
        {
            if (total > 0 && done - lastLogged > total / 10)
            {
                lastLogged = done;
                Logs.Info($"[OpenH3-IR LLM] {done * 100 / total}% of {Path.GetFileName(target)}");
            }
        }, verifyHash: hash);
        File.Move(part, target, true);
    }

    /// <summary>Starts the server if needed, waits until it has loaded, and returns its OpenAI-compatible address.
    /// <paramref name="customModel"/> is a GGUF file to use instead of the downloaded one, or empty.
    /// <paramref name="minImageTokens"/> and <paramref name="maxImageTokens"/> limit how many tokens a picture is read with. The server is restarted if they differ from the running one.</summary>
    public static async Task<string> EnsureRunning(string customModel = "", int minImageTokens = DefaultMinImageTokens, int maxImageTokens = DefaultMaxImageTokens)
    {
        await Lock.WaitAsync(Program.GlobalProgramCancel);
        try
        {
            // The launcher can name a default model (launch-linux-wrapped.sh --openh3model), used when the UI gives none.
            if (string.IsNullOrWhiteSpace(customModel))
            {
                customModel = Environment.GetEnvironmentVariable("SWARM_OPENH3_MODEL");
            }
            string model = $"{Folder}/models/{ModelFiles[0].File}";
            string projector = $"{Folder}/models/{ModelFiles[1].File}";
            if (!string.IsNullOrWhiteSpace(customModel))
            {
                model = Path.GetFullPath(customModel.Trim().Trim('"'));
                if (!model.EndsWith(".gguf", StringComparison.OrdinalIgnoreCase) || !File.Exists(model) || Path.GetFileName(model).Contains("mmproj", StringComparison.OrdinalIgnoreCase))
                {
                    throw new SwarmUserErrorException($"OpenH3 IR Model Path must point to a model '.gguf' file (not the mmproj) on this computer, got '{customModel}'.");
                }
                projector = FindMMProj(model);
            }
            else if (!IsModelDownloaded)
            {
                throw new SwarmUserErrorException("No model for the local OpenH3 IR server. Click 'Download default model' in the OpenH3 IR group, or set 'OpenH3 IR Model Path' to your own.");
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
                throw new SwarmUserErrorException("The local OpenH3 IR language model server is not installed. Click 'Set up local CPU LLM' in the OpenH3 IR group, or fill in 'OpenH3 IR LLM URL'.");
            }
            string server = $"{JObject.Parse(File.ReadAllText(MarkerFile))["server"]}";
            using (TcpListener listener = new(IPAddress.Loopback, 0))
            {
                listener.Start();
                Port = ((IPEndPoint)listener.LocalEndpoint).Port;
                listener.Stop();
            }
            // Low reasoning with a small budget, for the requests that reason: OpenH3-IR's JSON questions turn it off themselves. OpenH3-IR sets temperature itself on each request and recommends no other sampling values, so those stay at llama.cpp's defaults.
            List<string> arguments = ["-m", model, "--host", "127.0.0.1", "--port", $"{Port}", "-c", $"{ContextSize}", "-np", "1", "--device", "none", "-ngl", "0",
                "--offline", "--no-webui", "--jinja", "--reasoning", "on", "--reasoning-effort", "low", "--reasoning-budget", "4096", "--reasoning-preserve", "-lzm", "on", "--load-mode", "mmap", "-a", "openh3ir-local"];
            // Benchmarked on an 8-core/16-thread CPU: writing is fastest on the physical cores (llama.cpp's default), while reading prompts
            // was 10-20% faster with 1.5x as many threads. Using every hardware thread for writing halved its speed.
            int cores = PhysicalCores();
            if (cores > 0 && Environment.ProcessorCount >= cores * 2)
            {
                arguments.AddRange(["-tb", $"{cores * 3 / 2}"]);
            }
            if (projector is not null)
            {
                arguments.AddRange(["--mmproj", projector, "--no-mmproj-offload", "--image-min-tokens", $"{minImageTokens}", "--image-max-tokens", $"{maxImageTokens}"]);
                Logs.Info($"[OpenH3-IR LLM] Using vision file {Path.GetFileName(projector)}");
            }
            else
            {
                Logs.Warning($"[OpenH3-IR LLM] No mmproj file beside '{model}', so this model cannot read attached pictures or videos.");
            }
            ProcessStartInfo start = new(server, arguments)
            {
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                WorkingDirectory = Path.GetDirectoryName(server)
            };
            // The build's libraries sit beside the program.
            start.Environment[OperatingSystem.IsMacOS() ? "DYLD_LIBRARY_PATH" : "LD_LIBRARY_PATH"] = Path.GetDirectoryName(server);
            Logs.Info("[OpenH3-IR LLM] Starting the local CPU language model server...");
            Server = Process.Start(start);
            RunningModel = model;
            RunningImageTokens = imageTokens;
            Server.OutputDataReceived += (_, e) => Logs.Verbose($"[OpenH3-IR LLM] {e.Data}");
            Server.ErrorDataReceived += (_, e) => Logs.Verbose($"[OpenH3-IR LLM] {e.Data}");
            Server.BeginOutputReadLine();
            Server.BeginErrorReadLine();
            using HttpClient local = new(new HttpClientHandler() { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(5) };
            Stopwatch waited = Stopwatch.StartNew();
            while (waited.Elapsed < TimeSpan.FromMinutes(5))
            {
                if (Server.HasExited)
                {
                    throw new SwarmReadableErrorException($"The local language model server stopped while starting (exit code {Server.ExitCode}). Enable Verbose logs to see why.");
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
            throw new SwarmReadableErrorException("The local language model server did not become ready within 5 minutes.");
        }
        finally
        {
            Lock.Release();
        }
    }

    /// <summary>Stops the server, if running.</summary>
    public static void Stop()
    {
        if (Server is not null && !Server.HasExited)
        {
            Server.Kill(true);
        }
        Server = null;
    }
}
