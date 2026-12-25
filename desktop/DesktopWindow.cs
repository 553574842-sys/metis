using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class DesktopNavigation
{
    internal static int LocalPage(string value)
    {
        Uri uri;
        if (!Uri.TryCreate(value, UriKind.Absolute, out uri) || uri.Scheme != "http" ||
            uri.Host != "127.0.0.1" || uri.UserInfo.Length != 0) return -1;
        return uri.Port == 8000 ? 0 : uri.Port == 8001 ? 1 : -1;
    }

    internal static bool WebPage(string value)
    {
        Uri uri;
        return Uri.TryCreate(value, UriKind.Absolute, out uri) && uri.UserInfo.Length == 0 &&
            (uri.Scheme == "https" || uri.Scheme == "http");
    }
}

internal sealed class DesktopWindow : DesktopFrame
{
    private readonly Panel pageHost = new Panel { Dock = DockStyle.Fill, BackColor = Color.White };
    private readonly FlowLayoutPanel tabstrip = new FlowLayoutPanel { Dock = DockStyle.Fill, WrapContents = false, AutoScroll = true, BackColor = Color.White };
    private readonly List<ChromeButton> tabButtons = new List<ChromeButton>();
    private readonly List<WebView2> views = new List<WebView2>();
    private readonly Label status = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft, AutoEllipsis = true, ForeColor = Color.FromArgb(88, 94, 99) };
    private readonly ChromeButton back = new ChromeButton("后退", "back") { IconOnly = true }, forward = new ChromeButton("前进", "forward") { IconOnly = true };
    private readonly ChromeButton closePage = new ChromeButton("关闭当前作品页", "close") { IconOnly = true };
    private readonly ToolTip tips = new ToolTip();
    private int selectedIndex;
    private CoreWebView2Environment environment;
    private bool closing;
    private string brainUrl;
    private readonly JavaScriptSerializer json = new JavaScriptSerializer();

    internal DesktopWindow()
    {
        Text = "Metis";
        Font = new Font("Microsoft YaHei UI", 9);
        ClientSize = new Size(1380, 900);
        MinimumSize = new Size(1000, 680);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.White;
        Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        var toolbar = new Panel { Dock = DockStyle.Top, Height = Units(44), Padding = new Padding(Units(14), Units(6), Units(14), Units(6)), BackColor = Color.White };
        var actions = new FlowLayoutPanel { Dock = DockStyle.Right, Width = Units(224), WrapContents = false, BackColor = Color.White };
        var refresh = new ChromeButton("刷新", "refresh") { IconOnly = true };
        var learning = new ChromeButton("学习进度", "learning") { IconOnly = true };
        var inbox = new ChromeButton("学习收件箱", "inbox") { IconOnly = true };
        back.Click += delegate { var view = Current(); if (view != null && view.CanGoBack) view.GoBack(); };
        forward.Click += delegate { var view = Current(); if (view != null && view.CanGoForward) view.GoForward(); };
        refresh.Click += delegate { var view = Current(); if (view != null && view.CoreWebView2 != null) view.Reload(); };
        learning.Click += delegate { NavigateLocal("http://127.0.0.1:8000/learning"); };
        inbox.Click += delegate { NavigateLocal("http://127.0.0.1:8000/inbox"); };
        closePage.Click += delegate { ClosePage(); };
        foreach (var button in new[] { back, forward, refresh, learning, inbox, closePage })
        {
            button.Size = new Size(Units(button.IconOnly ? 34 : button == inbox ? 122 : 108), Units(32));
            button.Margin = new Padding(Units(1), 0, Units(1), 0);
            actions.Controls.Add(button); tips.SetToolTip(button, button.AccessibleName);
        }
        toolbar.Controls.Add(tabstrip); toolbar.Controls.Add(actions);
        var footer = new Panel { Dock = DockStyle.Bottom, Height = Units(28), Padding = new Padding(Units(18), 0, Units(18), 0), BackColor = Color.FromArgb(247, 248, 249) };
        var note = new Label { Dock = DockStyle.Right, Width = Units(255), Text = "关闭窗口后，后台学习继续运行", TextAlign = ContentAlignment.MiddleRight, ForeColor = Color.FromArgb(88, 94, 99) };
        footer.Controls.Add(status); footer.Controls.Add(note);
        EnableFramePointer(footer, false); EnableFramePointer(status, false); EnableFramePointer(note, false);
        Controls.Add(pageHost); Controls.Add(toolbar); Controls.Add(footer);
        pageHost.BringToFront(); Titlebar.SendToBack();
        AddTab("知识工作台"); AddTab("神经元脑图");
        SelectTab(0);
        HandleCreated += delegate
        {
            toolbar.Height = Units(44); toolbar.Padding = new Padding(Units(14), Units(6), Units(14), Units(6)); actions.Width = Units(224);
            foreach (var button in new[] { back, forward, refresh, learning, inbox, closePage })
            { button.Size = new Size(Units(button.IconOnly ? 34 : button == inbox ? 122 : 108), Units(32)); button.Margin = new Padding(Units(1), 0, Units(1), 0); }
            foreach (var button in tabButtons) { button.Size = new Size(Units(168), Units(32)); button.Margin = new Padding(0, 0, Units(6), 0); }
            footer.Height = Units(28); footer.Padding = new Padding(Units(18), 0, Units(18), 0); note.Width = Units(255);
            var work = Screen.FromHandle(Handle).WorkingArea;
            MinimumSize = new Size(Math.Min(Units(1000), work.Width), Math.Min(Units(680), work.Height));
            ClientSize = new Size(Math.Min(Units(1380), work.Width - Units(64)), Math.Min(Units(900), work.Height - Units(64)));
        };
        Shown += async delegate { await Initialize(); };
        FormClosing += delegate { closing = true; };
        FormClosed += delegate { foreach (var view in views) view.Dispose(); tips.Dispose(); };
    }

    private WebView2 AddTab(string label)
    {
        var view = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Color.White, Visible = views.Count == 0 };
        var button = new ChromeButton(label, views.Count == 1 ? "brain" : "knowledge")
        { Size = new Size(Units(168), Units(32)), Margin = new Padding(0, 0, Units(6), 0), AccessibleRole = AccessibleRole.PageTab };
        button.Click += delegate { SelectTab(tabButtons.IndexOf(button)); };
        tips.SetToolTip(button, label);
        views.Add(view); tabButtons.Add(button); pageHost.Controls.Add(view); tabstrip.Controls.Add(button);
        return view;
    }

    private WebView2 Current() { return selectedIndex < 0 || selectedIndex >= views.Count ? null : views[selectedIndex]; }

    private void SelectTab(int index)
    {
        if (index < 0 || index >= views.Count) return;
        selectedIndex = index;
        for (int i = 0; i < views.Count; i++)
        { views[i].Visible = i == index; tabButtons[i].Selected = i == index; tabButtons[i].Invalidate(); }
        views[index].BringToFront(); tabstrip.ScrollControlIntoView(tabButtons[index]); UpdateNavigation();
    }

    private void ClosePage()
    {
        if (selectedIndex < 2) return;
        int index = selectedIndex;
        var view = views[index]; var button = tabButtons[index];
        views.RemoveAt(index); tabButtons.RemoveAt(index); pageHost.Controls.Remove(view); tabstrip.Controls.Remove(button);
        view.Dispose(); button.Dispose(); SelectTab(Math.Min(index, views.Count - 1));
    }

    private void UpdateNavigation()
    {
        var view = Current();
        back.Enabled = view != null && view.CanGoBack;
        forward.Enabled = view != null && view.CanGoForward;
        closePage.Enabled = selectedIndex >= 2;
    }

    private async Task Initialize()
    {
        try
        {
            status.Text = "正在打开桌面界面…";
            string loaderPath = Path.Combine(Launcher.Runtime, "webview2-1.0.4258.31");
            Directory.CreateDirectory(loaderPath);
            string loader = Path.Combine(loaderPath, "WebView2Loader.dll");
            using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("CreatorAtlas.WebView2Loader"))
            using (var bytes = new MemoryStream())
            {
                input.CopyTo(bytes); byte[] embedded = bytes.ToArray();
                if (!File.Exists(loader) || !Equal(File.ReadAllBytes(loader), embedded)) File.WriteAllBytes(loader, embedded);
            }
            CoreWebView2Environment.SetLoaderDllFolderPath(loaderPath);
            environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Launcher.Runtime, "webview-profile"));
            if (closing) return;
            var ready = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(Path.Combine(Launcher.Runtime, "last-check.json")));
            brainUrl = (string)ready["brain_url"];
            if (DesktopNavigation.LocalPage(brainUrl) != 1) throw new InvalidDataException("Invalid brain address");
            await Configure(views[0], 0); await Configure(views[1], 1);
            if (closing) return;
            views[0].CoreWebView2.Navigate("http://127.0.0.1:8000/learning");
            views[1].CoreWebView2.Navigate(brainUrl);
            status.Text = "桌面界面已就绪";
            if (Launcher.UiCheck) await VerifyUi();
        }
        catch (Exception error)
        {
            if (closing) return;
            File.WriteAllText(Path.Combine(Launcher.Runtime, "desktop-error.log"), error.ToString());
            status.Text = "界面打开失败。请确认已安装 Microsoft Edge WebView2 Runtime，然后重新打开程序。";
            if (Launcher.UiCheck) { Launcher.Result = 1; Close(); }
            else MessageBox.Show(this, "桌面界面打开失败，详细记录保存在 runtime\\desktop-launcher\\desktop-error.log。\n请确认 WebView2 Runtime 可用，再重新打开程序。", Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private static bool Equal(byte[] left, byte[] right)
    {
        if (left.Length != right.Length) return false;
        for (int i = 0; i < left.Length; i++) if (left[i] != right[i]) return false;
        return true;
    }

    private async Task Configure(WebView2 view, int localPage)
    {
        await view.EnsureCoreWebView2Async(environment);
        if (closing) return;
        var core = view.CoreWebView2;
        core.Settings.AreHostObjectsAllowed = false;
        core.Settings.IsWebMessageEnabled = false;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.IsBuiltInErrorPageEnabled = false;
        core.NavigationStarting += delegate(object sender, CoreWebView2NavigationStartingEventArgs e)
        {
            if (e.Uri == "about:blank") return;
            int target = DesktopNavigation.LocalPage(e.Uri);
            if (localPage >= 0 && target != localPage)
            {
                e.Cancel = true;
                if (target >= 0) NavigateLocal(e.Uri);
                else if (DesktopNavigation.WebPage(e.Uri)) OpenExternal(e.Uri);
                else status.Text = "此链接需要专用应用，请复制链接后自行打开。";
            }
            else if (localPage < 0 && target >= 0) { e.Cancel = true; NavigateLocal(e.Uri); }
            else if (!DesktopNavigation.WebPage(e.Uri)) { e.Cancel = true; status.Text = "此链接需要专用应用，请复制链接后自行打开。"; }
        };
        core.NewWindowRequested += delegate(object sender, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
            if (DesktopNavigation.LocalPage(e.Uri) >= 0) NavigateLocal(e.Uri);
            else if (DesktopNavigation.WebPage(e.Uri)) OpenExternal(e.Uri);
            else status.Text = "此链接需要专用应用，请复制链接后自行打开。";
        };
        core.NavigationCompleted += delegate(object sender, CoreWebView2NavigationCompletedEventArgs e)
        {
            if (closing) return;
            status.Text = e.IsSuccess ? "桌面界面已就绪" : "页面加载失败，请点击刷新；后台任务保持运行。";
            UpdateNavigation();
        };
        core.HistoryChanged += delegate { UpdateNavigation(); };
        core.PermissionRequested += delegate(object sender, CoreWebView2PermissionRequestedEventArgs e) { e.State = CoreWebView2PermissionState.Deny; };
        core.LaunchingExternalUriScheme += delegate(object sender, CoreWebView2LaunchingExternalUriSchemeEventArgs e)
        { e.Cancel = true; status.Text = "此链接需要专用应用，请复制链接后自行打开。"; };
        core.ProcessFailed += delegate { if (!closing) status.Text = "界面进程已中断，请刷新页面或重新打开程序；后台学习继续运行。"; };
        core.DownloadStarting += delegate(object sender, CoreWebView2DownloadStartingEventArgs e)
        {
            // Keep ordinary file exports in the desktop application using a native save dialog.
            e.Handled = true;
            using (var dialog = new SaveFileDialog { FileName = Path.GetFileName(e.ResultFilePath), OverwritePrompt = true })
            {
                if (dialog.ShowDialog(this) == DialogResult.OK) e.ResultFilePath = dialog.FileName;
                else e.Cancel = true;
            }
        };
    }

    private void NavigateLocal(string url)
    {
        int index = DesktopNavigation.LocalPage(url);
        if (index < 0 || views[index].CoreWebView2 == null) return;
        SelectTab(index);
        views[index].CoreWebView2.Navigate(url);
    }

    private async void OpenExternal(string url)
    {
        if (closing || !DesktopNavigation.WebPage(url)) return;
        var view = AddTab("原作品 / 外部页面");
        SelectTab(views.Count - 1);
        try { await Configure(view, -1); if (!closing && !view.IsDisposed) view.CoreWebView2.Navigate(url); }
        catch { if (!closing) status.Text = "外部页面打开失败，请关闭此作品页后重试。"; }
    }

    // Read-only UI acceptance mode: no collection, model calls or knowledge mutations.
    private async Task VerifyUi()
    {
        var passed = new List<string>();
        if (DesktopNavigation.LocalPage("http://127.0.0.1:8000/knowledge") != 0 ||
            DesktopNavigation.LocalPage("http://127.0.0.1:8001/panel/") != 1 ||
            DesktopNavigation.LocalPage("http://127.0.0.1:9000/") != -1 ||
            DesktopNavigation.LocalPage("http://127.0.0.1.evil.invalid:8000/") != -1 ||
            DesktopNavigation.LocalPage("http://user@127.0.0.1:8000/") != -1 ||
            DesktopNavigation.WebPage("file:///C:/Windows/win.ini") || DesktopNavigation.WebPage("javascript:alert(1)"))
            throw new InvalidOperationException("Navigation isolation check failed");
        passed.Add("local origin and external scheme isolation");
        await WaitFor(views[0], "location.pathname === '/learning' && document.querySelector('.learning-tasks') !== null");
        passed.Add("desktop opens directly on the task queue");
        NavigateLocal("http://127.0.0.1:8000/knowledge");
        await WaitFor(views[0], "document.body.innerText.includes('AI 知识中心') && document.querySelector('.sidebar') !== null");
        passed.Add("knowledge page and local passwordless session");
        await CapturePage(views[0], "desktop-native-knowledge.png");
        await WaitFor(views[0], "document.querySelector('a[href^=\"http://127.0.0.1:8001/panel\"]') !== null");
        await views[0].CoreWebView2.ExecuteScriptAsync("document.querySelector('a[href^=\"http://127.0.0.1:8001/panel\"]').click()");
        var routeDeadline = DateTime.UtcNow.AddSeconds(10);
        while (selectedIndex != 1 && DateTime.UtcNow < routeDeadline) await Task.Delay(100);
        if (selectedIndex != 1 || views.Count != 2) throw new InvalidOperationException("Brain source link escaped the desktop tabs");
        passed.Add("actual brain hyperlink routes into the existing desktop tab");
        NavigateLocal("http://127.0.0.1:8000/learning");
        await WaitFor(views[0], "location.pathname === '/learning' && document.body.innerText.includes('学习进度') && !document.body.innerText.includes('页面不存在')");
        passed.Add("learning progress navigation");
        NavigateLocal("http://127.0.0.1:8000/inbox");
        await WaitFor(views[0], "location.pathname === '/inbox' && document.querySelector('textarea') !== null && document.body.innerText.includes('发送并开始学习')");
        passed.Add("inbox form inside desktop");
        await CapturePage(views[0], "desktop-native-inbox.png");
        SelectTab(1);
        await WaitFor(views[1], "location.pathname.startsWith('/panel') && document.querySelector('canvas') !== null && document.body.innerText.length > 50");
        bool webgl = (await views[1].CoreWebView2.ExecuteScriptAsync("Boolean(document.createElement('canvas').getContext('webgl2'))")) == "true";
        if (!webgl) throw new InvalidOperationException("WebGL2 unavailable");
        passed.Add("latest brain page canvas and WebGL2");
        await Task.Delay(2000);
        await CapturePage(views[1], "desktop-native-brain.png");
        NavigateLocal("http://127.0.0.1:8000/knowledge");
        if (selectedIndex != 0 || views.Count != 2) throw new InvalidOperationException("Internal navigation created an extra window");
        passed.Add("brain and knowledge stay in two application tabs");
        AddTab("作品页验收"); SelectTab(2);
        closePage.InvokeAction();
        if (views.Count != 2 || selectedIndex != 1) throw new InvalidOperationException("Custom work tab close failed");
        SelectTab(0);
        passed.Add("custom work tab closes without closing either project");
        if (FormBorderStyle != FormBorderStyle.None || HasSystemChrome(this)) throw new InvalidOperationException("System chrome is still visible");
        if (pageHost.Top < Titlebar.Bottom + Units(44) || pageHost.Bottom > ClientSize.Height - Units(28))
            throw new InvalidOperationException("Desktop content overlaps the custom chrome");
        if (ResizeHit(new Point(1, 1)) != 13 || ResizeHit(new Point(Width - 1, Height - 1)) != 17 || ResizeHit(new Point(Width / 2, Height / 2)) != 1)
            throw new InvalidOperationException("Custom resize hit regions failed");
        passed.Add("self-painted caption navigation tabs and resize hit regions");
        Rectangle original = Bounds;
        MaximizeControl.InvokeAction(); await Task.Delay(200);
        if (WindowState != FormWindowState.Maximized || !Screen.FromHandle(Handle).WorkingArea.Contains(Bounds)) throw new InvalidOperationException("Custom maximize exceeds the work area");
        MaximizeControl.InvokeAction(); await Task.Delay(200);
        if (WindowState != FormWindowState.Normal || Bounds != original) throw new InvalidOperationException("Custom restore lost the original window bounds: before=" + original + "; after=" + Bounds + "; restore=" + RestoreBounds + "; minimum=" + MinimumSize + "; dpi=" + DeviceDpi);
        MinimizeControl.InvokeAction(); await Task.Delay(200);
        if (WindowState != FormWindowState.Minimized) throw new InvalidOperationException("Custom minimize button failed");
        WindowState = FormWindowState.Normal;
        if (Bounds != original) throw new InvalidOperationException("Minimize and restore changed the window bounds");
        passed.Add("custom minimize maximize and restore actions");
        File.WriteAllText(Path.Combine(Launcher.AtlasRoot, "docs", "desktop-native-verification.json"), json.Serialize(new
        {
            checked_at = DateTime.UtcNow.ToString("o"), passed = passed, runtime = environment.BrowserVersionString,
            desktop_window = true, custom_chrome = true, ui_check_enqueues_jobs = false,
            screenshots = new[] { "desktop-native-knowledge.png", "desktop-native-inbox.png", "desktop-native-brain.png" }
        }));
        CloseControl.InvokeAction();
    }

    private static bool HasSystemChrome(Control control)
    {
        if (control is ToolStrip || control is TabControl || control is Button) return true;
        foreach (Control child in control.Controls) if (HasSystemChrome(child)) return true;
        return false;
    }

    protected override bool ProcessCmdKey(ref Message message, Keys keys)
    {
        if (keys == (Keys.Control | Keys.PageDown)) { SelectTab((selectedIndex + 1) % views.Count); return true; }
        if (keys == (Keys.Control | Keys.PageUp)) { SelectTab((selectedIndex + views.Count - 1) % views.Count); return true; }
        if (keys == (Keys.Control | Keys.W) && selectedIndex >= 2) { ClosePage(); return true; }
        return base.ProcessCmdKey(ref message, keys);
    }

    private static async Task WaitFor(WebView2 view, string condition)
    {
        var until = DateTime.UtcNow.AddSeconds(60);
        while (DateTime.UtcNow < until)
        {
            try { if (await view.CoreWebView2.ExecuteScriptAsync("Boolean(" + condition + ")") == "true") return; }
            catch (InvalidOperationException) { }
            await Task.Delay(300);
        }
        throw new TimeoutException("Desktop page acceptance timed out");
    }

    private static async Task CapturePage(WebView2 view, string name)
    {
        using (var file = File.Create(Path.Combine(Launcher.AtlasRoot, "docs", name)))
            await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, file);
    }
}
