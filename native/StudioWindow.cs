using System;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace HprStudio
{
    internal sealed class StudioWindow : Form
    {
        private readonly Welcome welcome = new Welcome();
        private readonly Stopwatch clock = Stopwatch.StartNew();
        private readonly Timer animation = new Timer { Interval = 33 };
        private float scale = 1;
        private bool displayingPage;
        private string diagnostic;
        private const int StyleIndex = -16;
        private const int Popup = unchecked((int)0x80000000);
        private const int FrameMask = Popup | 0x00CF0000; // popup and overlapped window frame
        private Rectangle savedBounds;
        private FormWindowState savedState;
        private int savedFrame;
        private uint savedDpi;
        private float savedScale;
        private bool? pendingFullscreen;

        internal StudioWindow()
        {
            Text = "HPR Studio";
            BackColor = Welcome.Background;
            AutoScaleMode = AutoScaleMode.None;
            DoubleBuffered = true;
            StartPosition = FormStartPosition.Manual;
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = true;
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            KeyPreview = true;
            animation.Tick += delegate
            {
                if (!displayingPage && welcome.Failure == null && WindowState != FormWindowState.Minimized)
                    Invalidate(new Rectangle(ClientSize.Width / 2 - Px(136), ClientSize.Height / 2 + Px(6),
                        Px(272), Px(6)));
            };
            var area = Screen.PrimaryScreen.WorkingArea;
            Location = area.Location;
            scale = GetDpiForWindow(Handle) / 96f;
            int w = Math.Min(Px(1480), (int)(area.Width * .92));
            int h = Math.Min(Px(930), (int)(area.Height * .91));
            Bounds = new Rectangle(area.X + (area.Width - w) / 2, area.Y + (area.Height - h) / 2, w, h);
            if (area.Width <= Px(1200) || area.Height <= Px(750)) WindowState = FormWindowState.Maximized;
            animation.Start();
        }

        private int Px(float n) { return (int)Math.Round(n * scale); }
        private int Edge { get { return Fullscreen || WindowState == FormWindowState.Maximized ? 0 : Math.Max(4, Px(4)); } }

        internal Rectangle Viewport
        {
            get
            {
                int n = Edge;
                return new Rectangle(n, n, Math.Max(1, ClientSize.Width - 2*n), Math.Max(1, ClientSize.Height - 2*n));
            }
        }

        internal bool Fullscreen { get; private set; }

        // Preserve the real normal-window rectangle in screen pixels, including
        // the restore target of a maximized window. No display mode or z-order
        // changes are needed. The virtual desktop may have negative coordinates.
        internal void SetFullscreen(bool enabled)
        {
            if (IsDisposed || !IsHandleCreated) return;
            if (WindowState == FormWindowState.Minimized)
            {
                pendingFullscreen = enabled;
                return;
            }
            pendingFullscreen = null;
            if (enabled == Fullscreen) return;
            Rectangle target;
            if (enabled)
            {
                target = Screen.FromHandle(Handle).Bounds;
                savedState = WindowState;
                savedScale = scale;
                savedDpi = GetDpiForWindow(Handle);
                if (WindowState != FormWindowState.Normal) WindowState = FormWindowState.Normal;
                savedBounds = Bounds;
                savedFrame = GetWindowLongW(Handle, StyleIndex) & FrameMask;
            }
            else
            {
                // WM_GETMINMAXINFO runs during SetWindowPos. Use the original
                // monitor scale before Windows applies minimum size constraints.
                scale = savedScale;
                target = savedBounds;
                // A monitor can be unplugged while the page is in fullscreen.
                var nearest = Screen.FromRectangle(target).WorkingArea;
                if (!target.IntersectsWith(nearest))
                    target = new Rectangle(nearest.Location, new Size(Math.Min(nearest.Width, target.Width),
                        Math.Min(nearest.Height, target.Height)));
            }
            Fullscreen = enabled;
            int style = GetWindowLongW(Handle, StyleIndex) & ~FrameMask;
            SetWindowLongW(Handle, StyleIndex, style | (enabled ? Popup : savedFrame));
            int corner = enabled ? 1 : 2; // DWMWCP_DONOTROUND / DWMWCP_ROUND
            DwmSetWindowAttribute(Handle, 33, ref corner, 4);
            const uint noZOrder = 4, noActivate = 16, frameChanged = 32, noOwnerZOrder = 512;
            SetWindowPos(Handle, IntPtr.Zero, target.Left, target.Top, target.Width, target.Height,
                noZOrder | noActivate | frameChanged | noOwnerZOrder);
            if (!enabled)
            {
                uint dpi = GetDpiForWindow(Handle);
                scale = dpi == savedDpi ? savedScale : dpi / 96f;
                if (savedState == FormWindowState.Maximized) WindowState = savedState;
            }
            Invalidate();
        }

        internal void ShowPage()
        {
            animation.Stop();
            displayingPage = true;
            Invalidate();
        }

        internal void Message(string status, bool closing)
        {
            displayingPage = false;
            welcome.Status = status;
            welcome.Closing = closing;
            welcome.Failure = null;
            animation.Start();
            Invalidate();
        }

        internal void Failure(string reason, string detail)
        {
            displayingPage = false;
            diagnostic = detail;
            animation.Stop();
            welcome.Failure = reason;
            Invalidate();
        }

        internal void ActivateExisting()
        {
            if (IsDisposed) return;
            if (WindowState == FormWindowState.Minimized) ShowWindow(Handle, 9 /* SW_RESTORE */);
            Activate();
            SetForegroundWindow(Handle);
        }

        internal void WindowAction(string name)
        {
            if (Fullscreen && (name == "drag" || name == "maximize")) return;
            switch (name)
            {
                case "close": Close(); break;
                case "minimize": WindowState = FormWindowState.Minimized; break;
                case "maximize":
                    WindowState = WindowState == FormWindowState.Maximized ?
                        FormWindowState.Normal : FormWindowState.Maximized;
                    break;
                case "drag":
                    if ((Control.MouseButtons & MouseButtons.Left) == 0) return;
                    var p = Cursor.Position;
                    ReleaseCapture();
                    SendMessage(Handle, 0xA1 /* WM_NCLBUTTONDOWN */, (IntPtr)2 /* HTCAPTION */,
                        (IntPtr)((p.X & 65535) | (p.Y << 16)));
                    break;
            }
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            if (!displayingPage)
            {
                welcome.Pointer = e.Location;
                Invalidate();
            }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            welcome.Pointer = new Point(-1, -1);
            if (!displayingPage) Invalidate();
        }

        protected override void OnMouseClick(MouseEventArgs e)
        {
            base.OnMouseClick(e);
            if (displayingPage || welcome.Closing || e.Button != MouseButtons.Left) return;
            if (welcome.CloseArea(ClientSize, scale).Contains(e.Location)
                || (welcome.Failure != null && welcome.ExitArea(ClientSize, scale).Contains(e.Location)))
                Close();
            else if (welcome.Failure != null && welcome.CopyArea(ClientSize, scale).Contains(e.Location))
            {
                try { Clipboard.SetText(diagnostic); welcome.CopyText = Language.Text("已复制", "Copied"); }
                catch (ExternalException) { welcome.CopyText = Language.Text("请重试", "Try again"); }
                Invalidate();
            }
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (!displayingPage && e.KeyCode == Keys.Escape && !welcome.Closing) Close();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            if (!displayingPage) welcome.Draw(e.Graphics, ClientSize, scale, clock.ElapsedMilliseconds);
            base.OnPaint(e);
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            if (pendingFullscreen.HasValue && WindowState != FormWindowState.Minimized)
                SetFullscreen(pendingFullscreen.Value);
            if (!displayingPage) Invalidate();
        }

        protected override CreateParams CreateParams
        {
            get
            {
                // Keep shell snapping, Alt+Space, taskbar, minimize and resize semantics.
                var cp = base.CreateParams;
                cp.Style |= 0x00CF0000; // WS_OVERLAPPEDWINDOW
                return cp;
            }
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int dark = 1, rounded = 2;
            DwmSetWindowAttribute(Handle, 20, ref dark, 4);
            DwmSetWindowAttribute(Handle, 33, ref rounded, 4);
        }

        private int Hit(Point p)
        {
            int edge = Edge;
            bool left = p.X < edge, right = p.X >= ClientSize.Width - edge;
            bool top = p.Y < edge, bottom = p.Y >= ClientSize.Height - edge;
            if (edge > 0 && (left || right || top || bottom))
            {
                int corner = edge * 3;
                if (p.Y < corner) return p.X < corner ? 13 : p.X >= ClientSize.Width - corner ? 14 : 12;
                if (p.Y >= ClientSize.Height - corner)
                    return p.X < corner ? 16 : p.X >= ClientSize.Width - corner ? 17 : 15;
                return left ? 10 : 11;
            }
            if (!displayingPage && !welcome.Closing && p.Y < Px(40)
                && !welcome.CloseArea(ClientSize, scale).Contains(p)) return 2;
            return 1;
        }

        protected override void WndProc(ref Message m)
        {
            if (Fullscreen)
            {
                if (m.Msg == 0x0112) // WM_SYSCOMMAND
                {
                    long command = m.WParam.ToInt64() & 0xfff0;
                    if (command == 0xF000 || command == 0xF010 || command == 0xF030 ||
                        (command == 0xF120 && WindowState != FormWindowState.Minimized)) return;
                }
                if (m.Msg == 0x00A1 || m.Msg == 0x00A3) return; // prevent CSS caption drag/zoom
            }
            switch (m.Msg)
            {
                case 0x0083: // WM_NCCALCSIZE. Use the whole window for the custom client.
                    m.Result = IntPtr.Zero;
                    return;
                case 0x0084: // WM_NCHITTEST. Keep signed multi-monitor coordinates.
                    int p = unchecked((int)m.LParam.ToInt64());
                    m.Result = (IntPtr)Hit(PointToClient(new Point((short)p, (short)(p >> 16))));
                    return;
                case 0x0086: // WM_NCACTIVATE
                    m.Result = DefWindowProc(m.HWnd, m.Msg, m.WParam, new IntPtr(-1));
                    return;
                case 0x0024: // WM_GETMINMAXINFO. Do not cover a taskbar on any edge.
                    base.WndProc(ref m);
                    var monitor = Screen.FromHandle(m.HWnd);
                    var area = Fullscreen ? monitor.Bounds : monitor.WorkingArea;
                    var info = (MinMax)Marshal.PtrToStructure(m.LParam, typeof(MinMax));
                    info.MaxPosition = new Point(area.X - monitor.Bounds.X, area.Y - monitor.Bounds.Y);
                    info.MaxSize = new Point(area.Width, area.Height);
                    info.MinTrackSize = new Point(Math.Min(area.Width, Px(810)), Math.Min(area.Height, Px(440)));
                    if (Fullscreen) info.MinTrackSize = info.MaxTrackSize = info.MaxSize;
                    Marshal.StructureToPtr(info, m.LParam, false);
                    return;
                case 0x02E0: // WM_DPICHANGED. Accept the per-monitor physical rectangle.
                    scale = (m.WParam.ToInt64() & 0xFFFF) / 96f;
                    var r = (BoundsRect)Marshal.PtrToStructure(m.LParam, typeof(BoundsRect));
                    var suggested = Rectangle.FromLTRB(r.Left, r.Top, r.Right, r.Bottom);
                    Bounds = Fullscreen ? Screen.FromRectangle(suggested).Bounds : suggested;
                    Invalidate();
                    m.Result = IntPtr.Zero;
                    return;
            }
            base.WndProc(ref m);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                animation.Dispose();
                welcome.Dispose();
            }
            base.Dispose(disposing);
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct MinMax { public Point Reserved, MaxSize, MaxPosition, MinTrackSize, MaxTrackSize; }

        [StructLayout(LayoutKind.Sequential)]
        private struct BoundsRect { public int Left, Top, Right, Bottom; }

        [DllImport("user32.dll", ExactSpelling = true)] private static extern int GetWindowLongW(IntPtr window, int index);
        [DllImport("user32.dll", ExactSpelling = true)] private static extern int SetWindowLongW(IntPtr window, int index, int style);
        [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr window, IntPtr after,
            int x, int y, int width, int height, uint flags);
        [DllImport("user32.dll")] private static extern uint GetDpiForWindow(IntPtr window);
        [DllImport("user32.dll")] private static extern bool ReleaseCapture();
        [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr window, int command);
        [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr window);
        [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr window, int msg, IntPtr wParam, IntPtr lParam);
        [DllImport("user32.dll")] private static extern IntPtr DefWindowProc(IntPtr window, int msg, IntPtr wParam, IntPtr lParam);
        [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(IntPtr window, int attr, ref int value, int size);
    }
}
