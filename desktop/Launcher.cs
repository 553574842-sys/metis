using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher
{
    internal static string AtlasRoot, BrainRoot, PowerShell, Runtime, Bootstrap;
    internal static int Result;
    internal static bool UiCheck;

    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] private static extern bool ShowWindowAsync(IntPtr window, int command);

    [STAThread]
    private static int Main(string[] args)
    {
        bool background = Array.IndexOf(args, "--background") >= 0;
        if (args.Length == 0)
        {
            try { BackgroundServices.EnsureStarted(); }
            catch
            {
                MessageBox.Show("后台恢复程序未能启动，请检查 EXE 文件是否完整。", "Metis", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }
        bool created;
        using (var single = new Mutex(true, background ? BackgroundServices.MutexName : "Local\\CreatorAtlas.DesktopLauncher", out created))
        {
            if (!created)
            {
                if (args.Length == 0)
                    foreach (var process in Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName))
                        if (process.Id != Process.GetCurrentProcess().Id && process.MainWindowHandle != IntPtr.Zero)
                        { ShowWindowAsync(process.MainWindowHandle, 9); SetForegroundWindow(process.MainWindowHandle); break; }
                return background ? 0 : 2;
            }
            try
            {
                var assembly = Assembly.GetExecutingAssembly();
                string[] paths;
                using (var reader = new StreamReader(assembly.GetManifestResourceStream("CreatorAtlas.Paths"), Encoding.UTF8))
                    paths = reader.ReadToEnd().Trim().Split('\n');
                AtlasRoot = paths[0].Trim(); BrainRoot = paths[1].Trim(); PowerShell = paths[2].Trim();
                Runtime = Path.Combine(AtlasRoot, "runtime", "desktop-launcher");
                Directory.CreateDirectory(Runtime);
                AppDomain.CurrentDomain.AssemblyResolve += delegate(object sender, ResolveEventArgs e)
                {
                    string name = new AssemblyName(e.Name).Name;
                    if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms") return null;
                    using (var resource = assembly.GetManifestResourceStream(name))
                    using (var bytes = new MemoryStream()) { resource.CopyTo(bytes); return Assembly.Load(bytes.ToArray()); }
                };
                Bootstrap = Path.Combine(Runtime, "bootstrap-" + Process.GetCurrentProcess().Id + ".ps1");
                using (var input = assembly.GetManifestResourceStream("CreatorAtlas.Bootstrap"))
                using (var output = File.Create(Bootstrap)) input.CopyTo(output);
                if (background) return BackgroundServices.Run();
                bool check = Array.IndexOf(args, "--check") >= 0;
                bool prepare = Array.IndexOf(args, "--prepare-only") >= 0;
                if (check || prepare) return Run(check, null);
                UiCheck = Array.IndexOf(args, "--ui-check") >= 0;
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (var window = new StartupWindow()) Application.Run(window);
                return Result;
            }
            catch
            {
                if (args.Length == 0) MessageBox.Show("无法启动，请确认原项目目录仍然存在。", "Metis", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }
    }

    internal static string Quote(string value)
    {
        if (value.IndexOf('"') >= 0) throw new ArgumentException("Unsupported path");
        return "\"" + value.TrimEnd('\\') + "\"";
    }

    internal static int Run(bool check, Action<string> progress)
    {
        var info = new ProcessStartInfo(PowerShell,
            "-NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File " + Quote(Bootstrap) +
            " -AtlasRoot " + Quote(AtlasRoot) + " -BrainRoot " + Quote(BrainRoot) + (check ? " -CheckOnly" : ""));
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.WorkingDirectory = AtlasRoot;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        info.StandardOutputEncoding = Encoding.UTF8;
        info.StandardErrorEncoding = Encoding.UTF8;
        string log = Path.Combine(Runtime, "launcher-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Process.GetCurrentProcess().Id + ".log");
        using (var writer = new StreamWriter(log, true, new UTF8Encoding(false)))
        using (var process = new Process())
        {
            object gate = new object();
            bool receiving = true;
            DataReceivedEventHandler receive = delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data == null) return;
                lock (gate) { if (!receiving) return; writer.WriteLine(e.Data); writer.Flush(); }
                if (progress != null && e.Data.StartsWith("STATUS|")) progress(e.Data.Substring(7));
            };
            process.StartInfo = info;
            process.OutputDataReceived += receive;
            process.ErrorDataReceived += receive;
            process.Start();
            process.BeginOutputReadLine(); process.BeginErrorReadLine();
            // A model daemon may inherit the bootstrap's output handles. Wait
            // for the bootstrap process, without waiting for daemon pipe EOF.
            while (!process.WaitForExit(250)) { }
            lock (gate) receiving = false;
            process.CancelOutputRead(); process.CancelErrorRead();
            return process.ExitCode;
        }
    }

}

internal sealed class StartupWindow : DesktopFrame
{
    private readonly Label status;
    private readonly ChromeButton retry, logs;

    internal StartupWindow()
    {
        Text = "Metis";
        ClientSize = new Size(520, 300);
        StartPosition = FormStartPosition.CenterScreen;
        Resizable = false;
        BackColor = Color.FromArgb(247, 250, 250);
        Font = new Font("Microsoft YaHei UI", 10);
        var title = new Label { Text = "准备你的知识工作台", Font = new Font(Font.FontFamily, 16, FontStyle.Bold), ForeColor = Color.FromArgb(17, 92, 104), Location = new Point(28, 92), Size = new Size(440, 42) };
        status = new Label { Text = "正在准备本机知识服务…", Location = new Point(30, 148), Size = new Size(438, 54) };
        var note = new Label { Text = "保留已有资料与后台学习进度", ForeColor = Color.DimGray, Location = new Point(30, 238), Size = new Size(230, 30) };
        retry = new ChromeButton("重试", "refresh") { Location = new Point(390, 228), Size = new Size(96, 38), Visible = false };
        logs = new ChromeButton("查看日志", "knowledge") { Location = new Point(266, 228), Size = new Size(120, 38), Visible = false };
        retry.Click += delegate { Begin(); };
        logs.Click += delegate { Process.Start(new ProcessStartInfo("explorer.exe", Launcher.Quote(Launcher.Runtime)) { UseShellExecute = true }); };
        Controls.AddRange(new Control[] { title, status, note, retry, logs });
        HandleCreated += delegate
        {
            ClientSize = new Size(Units(520), Units(300));
            title.Bounds = new Rectangle(Units(28), Units(92), Units(440), Units(42));
            status.Bounds = new Rectangle(Units(30), Units(148), Units(438), Units(54));
            note.Bounds = new Rectangle(Units(30), Units(238), Units(230), Units(30));
            retry.Bounds = new Rectangle(Units(390), Units(228), Units(96), Units(38));
            logs.Bounds = new Rectangle(Units(266), Units(228), Units(120), Units(38));
        };
        Shown += delegate { Begin(); };
    }

    private void Begin()
    {
        retry.Visible = logs.Visible = false;
        var worker = new BackgroundWorker();
        worker.DoWork += delegate(object sender, DoWorkEventArgs e)
        {
            e.Result = Launcher.Run(false, delegate(string message)
            {
                if (!IsDisposed && IsHandleCreated)
                    BeginInvoke((Action)delegate { if (!IsDisposed) status.Text = message; });
            });
        };
        worker.RunWorkerCompleted += delegate(object sender, RunWorkerCompletedEventArgs e)
        {
            if (IsDisposed) return;
            if (e.Error == null && (int)e.Result == 0)
            {
                try
                {
                    using (var desktop = new DesktopWindow())
                    { Hide(); desktop.ShowDialog(); }
                    Close();
                }
                catch (Exception error)
                {
                    File.WriteAllText(Path.Combine(Launcher.Runtime, "desktop-error.log"), error.ToString());
                    if (Launcher.UiCheck) { Launcher.Result = 1; Close(); return; }
                    Show(); status.Text = "桌面界面未能打开，请查看日志后重试。"; retry.Visible = logs.Visible = true;
                }
            }
            else
            {
                if (Launcher.UiCheck) { Launcher.Result = 1; Close(); return; }
                status.Text = "启动未完成。请查看日志，修复后重试；已有后台任务保持运行。"; retry.Visible = logs.Visible = true;
            }
            worker.Dispose();
        };
        worker.RunWorkerAsync();
    }
}
