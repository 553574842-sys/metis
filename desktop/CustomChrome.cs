using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Windows.Forms;

// The visible desktop controls are painted here; no system caption, toolbar or tabs.
internal sealed class ChromeButton : Control
{
    internal string Glyph = "";
    internal bool Dark, Selected;
    private bool hovered, pressed;

    internal ChromeButton(string name, string glyph)
    {
        Text = name; AccessibleName = name; AccessibleRole = AccessibleRole.PushButton;
        Glyph = glyph; TabStop = true; Cursor = Cursors.Hand;
        Font = new Font("Microsoft YaHei UI", 9.5f);
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint |
            ControlStyles.OptimizedDoubleBuffer | ControlStyles.Selectable | ControlStyles.ResizeRedraw, true);
    }

    internal bool IconOnly;
    internal void InvokeAction() { if (Enabled) OnClick(EventArgs.Empty); }
    protected override AccessibleObject CreateAccessibilityInstance() { return new ChromeAccessibility(this); }
    private sealed class ChromeAccessibility : ControlAccessibleObject
    {
        private readonly ChromeButton button;
        internal ChromeAccessibility(ChromeButton owner) : base(owner) { button = owner; }
        public override string DefaultAction { get { return "按下"; } }
        public override void DoDefaultAction() { button.InvokeAction(); }
        public override AccessibleStates State { get { return base.State | (button.Selected ? AccessibleStates.Selected : AccessibleStates.None) | (button.pressed ? AccessibleStates.Pressed : AccessibleStates.None); } }
    }
    protected override void OnMouseEnter(EventArgs e) { hovered = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hovered = pressed = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) { if (e.Button == MouseButtons.Left) { Focus(); pressed = true; Invalidate(); } base.OnMouseDown(e); }
    protected override void OnMouseUp(MouseEventArgs e) { pressed = false; Invalidate(); base.OnMouseUp(e); }
    protected override void OnGotFocus(EventArgs e) { Invalidate(); base.OnGotFocus(e); }
    protected override void OnLostFocus(EventArgs e) { pressed = false; Invalidate(); base.OnLostFocus(e); }
    protected override void OnEnabledChanged(EventArgs e) { Invalidate(); base.OnEnabledChanged(e); }
    protected override bool IsInputKey(Keys key) { return key == Keys.Space || key == Keys.Enter || base.IsInputKey(key); }
    protected override void OnKeyDown(KeyEventArgs e)
    { if (e.KeyCode == Keys.Enter) { InvokeAction(); e.Handled = true; } else if (e.KeyCode == Keys.Space) { pressed = true; Invalidate(); e.Handled = true; } base.OnKeyDown(e); }
    protected override void OnKeyUp(KeyEventArgs e)
    { if (e.KeyCode == Keys.Space) { pressed = false; InvokeAction(); Invalidate(); e.Handled = true; } base.OnKeyUp(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        if (Width < 4 || Height < 4) return;
        float scale = e.Graphics.DpiX / 96f;
        Color ink = Dark ? Color.FromArgb(55, 57, 61) : Color.FromArgb(55, 57, 61);
        Color surface = Dark ? Color.FromArgb(247, 248, 249) : Color.White;
        if (Selected) { surface = Color.FromArgb(230, 242, 244); ink = Color.FromArgb(0, 100, 112); }
        if (Enabled && hovered) surface = Dark ? Color.FromArgb(230, 233, 235) : Color.FromArgb(241, 243, 244);
        if (Enabled && hovered && Glyph == "closeWindow") { surface = Color.FromArgb(175, 49, 59); ink = Color.White; }
        if (pressed) surface = Dark ? Color.FromArgb(218, 225, 228) : Color.FromArgb(216, 234, 237);
        if (!Enabled) ink = Dark ? Color.FromArgb(145, 151, 155) : Color.FromArgb(156, 171, 176);
        e.Graphics.Clear(Dark ? Color.FromArgb(247, 248, 249) : Color.White);
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        var bounds = new RectangleF(scale, scale, Width - scale * 2, Height - scale * 2);
        using (var path = Round(bounds, 6 * scale))
        using (var fill = new SolidBrush(surface)) e.Graphics.FillPath(fill, path);
        float icon = 16 * scale;
        float x = IconOnly ? (Width - icon) / 2 : 14 * scale;
        float y = (Height - icon) / 2;
        var saved = e.Graphics.Save();
        e.Graphics.TranslateTransform(x, y); e.Graphics.ScaleTransform(scale, scale);
        using (var pen = new Pen(ink, 1.45f) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round }) DrawGlyph(e.Graphics, pen, Glyph);
        e.Graphics.Restore(saved);
        if (!IconOnly)
            TextRenderer.DrawText(e.Graphics, Text, Font, new Rectangle((int)(38 * scale), 0, Math.Max(0, Width - (int)(46 * scale)), Height), ink,
                TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
        if (Selected) using (var pen = new Pen(Color.FromArgb(0, 110, 122), 2 * scale)) e.Graphics.DrawLine(pen, 14 * scale, Height - 2 * scale, Width - 14 * scale, Height - 2 * scale);
        if (Focused && ShowFocusCues)
            using (var path = Round(new RectangleF(3 * scale, 3 * scale, Width - 6 * scale, Height - 6 * scale), 5 * scale))
            using (var pen = new Pen(Dark ? Color.FromArgb(0, 110, 122) : Color.FromArgb(0, 110, 122), scale)) e.Graphics.DrawPath(pen, path);
    }

    private static GraphicsPath Round(RectangleF rectangle, float radius)
    {
        var path = new GraphicsPath(); float diameter = Math.Min(radius * 2, Math.Min(rectangle.Width, rectangle.Height));
        path.AddArc(rectangle.X, rectangle.Y, diameter, diameter, 180, 90);
        path.AddArc(rectangle.Right - diameter, rectangle.Y, diameter, diameter, 270, 90);
        path.AddArc(rectangle.Right - diameter, rectangle.Bottom - diameter, diameter, diameter, 0, 90);
        path.AddArc(rectangle.X, rectangle.Bottom - diameter, diameter, diameter, 90, 90); path.CloseFigure(); return path;
    }

    private static void DrawGlyph(Graphics g, Pen pen, string glyph)
    {
        switch (glyph)
        {
            case "closeWindow": case "close": g.DrawLine(pen, 4, 4, 12, 12); g.DrawLine(pen, 12, 4, 4, 12); break;
            case "minimize": g.DrawLine(pen, 3, 9, 13, 9); break;
            case "maximize": g.DrawRectangle(pen, 3, 3, 10, 10); break;
            case "restore": g.DrawLines(pen, new[] { new Point(6, 3), new Point(13, 3), new Point(13, 10) }); g.DrawRectangle(pen, 3, 6, 7, 7); break;
            case "back": g.DrawLines(pen, new[] { new Point(9, 3), new Point(4, 8), new Point(9, 13) }); break;
            case "forward": g.DrawLines(pen, new[] { new Point(7, 3), new Point(12, 8), new Point(7, 13) }); break;
            case "refresh": g.DrawArc(pen, 3, 3, 10, 10, 35, 285); g.DrawLines(pen, new[] { new Point(10, 3), new Point(13, 3), new Point(13, 0) }); break;
            case "inbox": g.DrawLines(pen, new[] { new Point(2, 8), new Point(4, 3), new Point(12, 3), new Point(14, 8), new Point(14, 13), new Point(2, 13), new Point(2, 8), new Point(6, 8), new Point(7, 10), new Point(9, 10), new Point(10, 8), new Point(14, 8) }); break;
            case "learning": g.DrawLine(pen, 3, 12, 3, 8); g.DrawLine(pen, 8, 12, 8, 4); g.DrawLine(pen, 13, 12, 13, 1); break;
            case "brain": g.DrawLines(pen, new[] { new Point(3, 5), new Point(8, 2), new Point(13, 6), new Point(11, 13), new Point(4, 12), new Point(3, 5), new Point(11, 13), new Point(8, 2) }); g.DrawLine(pen, 4, 12, 13, 6); break;
            default: g.DrawRectangle(pen, 2, 2, 12, 12); g.DrawLine(pen, 6, 2, 6, 14); g.DrawLine(pen, 6, 6, 14, 6); break;
        }
    }
}

