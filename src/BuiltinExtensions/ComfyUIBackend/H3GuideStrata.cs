using SwarmUI.Core;
using SwarmUI.Utils;
using System.IO;

namespace SwarmUI.Builtin_ComfyUIBackend;

/// <summary>Builds 'strata-qwen3vl' on this machine: the engine that runs MiniMax H3's text encoder and its generation tail on every GPU at once, for the MiniMax H3 Guide's prompt enhancement.
/// The 'SwarmMiniMaxH3GuidePrompt' node starts it for each prompt and it ends right after, so SwarmUI itself only installs it. See 'SwarmStrataWriter.py' for the other half.</summary>
public static class H3GuideStrata
{
    /// <summary>Where the source comes from.</summary>
    public const string RepoURL = "https://github.com/frostyautumnleaf/strata-autumn-edition";

    /// <summary>Prefix for this installer's log lines.</summary>
    public const string LogName = "MiniMax H3 Guide Strata";

    /// <summary>Folder that holds the source and the build.</summary>
    public static string Folder => Path.GetFullPath("dlbackend/strata_qwen3vl");

    /// <summary>The Strata checkout. The ComfyUI node looks for the engine in here as well, so keep them the same.</summary>
    public static string Source => $"{Folder}/strata-autumn-edition";

    /// <summary>The built program.</summary>
    public static string Engine => $"{Source}/build-qwen3vl/strata-qwen3vl";

    /// <summary>True if the engine is built.</summary>
    public static bool IsInstalled => File.Exists(Engine);

    /// <summary>Lock for installing.</summary>
    public static SemaphoreSlim Lock = new(1, 1);

    /// <summary>Folders the CUDA toolkit's own installers use, which are often not on the PATH.</summary>
    public static string[] CudaFolders = ["/usr/local/cuda/bin", "/opt/cuda/bin"];

    /// <summary>Returns the path of the CUDA compiler if it is not on the PATH but in one of the usual folders, otherwise null.</summary>
    public static string FindCudaCompiler()
    {
        string[] pathFolders = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(':', StringSplitOptions.RemoveEmptyEntries);
        if (pathFolders.Any(f => File.Exists($"{f}/nvcc")))
        {
            return null;
        }
        return CudaFolders.Select(f => $"{f}/nvcc").FirstOrDefault(File.Exists);
    }

    /// <summary>Downloads Strata and builds the engine. The model files are not touched: the engine reads the ones ComfyUI uses.</summary>
    public static async Task Install()
    {
        if (!OperatingSystem.IsLinux())
        {
            throw new SwarmReadableErrorException("The multi-GPU prompt enhancement engine is built from source, which is only set up for Linux.");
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
                await OpenH3IRStrata.RunStep("Updating Strata", "git", ["pull", "--ff-only"], Source, LogName);
            }
            else
            {
                await OpenH3IRStrata.RunStep("Downloading Strata", "git", ["clone", "--depth", "1", RepoURL, Source], Folder, LogName);
            }
            List<string> configure = ["-S", "engine/src/qwen3vl", "-B", "build-qwen3vl", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DQWEN3VL_CUDA_ARCH=native"];
            string compiler = FindCudaCompiler();
            if (compiler is not null)
            {
                configure.Add($"-DCMAKE_CUDA_COMPILER={compiler}");
            }
            await OpenH3IRStrata.RunStep("Configuring the engine", "cmake", [.. configure], Source, LogName);
            await OpenH3IRStrata.RunStep("Building the engine (about a minute)", "cmake", ["--build", "build-qwen3vl", "-j4"], Source, LogName);
            Logs.Info($"[{LogName}] Installed.");
        }
        finally
        {
            Lock.Release();
        }
    }
}
