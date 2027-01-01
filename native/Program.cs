using System;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("HPR Studio")]
[assembly: AssemblyProduct("HPR Studio")]
[assembly: AssemblyDescription("HPR Studio · 游戏素材管理与个性化")]
[assembly: AssemblyVersion("1.3.1.0")]
[assembly: AssemblyFileVersion("1.3.1.0")]
[assembly: AssemblyInformationalVersion("1.3.1")]

namespace HprStudio
{
    internal static class Program
    {
        private const string Instance = @"Local\HPRStudio.Desktop.67d7ed1a";
        internal static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;

        [STAThread]
        private static int Main(string[] args)
        {
            try
            {
                bool interactive = args.Length == 0;
                if (interactive) Workspace.Check(Root);
#if AUDIT
                if (!interactive && args.Length == 2 && args[0] == "--audit")
                {
                    Workspace.Check(Root);
                    Audit.Load(args[1]);
                }
                else
#endif
                if (!interactive) return 64;
                bool created;
                using (var active = new EventWaitHandle(false, EventResetMode.AutoReset, Instance + ".Activate"))
                using (var gate = new Mutex(true, Instance, out created))
                {
                    if (!created)
                    {
                        if (interactive) active.Set();
                        return interactive ? 0 : 73;
                    }
                    try
                    {
                        Language.Load();
                        Application.EnableVisualStyles();
                        Application.SetCompatibleTextRenderingDefault(false);
                        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                        SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                        using (var host = new Desktop(interactive))
                            return host.Run(active);
                    }
                    finally { gate.ReleaseMutex(); }
                }
            }
            catch (Exception error)
            {
                Log.Record(error.ToString());
                if (args.Length == 0)
                    MessageBox.Show(Language.Text("无法启动 HPR Studio。\n\n", "HPR Studio could not start.\n\n") + Log.Redact(error.Message),
                        "HPR Studio", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }
    }

    internal sealed class Desktop : IDisposable
    {
        private readonly Engine engine = new Engine();
        private readonly StudioWindow window;
        private readonly Browser browser;
        private readonly SynchronizationContext ui = SynchronizationContext.Current;
        private bool closing, closed, failed;
        private int result;

        internal Desktop(bool interactive)
        {
            if (interactive) window = new StudioWindow();
            browser = new Browser(window);
            browser.Failed += Fail;
        }

        internal int Run(EventWaitHandle activate)
        {
            Application.ThreadException += OnThreadError;
            if (window != null)
            {
                window.Shown += delegate { ui.Post(delegate { Start(); }, null); };
                window.FormClosing += delegate(object sender, FormClosingEventArgs e)
                {
                    if (closed) return;
                    e.Cancel = true;
                    Shutdown();
                };
                RegisteredWaitHandle registration = ThreadPool.RegisterWaitForSingleObject(
                    activate, delegate { ui.Post(delegate { window.ActivateExisting(); }, null); },
                    null, Timeout.Infinite, false);
                try { Application.Run(window); }
                finally { registration.Unregister(null); }
            }
            else
            {
                ui.Post(delegate { Start(); }, null);
                Application.Run();
            }
            Application.ThreadException -= OnThreadError;
            return result;
        }

        private void OnThreadError(object sender, ThreadExceptionEventArgs e) { Fail(e.Exception); }

        private async Task LoadAsync()
        {
            var address = engine.StartAsync(Program.Root);
            var view = browser.PrepareAsync(Path.Combine(Program.Root, "workspace", "webview2"));
            var first = await Task.WhenAny(address, view);
            await first;
            if (closing || failed) return;
            if (window != null) window.Message(first == address ? Language.Text("正在初始化显示组件", "Starting the display") : Language.Text("正在连接本地资源服务", "Connecting to the local service"), false);
            Endpoint session = await address;
            await view;
            if (closing || failed) return;
            if (window != null) window.Message(Language.Text("正在打开素材库", "Opening the library"), false);
            WatchExit();
            await browser.NavigateAsync(session);
        }

        private async void Start()
        {
            if (closing || failed) return;
            try
            {
                Task start = LoadAsync();
                if (await Task.WhenAny(start, Task.Delay(TimeSpan.FromSeconds(120))) != start)
                    throw new TimeoutException(Language.Text("准备工作区已超过 120 秒。请检查本地资源服务和磁盘剩余空间。", "Workspace setup exceeded 120 seconds. Check the local service and free disk space."));
                await start;
                if (closing || failed) return;
                if (window != null) window.ShowPage();
                browser.Show();
#if AUDIT
                if (Audit.Current != null)
                {
                    await Audit.Current.RunAsync();
                    Shutdown();
                }
#endif
            }
            catch (Exception error) { Fail(error); }
        }

        private async void WatchExit()
        {
            try
            {
                int code = await engine.Exit;
                if (!closing && !failed) Fail(new InvalidOperationException(
                    Language.Text("本地资源服务意外退出（", "The local service closed unexpectedly (") + code + Language.Text("）。请复制诊断信息后重新打开程序。", "). Copy the diagnostics and reopen Studio.")));
            }
            catch (Exception error) { Fail(error); }
        }

        private void Fail(Exception error)
        {
            if (closed || failed || closing) return;
            failed = true;
            result = 1;
            engine.CompleteInput();
            browser.Suspend();
            string detail = Log.Redact(error + Environment.NewLine + engine.Diagnostics);
            Log.Record(detail);
            if (window == null)
            {
#if AUDIT
                if (Audit.Current != null) Audit.Current.Fail(detail);
#endif
                Shutdown();
                return;
            }
            string reason = Log.Redact(error.Message);
            if (error.GetType().Name == "WebView2RuntimeNotFoundException")
                reason = Language.Text("未找到 Microsoft Edge WebView2 运行时。请安装或修复该运行时后再试。", "Microsoft Edge WebView2 Runtime was not found. Install or repair it and try again.");
            else if (error is UnauthorizedAccessException)
                reason = Language.Text("无法写入工作区。请将完整程序包放到有写入权限的本地目录。", "Cannot write to this workspace. Move the full package to a writable local folder.");
            else if (error is DllNotFoundException)
                reason = Language.Text("缺少 WebView2 组件。请检查程序包中的 DLL 文件是否完整。", "WebView2 components are missing. Extract all DLLs in the package.");
            window.Failure(reason, detail);
        }

        private async void Shutdown()
        {
            if (closing || closed) return;
            closing = true;
            engine.CompleteInput();
            browser.Suspend();
            await Task.Yield(); // never re-enter a FormClosing or WebView2 event handler
            try
            {
                if (engine.Exit != null)
                {
                    if (window != null && !engine.Exit.IsCompleted)
                        window.Message(Language.Text("正在等待本地资源任务完成", "Finishing local tasks"), true);
                    int code = await engine.Exit;
                    if (code != 0 && !failed)
                    {
                        result = 1;
                        Log.Record("Engine shutdown code " + code + Environment.NewLine + engine.Diagnostics);
#if AUDIT
                        if (Audit.Current != null) Audit.Current.Fail("Engine shutdown code " + code);
#endif
                    }
                }
            }
            catch (Exception error)
            {
                Log.Record(error.ToString());
                result = 1;
#if AUDIT
                if (Audit.Current != null) Audit.Current.Fail(Log.Redact(error.ToString()));
#endif
            }
            browser.Dispose();
            closed = true;
            if (window == null) Application.ExitThread();
            else window.Close();
        }

        public void Dispose()
        {
            browser.Dispose();
            engine.Dispose();
            if (window != null && !window.IsDisposed) window.Dispose();
        }
    }
}
