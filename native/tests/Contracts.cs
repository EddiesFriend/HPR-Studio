using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace HprStudio
{
    internal static class Contracts
    {
        private static int count;
        private static void Check(bool ok, string label)
        {
            if (!ok) throw new InvalidOperationException(label);
            count++;
        }

        private static int Hit(Form window, int x, int y)
        {
            Point p = window.PointToScreen(new Point(x, y));
            return (int)SendMessage(window.Handle, 0x84, IntPtr.Zero, (IntPtr)((p.X & 65535) | (p.Y << 16)));
        }

        // Exercise the real first paint, including the failure and shutdown surfaces.
        // Hidden WebView captures alone do not run StudioWindow.OnPaint.
        private static void TestWelcome()
        {
            using (var painter = new Welcome())
            foreach (float scale in new [] { 1f, 1.25f, 1.5f })
            using (var surface = new Bitmap((int)(1000 * scale), (int)(640 * scale)))
            using (Graphics g = Graphics.FromImage(surface))
            {
                foreach (string mode in new [] { "start", "failure", "closing" })
                {
                    painter.Closing = mode == "closing";
                    painter.Failure = mode == "failure" ? "本地资源服务无法启动" : null;
                    painter.Draw(g, surface.Size, scale, 320);
                    int x = painter.Failure == null ? 393 : 300;
                    int y = painter.Failure == null ? 255 : 198;
                    Color c = surface.GetPixel((int)((x + 19) * scale), (int)((y + 18) * scale));
                    Check(c.R > 240 && c.G > 120 && c.G < 185 && c.B < 90, "Welcome logo " + scale + " " + mode);
                    Check(g.Transform.IsIdentity && surface.GetPixel(0, 0).ToArgb() == Welcome.Background.ToArgb(),
                        "Welcome paint state " + scale + " " + mode);
                }
            }
        }

        private static void TestUrl()
        {
            string path = new string('a', 31) + "Q-z_9";
            string origin = "http://127.0.0.1:12345/";
            string url = origin + path + "/";
            var target = new Endpoint(url);
            Check(target.Contains(url), "origin");
            Check(target.Contains(url + "asset/22?q=1#test"), "asset");
            Check(target.Contains(url + "%E7%BB%BF%20A.JPG"), "UTF-8");
            foreach (string bad in new[] { null, "", origin, origin + path, origin + path + "-copy/",
                origin + path.ToUpperInvariant() + "/", "https" + url.Substring(4), "file:///test.html",
                url + "../private", url + "%2e%2e/private", url + "..%2Fprivate", url + "z/%5C/private",
                "http://127.0.0.1:1/" + path + "/", "http://other/" + path + "/", "data:text/html,<html>" })
                Check(!target.Contains(bad), "forbidden resource " + bad);
            foreach (string bad in new[] { null, "", "ok", "http://localhost:3000/" + path + "/",
                "http://127.0.0.1:0/" + path + "/", "http://127.0.0.1:99999/" + path + "/",
                url.TrimEnd('/'), origin + new string('a', 31) + "/", url + "#bad", url + "?x",
                url + "extra", url + "\n", "file:///C:/root/" + path + "/", origin + "user@" + path + "/" })
            {
                bool rejected = false;
                try { new Endpoint(bad); } catch (InvalidOperationException) { rejected = true; }
                Check(rejected, "invalid handshake " + bad);
            }
            Check(!Log.Redact("GET " + url + "api").Contains(path), "token redaction");
        }

        private static void TestFrame()
        {
            using (var window = new StudioWindow())
            {
                Check(!window.Visible && !IsWindowVisible(window.Handle), "test window must stay hidden");
                window.WindowState = FormWindowState.Normal;
                window.Bounds = new Rectangle(25, 25, 1200, 660);
                Check(window.ClientSize == window.Size, "hidden non-client chrome");
                Check(Hit(window, 1, 1) == 13, "top-left");
                Check(Hit(window, window.Width - 2, 1) == 14, "top-right");
                Check(Hit(window, 1, window.Height - 2) == 16, "bottom-left");
                Check(Hit(window, window.Width - 2, window.Height - 2) == 17, "bottom-right");
                Check(Hit(window, 1, 200) == 10, "left");
                Check(Hit(window, window.Width - 2, 200) == 11, "right");
                Check(Hit(window, 200, 1) == 12, "top");
                Check(Hit(window, 200, window.Height - 2) == 15, "bottom");
                Check(Hit(window, 200, 16) == 2, "splash caption");
                Check(Hit(window, 200, 200) == 1, "center");
                Check(Hit(window, window.Width - 22, 16) == 1, "close");
                window.ShowPage();
                Check(Hit(window, 200, 16) == 1, "replace caption with content");
                Check(window.Viewport.Width >= window.Width - 24, "narrow resize border");
                var p = Marshal.AllocHGlobal(40);
                try
                {
                    Marshal.Copy(new int[10], 0, p, 10);
                    SendMessage(window.Handle, 0x24, IntPtr.Zero, p);
                    Rectangle work = Screen.FromHandle(window.Handle).WorkingArea;
                    Check(Marshal.ReadInt32(p, 8) == work.Width &&
                          Marshal.ReadInt32(p, 12) == work.Height, "taskbar area");
                    // Simulate a DPI message only on the hidden test HWND.
                    foreach (int dpi in new[] { 96, 120, 144 })
                    {
                        Marshal.Copy(new int[] { 10, 10, 1290, 730 }, 0, p, 4);
                        SendMessage(window.Handle, 0x2E0, (IntPtr)(dpi | (dpi << 16)), p);
                        Check(window.Size == new Size(1280, 720), "DPI request bounds");
                        Check(window.Viewport.Left == dpi / 24, "DPI border");
                    }
                }
                finally { Marshal.FreeHGlobal(p); }
                window.Bounds = new Rectangle(35, 45, 1180, 690);
                var before = window.Bounds;
                var priorViewport = window.Viewport;
                int originalStyle = GetWindowLongW(window.Handle, -16);
                Rectangle monitor = Screen.FromHandle(window.Handle).Bounds;
                foreach (var state in new[] { FormWindowState.Normal, FormWindowState.Maximized })
                {
                    window.WindowState = state;
                    window.SetFullscreen(true);
                    window.SetFullscreen(true);
                    Check(window.Fullscreen && !IsWindowVisible(window.Handle), "fullscreen stayed hidden");
                    Check(window.Bounds == monitor && window.Viewport == window.ClientRectangle, "monitor coverage");
                    Check((GetWindowLongW(window.Handle, -16) & 0x00CF0000) == 0, "no caption or frame");
                    Check(Hit(window, 1, 1) == 1, "no sizing edge in fullscreen");
                    window.WindowAction("maximize");
                    Check(window.WindowState == FormWindowState.Normal, "fullscreen cannot maximize");
                    IntPtr info = Marshal.AllocHGlobal(40);
                    try
                    {
                        Marshal.Copy(new int[10], 0, info, 10);
                        SendMessage(window.Handle, 0x24, IntPtr.Zero, info);
                        Check(Marshal.ReadInt32(info, 8) == monitor.Width &&
                              Marshal.ReadInt32(info, 12) == monitor.Height, "fullscreen maximum covers taskbar");
                        Marshal.Copy(new int[] { 15, 20, 1215, 740 }, 0, info, 4);
                        SendMessage(window.Handle, 0x2E0, (IntPtr)(192 | (192 << 16)), info);
                        Check(window.Bounds == monitor, "fullscreen keeps monitor after DPI event");
                    }
                    finally { Marshal.FreeHGlobal(info); }
                    window.SetFullscreen(false);
                    window.SetFullscreen(false);
                    Check(!window.Fullscreen && window.WindowState == state, "restore window state");
                    window.WindowState = FormWindowState.Normal;
                    Check(window.Bounds == before && window.Viewport == priorViewport, "restore rectangle and DPI " + state + " before=" + before + ", " + priorViewport + " now=" + window.Bounds + ", " + window.Viewport);
                    Check(GetWindowLongW(window.Handle, -16) == originalStyle, "restore styles");
                    Check(!window.Visible && !IsWindowVisible(window.Handle), "restore stayed hidden");
                }
                Check(!window.Visible && !IsWindowVisible(window.Handle), "window remained hidden");
            }
        }

        private static void TestExports()
        {
            // This helper runs only beneath the test-specific directory. No shell API is used.
            string root = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "受控目录 " + Guid.NewGuid().ToString("N"));
            string workspace = Path.Combine(root, "workspace");
            string normal = Path.Combine(workspace, "exports");
            string nested = Path.Combine(workspace, @"installs\aabbccddeeff012345678901\exports");
            string name = "HPR-映射-20270101-021422-ab12.json";
            string board = "赛事加载图-20270101-021422-01f2.png";
            string testJson = "{\r\n  \"schema\": \"hpr-studio.map/1\",\r\n  \"notes\": {}, \"events\": [] }";
            int visited = 0;
            foreach (var folder in new[] { normal, nested })
            {
                Directory.CreateDirectory(folder);
                string map = Path.Combine(folder, name), png = Path.Combine(folder, board);
                File.WriteAllText(map, testJson);
                using (var sample = new Bitmap(3, 2)) sample.Save(png, System.Drawing.Imaging.ImageFormat.Png);
                foreach (var valid in new[] { map, png })
                {
                    Check(ExportLocator.WithExport(root, valid, delegate(string path)
                    {
                        Check(path == valid, "validated selection name");
                        visited++;
                        // The item must stay pinned while the selection callback runs.
                        bool locked = false;
                        try { using (File.Open(path, FileMode.Open, FileAccess.Write, FileShare.ReadWrite)) { } }
                        catch (IOException) { locked = true; }
                        Check(locked, "export locked against edits");
                    }), "valid export");
                }
                string batch = Path.Combine(folder,"HPR-20270101-031501-abcdef012340");
                Directory.CreateDirectory(batch);
                string manifest = Path.Combine(batch, "manifest.json");
                File.WriteAllText(manifest, "{\n  \"schema\": 1,\n  \"app\": \"HPR Studio\",\n  \"items\": []\n}\n");
                Check(ExportLocator.WithExport(root,manifest,null),"valid local media manifest");
                File.WriteAllText(manifest,testJson);
                Check(!ExportLocator.WithExport(root,manifest,null),"map json at media path");
                string rejected = ExportLocator.RevealAsync(root, map, false).Result;
                Check(rejected.Contains("离屏验收"), "audit has no desktop dispatch");
                File.WriteAllText(png, testJson);
                Check(!ExportLocator.WithExport(root, png, null), "wrong PNG signature");
                File.WriteAllText(map, testJson.Replace("map/1", "bad/1"));
                Check(!ExportLocator.WithExport(root, map, null), "wrong map schema");
                File.WriteAllText(map, testJson);
            }
            Check(visited == 4, "expected selection callbacks");
            string good = Path.Combine(normal, name);
            foreach (string bad in new[] {
                null,"",name,root,normal,good+".exe",good+".lnk",good+" ",good+".",good+"\n",
                good+"\0",good+":stream.json",good+"&start",good+"\" /open,evil",good.Replace('\\','/'),
                good.Replace("exports", "exports2"),good.Replace("workspace", "workspace2"),
                good.Replace("exports", @"exports\..\exports"), good.Replace("exports", @"exports\."),
                good.Replace("exports", @"exports\sub"),good.Replace("exports", @"installs\0\exports"),
                good.Replace("exports", @"installs\zzz000000000000000000000\exports"),
                good.Replace("exports", @"installs\..\exports"), good.Replace("exports", "backup"),
                good.Replace("ab12", "abcd"),good.Replace("ab12", "ab1g"),
                "file:///"+good,@"\\?\"+good,@"\\server\share\"+name,@"\\.\pipe\Fake",
                good.Replace(".json", ".png"),good.Replace(name, "other.json") })
                Check(!ExportLocator.WithExport(root, bad, delegate { throw new InvalidOperationException("bad callback"); }),
                    "reject " + bad);
            File.WriteAllText(Path.Combine(normal, "other.json"), testJson);
            Check(!ExportLocator.WithExport(root, Path.Combine(normal, "other.json"), null), "unknown export name");
            string template = Path.Combine(normal, name.Replace("ab12","ffee"));
            Directory.CreateDirectory(template);
            Check(!ExportLocator.WithExport(root, template, null), "reject directory disguised as file");
            string alias = Path.Combine(normal, name.Replace("ab12","beef"));
            Check(CreateHardLinkW(alias, good, IntPtr.Zero), "hard link fixture");
            Check(!ExportLocator.WithExport(root, good, null), "hard-linked source");
            Check(!ExportLocator.WithExport(root, alias, null), "hard-linked alias");
            string junction = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "junction");
            string diverted = Path.Combine(junction, @"workspace\exports", name);
            if (File.Exists(diverted))
            {
                Check((File.GetAttributes(Path.GetDirectoryName(diverted)) & FileAttributes.ReparsePoint) != 0,
                    "junction fixture");
                Check(!ExportLocator.WithExport(junction, diverted, null), "redirected directory");
            }
        }

        [STAThread]
        private static int Main()
        {
            try
            {
                Application.EnableVisualStyles();
                foreach(int id in new[] { 0x0404,0x0804,0x0c04,0x1004,0x1404,0x7c04 })
                    Check(Language.FromLangId(id) == "zh", "Chinese display language");
                foreach(int id in new[] { 0x0409,0x0411,0x0412,0x0407,0x0401,0x040c })
                    Check(Language.FromLangId(id) == "en", "Non-Chinese display language");
                Check(!Language.Save("invalid"), "Invalid choice");
                TestWelcome();
                TestUrl();
                TestFrame();
                TestExports();
                Console.WriteLine(count);
                return 0;
            }
            catch (Exception e) { Console.Error.WriteLine(e); return 1; }
        }

        [DllImport("user32.dll", ExactSpelling = true)] private static extern int GetWindowLongW(IntPtr window, int index);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern bool CreateHardLinkW(string newName, string existing, IntPtr security);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr window, int msg, IntPtr wParam, IntPtr lParam);
    }
}