internal class DesktopFrame : Form
{
    internal readonly Panel Titlebar = new Panel { Dock = DockStyle.Top, Height = 64, BackColor = Color.FromArgb(247, 248, 249) };
    internal readonly ChromeButton MinimizeControl = new ChromeButton("最小化窗口", "minimize") { Dark = true, IconOnly = true };
    internal readonly ChromeButton MaximizeControl = new ChromeButton("最大化窗口", "maximize") { Dark = true, IconOnly = true };
    internal readonly ChromeButton CloseControl = new ChromeButton("关闭窗口", "closeWindow") { Dark = true, IconOnly = true };
    private readonly Label brand, name;
    private readonly ToolTip tips = new ToolTip();
    private Rectangle normalBounds;
    private FormWindowState previousState = FormWindowState.Normal;
    private float uiScale = 1;
    internal bool Resizable = true;

    public new FormWindowState WindowState
    {
        get { return base.WindowState; }
        set
        {
            bool restore = base.WindowState != FormWindowState.Normal && value == FormWindowState.Normal;
            Rectangle target = normalBounds;
            if (base.WindowState == FormWindowState.Normal) normalBounds = Bounds;
            base.WindowState = value;
            // Apply after WinForms has finished its own frame-size compensation.
            if (restore && !target.IsEmpty) { Bounds = target; normalBounds = target; }
        }
    }

