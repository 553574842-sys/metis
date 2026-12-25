using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Reflection;
using System.Threading;
using System.Web.Script.Serialization;

internal static class BackgroundServices
{
    internal const string MutexName = "Local\\CreatorAtlas.BackgroundServices";

    internal static void EnsureStarted()
    {
        Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, "--background")
        { UseShellExecute = false, CreateNoWindow = true });
    }

    private static Dictionary<string, object> Read(string url, int timeout)
    {
        var request = (HttpWebRequest)WebRequest.Create(url);
        request.Proxy = null;
        request.Timeout = request.ReadWriteTimeout = timeout;
        using (var response = request.GetResponse())
        using (var reader = new StreamReader(response.GetResponseStream()))
            return new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(reader.ReadToEnd());
    }

    internal static bool Ready()
    {
        try
        {
            var atlas = Read("http://127.0.0.1:8000/health/live", 3000);
            if (!atlas.ContainsKey("status") || (string)atlas["status"] != "alive") return false;
            var brain = Read("http://127.0.0.1:8001/health", 12000);
            return brain.ContainsKey("registry") && (string)brain["registry"] == "ready" &&
                brain.ContainsKey("model_server") && (string)brain["model_server"] == "reachable" &&
                brain.ContainsKey("neo4j") && (string)brain["neo4j"] == "ready" && BridgeReady() && ReflectionReady(atlas);
        }
        catch { return false; }
    }

    private static bool ReflectionReady(Dictionary<string, object> atlas)
    {
        if (!atlas.ContainsKey("reflection_model")) return true;
        string expected = Convert.ToString(atlas["reflection_model"]);
        if (String.IsNullOrEmpty(expected)) return true;
        var models = Read("http://127.0.0.1:1234/v1/models", 3000);
        if (!models.ContainsKey("data")) return false;
        var entries = models["data"] as System.Collections.IEnumerable;
        if (entries == null) return false;
        foreach (object entry in entries)
        {
            var model = entry as Dictionary<string, object>;
            if (model != null && model.ContainsKey("id") && Convert.ToString(model["id"]) == expected) return true;
        }
        return false;
    }

    private static bool BridgeReady()
    {
        string config = Path.Combine(Launcher.AtlasRoot, "runtime", "feishu-bridge.json");
        if (!File.Exists(config)) return true;
        var json = new JavaScriptSerializer();
        var settings = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(config));
        if (!settings.ContainsKey("enabled") || !Convert.ToBoolean(settings["enabled"])) return true;
        string path = Path.Combine(Launcher.AtlasRoot, "runtime", "feishu-bridge-status.json");
        if (!File.Exists(path)) return false;
        var state = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(path));
        DateTime seen;
        if (!state.ContainsKey("seen_at") || !DateTime.TryParse(Convert.ToString(state["seen_at"]), out seen) ||
            (DateTime.UtcNow - seen.ToUniversalTime()).TotalSeconds > 120 || !state.ContainsKey("pid")) return false;
        using (var process = Process.GetProcessById(Convert.ToInt32(state["pid"]))) return !process.HasExited;
    }

    private static void Heartbeat(string state, int failures, DateTime retryAfter)
    {
        try
        {
            var data = new Dictionary<string, object> {
                { "pid", Process.GetCurrentProcess().Id }, { "seen_at", DateTime.UtcNow.ToString("o") },
                { "state", state }, { "consecutive_failures", failures },
                { "next_retry_at", retryAfter.ToString("o") }
            };
            File.WriteAllText(Path.Combine(Launcher.Runtime, "background-status.json"),
                new JavaScriptSerializer().Serialize(data));
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    internal static int Run()
    {
        int failures = 0;
        DateTime retryAfter = DateTime.MinValue;
        while (true)
        {
            bool ready = Ready();
            if (!ready && DateTime.UtcNow >= retryAfter)
            {
                Heartbeat("recovering", failures, retryAfter);
                int result;
                try { result = Launcher.Run(false, null); }
                catch { result = 1; }
                ready = result == 0 && Ready();
                failures = ready ? 0 : failures + 1;
                retryAfter = DateTime.UtcNow.AddSeconds(ready ? 30 : Math.Min(failures, 5) * 60);
            }
            if (ready) failures = 0;
            Heartbeat(ready ? "ready" : "waiting", failures, retryAfter);
            Thread.Sleep(30000);
        }
    }
}
