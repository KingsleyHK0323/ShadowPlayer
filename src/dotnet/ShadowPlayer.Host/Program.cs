using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Threading;

namespace ShadowPlayer.Host;

internal static class Program
{
    private const string ProtocolVersion = "1.0.0";
    private const string ExpectedWorkerIdentity = "shadowplayer-worker-python";

    private static int Main(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: ShadowPlayer.Host <pythonExecutable> <workerDirectory>");
            Console.Error.WriteLine("  Runs the ShadowPlayer Python worker --health check and validates the JSON response.");
            return 2;
        }

        string pythonExecutable = args[0];
        string workerDirectory = args[1];

        if (!File.Exists(pythonExecutable))
        {
            Console.Error.WriteLine($"Error: Python executable not found: {pythonExecutable}");
            return 3;
        }

        if (!Directory.Exists(workerDirectory))
        {
            Console.Error.WriteLine($"Error: Worker directory not found: {workerDirectory}");
            return 4;
        }

        var workerPath = Path.Combine(workerDirectory, "worker.py");
        if (!File.Exists(workerPath))
        {
            Console.Error.WriteLine($"Error: worker.py not found in directory: {workerDirectory}");
            return 5;
        }

        var startInfo = new ProcessStartInfo
        {
            FileName = pythonExecutable,
            Arguments = $"\"{workerPath}\" --health",
            WorkingDirectory = workerDirectory,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
        };

        using var process = Process.Start(startInfo);
        if (process == null)
        {
            Console.Error.WriteLine("Error: Failed to start the Python worker process.");
            return 6;
        }

        bool exited = process.WaitForExit(10000);
        if (!exited)
        {
            try
            {
                process.Kill();
            }
            catch (InvalidOperationException)
            {
                // Process already exited.
            }
            Console.Error.WriteLine("Error: Python worker timed out after 10 seconds.");
            return 7;
        }

        int exitCode = process.ExitCode;
        if (exitCode != 0)
        {
            string stderr = process.StandardError.ReadToEnd();
            Console.Error.WriteLine($"Error: Python worker exited with code {exitCode}.");
            if (!string.IsNullOrEmpty(stderr))
            {
                Console.Error.WriteLine(stderr);
            }
            return 8;
        }

        string stdout = process.StandardOutput.ReadToEnd();
        if (string.IsNullOrWhiteSpace(stdout))
        {
            Console.Error.WriteLine("Error: Python worker produced no output.");
            return 9;
        }

        try
        {
            using var doc = JsonDocument.Parse(stdout);
            var root = doc.RootElement;

            if (!root.TryGetProperty("protocol_version", out var versionProp))
            {
                Console.Error.WriteLine("Error: Invalid response: missing protocol_version.");
                return 10;
            }
            string? version = versionProp.GetString();
            if (string.IsNullOrEmpty(version) || version != ProtocolVersion)
            {
                Console.Error.WriteLine($"Error: Unsupported protocol version: {version ?? "(null)"}.");
                return 11;
            }

            if (!root.TryGetProperty("worker_identity", out var identityProp))
            {
                Console.Error.WriteLine("Error: Invalid response: missing worker_identity.");
                return 12;
            }
            string? identity = identityProp.GetString();
            if (string.IsNullOrEmpty(identity) || identity != ExpectedWorkerIdentity)
            {
                Console.Error.WriteLine($"Error: Unexpected worker identity: {identity ?? "(null)"}.");
                return 13;
            }

            if (!root.TryGetProperty("availability_status", out var statusProp))
            {
                Console.Error.WriteLine("Error: Invalid response: missing availability_status.");
                return 14;
            }
            string? status = statusProp.GetString();
            if (string.IsNullOrEmpty(status) || status != "available")
            {
                Console.Error.WriteLine($"Error: Worker not available: {status ?? "(null)"}.");
                return 15;
            }

            Console.WriteLine($"ShadowPlayer host: worker {identity} (protocol {version}) is available.");
            return 0;
        }
        catch (JsonException ex)
        {
            Console.Error.WriteLine($"Error: Invalid JSON response from worker: {ex.Message}");
            return 16;
        }
    }
}
// Signature: OpenCode