    internal int Units(int value) { return (int)Math.Round(value * uiScale); }

    internal DesktopFrame()
    {
        FormBorderStyle = FormBorderStyle.None;
        AutoScaleMode = AutoScaleMode.None;
        DoubleBuffered = true;
        Padding = new Padding(1);
        BackColor = Color.FromArgb(217, 228, 231);
        brand = new Label { Text = "⌘", AutoSize = false, ForeColor = Color.FromArgb(0, 110, 122), BackColor = Titlebar.BackColor, TextAlign = ContentAlignment.MiddleCenter, Font = new Font("Segoe UI Symbol", 21) };
        name = new Label { Text = "Metis", ForeColor = Color.FromArgb(42, 45, 49), BackColor = Titlebar.BackColor, Font = new Font("Microsoft YaHei UI", 10.5f, FontStyle.Bold), TextAlign = ContentAlignment.MiddleLeft };
        Titlebar.Controls.AddRange(new Control[] { brand, name, MinimizeControl, MaximizeControl, CloseControl });
        Controls.Add(Titlebar);
        MinimizeControl.Click += delegate { WindowState = FormWindowState.Minimized; };
        MaximizeControl.Click += delegate { ToggleMaximize(); };
        CloseControl.Click += delegate { Close(); };
        foreach (var button in new[] { MinimizeControl, MaximizeControl, CloseControl }) tips.SetToolTip(button, button.AccessibleName);
        foreach (var control in new Control[] { Titlebar, brand, name }) EnableFramePointer(control, true);
        Titlebar.Resize += delegate { LayoutTitlebar(); };
        Resize += delegate
        {
            if (WindowState == FormWindowState.Normal && previousState == FormWindowState.Normal) normalBounds = Bounds;
            previousState = WindowState;
            MaximizeControl.Glyph = WindowState == FormWindowState.Maximized ? "restore" : "maximize";
            MaximizeControl.AccessibleName = WindowState == FormWindowState.Maximized ? "还原窗口" : "最大化窗口";
            tips.SetToolTip(MaximizeControl, MaximizeControl.AccessibleName);
            MaximizeControl.Invalidate();
        };
        Move += delegate { if (WindowState == FormWindowState.Normal && previousState == FormWindowState.Normal) normalBounds = Bounds; };
    }

    internal void EnableFramePointer(Control control, bool draggable)
    {
        control.MouseMove += delegate(object sender, MouseEventArgs e)
        {
            int hit = ResizeHit(PointToClient(control.PointToScreen(e.Location)));
            control.Cursor = hit == 13 || hit == 17 ? Cursors.SizeNWSE : hit == 14 || hit == 16 ? Cursors.SizeNESW :
                hit == 10 || hit == 11 ? Cursors.SizeWE : hit == 12 || hit == 15 ? Cursors.SizeNS : Cursors.Default;
        };
        control.MouseDown += delegate(object sender, MouseEventArgs e)
        {
            if (e.Button != MouseButtons.Left || e.Clicks > 1) return;
            int hit = ResizeHit(PointToClient(control.PointToScreen(e.Location)));
            if (hit == 1 && !draggable) return;
            ReleaseCapture(); SendMessage(Handle, 0xA1, (IntPtr)(hit == 1 ? 2 : hit), IntPtr.Zero);
        };
        if (draggable) control.DoubleClick += delegate { ToggleMaximize(); };
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        // On .NET Framework DeviceDpi can remain 96 while GDI renders at 144.
        // Use the same DPI as the painter so labels and hit targets share units.
        using (var graphics = CreateGraphics()) uiScale = graphics.DpiX / 96f;
        base.OnHandleCreated(e); LayoutTitlebar();
    }
    private void LayoutTitlebar()
    {
        if (MinimizeControl == null || MaximizeControl == null || CloseControl == null || name == null) return;
        Titlebar.Height = Units(46);
        brand.Bounds = new Rectangle(Units(18), 0, Units(32), Titlebar.Height);
        name.Bounds = new Rectangle(Units(62), 0, Math.Max(0, Titlebar.Width - Units(220)), Titlebar.Height);
        int size = Units(38), top = (Titlebar.Height - size) / 2;
        CloseControl.Bounds = new Rectangle(Titlebar.Width - Units(48), top, size, size);
        MaximizeControl.Bounds = new Rectangle(Titlebar.Width - Units(90), top, size, size);
        MinimizeControl.Bounds = new Rectangle(Titlebar.Width - Units(132), top, size, size);
        MaximizeControl.Visible = Resizable;
    }

    internal void ToggleMaximize()
    { if (Resizable) WindowState = WindowState == FormWindowState.Maximized ? FormWindowState.Normal : FormWindowState.Maximized; }

    protected override CreateParams CreateParams
    {
        get { var parameters = base.CreateParams; parameters.Style |= 0x20000 | 0x10000 | 0x80000 | 0x40000; return parameters; }
    }

    protected override void SetClientSizeCore(int width, int height)
    {
        // NCCALCSIZE makes the full window client space. Avoid WinForms adding
        // the hidden sizing frame again when caching or restoring client bounds.
        if (FormBorderStyle == FormBorderStyle.None) SetBoundsCore(Left, Top, width, height, BoundsSpecified.Size);
        else base.SetClientSizeCore(width, height);
    }

    internal int ResizeHit(Point point)
    {
        if (!Resizable || WindowState != FormWindowState.Normal) return 1;
        int edge = Units(7);
        bool left = point.X < edge, right = point.X >= ClientSize.Width - edge;
        bool top = point.Y < edge, bottom = point.Y >= ClientSize.Height - edge;
        if (top) return left ? 13 : right ? 14 : 12;
        if (bottom) return left ? 16 : right ? 17 : 15;
        return left ? 10 : right ? 11 : 1;
    }

    protected override void WndProc(ref Message message)
    {
        bool nativeRestore = message.Msg == 0x05 && message.WParam == IntPtr.Zero && previousState != FormWindowState.Normal;
        Rectangle restoreTarget = normalBounds;
        if (message.Msg == 0x83 && message.WParam != IntPtr.Zero) { message.Result = IntPtr.Zero; return; }
        if (message.Msg == 0x84)
        {
            long packed = message.LParam.ToInt64();
            int hit = ResizeHit(PointToClient(new Point((short)(packed & 0xffff), (short)((packed >> 16) & 0xffff))));
            if (hit != 1) { message.Result = (IntPtr)hit; return; }
        }
        if (message.Msg == 0x24 && IsHandleCreated)
        {
            var info = (MinMaxInfo)Marshal.PtrToStructure(message.LParam, typeof(MinMaxInfo));
            var screen = Screen.FromHandle(Handle); var work = screen.WorkingArea; var monitor = screen.Bounds;
            info.MaxPosition = new Point(work.Left - monitor.Left, work.Top - monitor.Top);
            info.MaxSize = new Point(work.Width, work.Height);
            info.MinTrackSize = new Point(MinimumSize.Width, MinimumSize.Height);
            Marshal.StructureToPtr(info, message.LParam, false); message.Result = IntPtr.Zero; return;
        }
        base.WndProc(ref message);
        if (nativeRestore && !restoreTarget.IsEmpty) { Bounds = restoreTarget; normalBounds = restoreTarget; }
    }

    [StructLayout(LayoutKind.Sequential)] private struct MinMaxInfo
    { internal Point Reserved, MaxSize, MaxPosition, MinTrackSize, MaxTrackSize; }
    [DllImport("user32.dll")] private static extern bool ReleaseCapture();
    [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wparam, IntPtr lparam);
    protected override void Dispose(bool disposing) { if (disposing) tips.Dispose(); base.Dispose(disposing); }
}
