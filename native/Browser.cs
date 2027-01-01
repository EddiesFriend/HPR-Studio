using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

namespace HprStudio
{
    // The public Core controller gives WinForms control over physical bounds,
    // per-monitor scaling, non-client drag regions and a truly windowless audit host.
    internal sealed class Browser : IDisposable
    {
        private readonly StudioWindow owner;
        private readonly SynchronizationContext ui = SynchronizationContext.Current;
        private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 65536, RecursionLimit = 8 };
        private readonly TaskCompletionSource<bool> ready = new TaskCompletionSource<bool>();
        private CoreWebView2Controller controller;
        private CoreWebView2 web;
        private Endpoint endpoint;
        private ulong? initialNavigation;
        private bool stopped;
        private bool dialogOpen;
        private bool revealing;
        private bool fullscreen;
        private bool visible;
        internal event Action<Exception> Failed;

        internal Browser(StudioWindow owner) { this.owner = owner; }

        internal async Task PrepareAsync(string profile)
        {
            Workspace.Check(Program.Root);
            Directory.CreateDirectory(profile);
            Workspace.Check(Program.Root);
            Environment.SetEnvironmentVariable("WEBVIEW2_DEFAULT_BACKGROUND_COLOR", "FF121416");
            string oldProfile = Environment.GetEnvironmentVariable("WEBVIEW2_USER_DATA_FOLDER");
            CoreWebView2Environment environment;
            try
            {
                Environment.SetEnvironmentVariable("WEBVIEW2_USER_DATA_FOLDER", profile);
                environment = await CoreWebView2Environment.CreateAsync(null, profile);
            }
            finally { Environment.SetEnvironmentVariable("WEBVIEW2_USER_DATA_FOLDER", oldProfile); }
            if (stopped) return;
            if (!String.Equals(Path.GetFullPath(environment.UserDataFolder).TrimEnd('\\'),
                               Path.GetFullPath(profile).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException(Language.Text("WebView2 资料目录与本工作区不一致。请检查运行时的目录设置。", "WebView2 is using a different data folder. Check runtime settings."));
            // HWND_MESSAGE has no desktop surface and cannot acquire input focus.
            var view = await environment.CreateCoreWebView2ControllerAsync(
                owner == null ? new IntPtr(-3) : owner.Handle);
            if (stopped) { view.Close(); return; }
            controller = view;
            controller.IsVisible = false;
            controller.DefaultBackgroundColor = Welcome.Background;
            controller.AllowExternalDrop = true;
            controller.BoundsMode = CoreWebView2BoundsMode.UseRawPixels;
            controller.RasterizationScaleChanged += delegate { SendState(); };
            web = controller.CoreWebView2;
            var settings = web.Settings;
            settings.AreDevToolsEnabled = false;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.AreHostObjectsAllowed = false;
            settings.IsStatusBarEnabled = false;
            settings.IsZoomControlEnabled = false;
            settings.IsPinchZoomEnabled = false;
            settings.IsSwipeNavigationEnabled = false;
            settings.IsGeneralAutofillEnabled = false;
            settings.IsPasswordAutosaveEnabled = false;
            settings.IsBuiltInErrorPageEnabled = false;
            settings.IsWebMessageEnabled = true;
            settings.IsNonClientRegionSupportEnabled = true;
            web.Profile.PreferredColorScheme = CoreWebView2PreferredColorScheme.Dark;
            web.NewWindowRequested += (s, e) => { e.Handled = true; };
            web.LaunchingExternalUriScheme += (s, e) => { e.Cancel = true; };
            web.DownloadStarting += (s, e) => { e.Cancel = true; e.Handled = true; };
            web.PermissionRequested += (s, e) => { e.State = CoreWebView2PermissionState.Deny; };
            web.NavigationStarting += (s, e) =>
            {
                GuardNavigation(s, e);
                if (!e.Cancel && !initialNavigation.HasValue) initialNavigation = e.NavigationId;
            };
            web.FrameNavigationStarting += GuardNavigation;
            web.NavigationCompleted += OnNavigationCompleted;
            web.WebMessageReceived += Receive;
            web.ContainsFullScreenElementChanged += delegate
            {
                if (!stopped) ui.Post(delegate { ChangeFullscreen(); }, null);
            };
            controller.AcceleratorKeyPressed += Accelerator;
            web.ProcessFailed += (s, e) =>
            {
                Log.Record("WebView2 " + e.ProcessFailedKind + " " + e.Reason +
                    " code " + e.ExitCode + " " + e.ProcessDescription);
                if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited
                    || e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
                {
                    ui.Post(delegate
                    {
                        if (!stopped && Failed != null) Failed(new InvalidOperationException(
                            Language.Text("工作区显示进程意外退出。请关闭后重新打开 HPR Studio。", "The display process stopped. Close and reopen HPR Studio.")));
                    }, null);
                }
            };
            web.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                CoreWebView2WebResourceRequestSourceKinds.All);
            web.WebResourceRequested += (s, e) =>
            {
                string uri = e.Request.Uri;
                if (Allowed(uri)) return;
                if (endpoint != null && e.ResourceContext != CoreWebView2WebResourceContext.Document
                    && (uri.StartsWith("data:", StringComparison.Ordinal)
                    || uri.StartsWith("blob:" + endpoint.Origin + "/", StringComparison.Ordinal))) return;
                e.Response = environment.CreateWebResourceResponse(null, 403, "Forbidden",
                    "Content-Length: 0\r\nCache-Control: no-store\r\n");
            };
            if (owner != null)
            {
                controller.Bounds = owner.Viewport;
                owner.Resize += delegate { UpdateBounds(); };
                owner.Move += delegate
                {
                    if (!stopped && controller != null) controller.NotifyParentWindowPositionChanged();
                };
                owner.Activated += delegate { Focus(); };
                owner.KeyDown += delegate(object sender, KeyEventArgs e)
                {
                    if (!fullscreen || e.KeyCode != Keys.Escape) return;
                    e.SuppressKeyPress = true;
                    ExitFullscreen();
                };
            }
#if AUDIT
            if (Audit.Current != null) await Audit.Current.BindAsync(controller, environment.BrowserVersionString, SendState, ExitFullscreen);
#endif
        }

        private void ChangeFullscreen()
        {
            if (stopped || web == null) return;
            fullscreen = Allowed(web.Source) && web.ContainsFullScreenElement;
            if (owner != null) owner.SetFullscreen(fullscreen);
            UpdateBounds();
        }

        private void Accelerator(object sender, CoreWebView2AcceleratorKeyPressedEventArgs e)
        {
            // Accelerator callbacks are synchronous. No WebView2 calls inside.
            if (!fullscreen || e.VirtualKey != (uint)Keys.Escape ||
                e.KeyEventKind != CoreWebView2KeyEventKind.KeyDown) return;
            e.Handled = true;
            ui.Post(delegate { ExitFullscreen(); }, null);
        }

        private async void ExitFullscreen()
        {
            if (stopped || !fullscreen || !Allowed(web.Source)) return;
            // The page owns the element. Let the ensuing WebView event restore the frame.
            try
            {
                await web.ExecuteScriptAsync(
                    "if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});");
            }
            catch (InvalidOperationException) { }
            catch (COMException) { }
        }

        private async void Reveal(Request request)
        {
            if (revealing || dialogOpen)
            {
                Send(request.Reply(new string[0], Language.Text("请等待上一次文件操作结束。", "Wait for the previous file operation to finish.")));
                return;
            }
            revealing = true;
            try
            {
                string error = await ExportLocator.RevealAsync(Program.Root, request.path,
                    owner != null && owner.Visible && owner.WindowState != FormWindowState.Minimized);
                if (!stopped)
                    Send(request.Reply(String.IsNullOrEmpty(error) ? new[] { request.path } : new string[0], error));
            }
            finally { revealing = false; }
        }

        private bool Allowed(string uri)
        {
            return !stopped && endpoint != null && endpoint.Contains(uri);
        }

        private void GuardNavigation(object sender, CoreWebView2NavigationStartingEventArgs e)
        {
            if (!Allowed(e.Uri)) e.Cancel = true;
        }

        internal Task NavigateAsync(Endpoint address)
        {
            endpoint = address;
            // A fragment stays local. Only fixed language identifiers reach the page.
            web.Navigate(address.Address + "#ui=" + Language.SystemLanguage + "&choice=" + Language.Choice);
            return ready.Task;
        }

        private void OnNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
        {
            // Ignore initialization events for about:blank or a cancelled
            // navigation. Only the first allowed main document unlocks the UI.
            if (stopped || endpoint == null || initialNavigation != e.NavigationId) return;
            if (e.IsSuccess && Allowed(web.Source) && e.HttpStatusCode < 400)
            {
                ui.Post(delegate { ready.TrySetResult(true); SendState(); }, null);
                return;
            }
            if (ready.Task.IsCompleted || e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled) return;
            // Keep the session path out of diagnostics. A failed local
            // connection and a missing index.html have different remedies.
            Log.Record("WebView2 startup port=" + new Uri(endpoint.Origin).Port +
                " http=" + e.HttpStatusCode + " status=" + e.WebErrorStatus +
                " success=" + e.IsSuccess + " expected=" + Allowed(web.Source));
            string reason = e.HttpStatusCode >= 400
                ? Language.Text("界面文件加载失败（HTTP ", "Could not load the interface (HTTP ") + e.HttpStatusCode + Language.Text("）。请检查是否已解压完整程序包。", "). Check that the entire package was extracted.")
                : Language.Text("无法连接本地资源服务。请重新打开工作室。若仍然失败，请复制诊断信息。", "Could not connect to the local service. Reopen Studio. If the problem persists, copy the diagnostics.");
            ui.Post(delegate
            {
                ready.TrySetException(new InvalidOperationException(reason));
            }, null);
        }

        internal void Show()
        {
            if (stopped) return;
            visible = true;
            UpdateBounds();
            Focus();
        }

        private void Focus()
        {
            if (!stopped && visible && owner != null && Form.ActiveForm == owner
                && owner.WindowState != FormWindowState.Minimized)
                controller.MoveFocus(CoreWebView2MoveFocusReason.Programmatic);
        }

        private void UpdateBounds()
        {
            if (stopped || controller == null) return;
            bool minimized = owner != null && owner.WindowState == FormWindowState.Minimized;
            if (owner != null && !minimized) controller.Bounds = owner.Viewport;
            controller.IsVisible = visible && !minimized;
            SendState();
        }

        internal void SendState()
        {
            if (stopped || !ready.Task.IsCompleted || controller == null) return;
            Send(new {
                action = "state",
                fullscreen,
                maximized = owner != null && owner.WindowState == FormWindowState.Maximized,
                dpi = (int)Math.Round(controller.RasterizationScale * 96)
            });
        }

        private void Send(object response)
        {
            if (!stopped && web != null && Allowed(web.Source))
                web.PostWebMessageAsJson(json.Serialize(response));
        }

        private void Receive(object sender, CoreWebView2WebMessageReceivedEventArgs e)
        {
            if (stopped || !Allowed(e.Source) || !Allowed(web.Source)) return;
            Request request;
            try { request = json.Deserialize<Request>(e.WebMessageAsJson); }
            catch (Exception) { return; }
            if (request == null) return;
            switch (request.action)
            {
                case "state": SendState(); break;
                case "language":
                    if (Language.Save(request.title)) Send(request.Reply(new[] { Language.Choice }, ""));
                    else Send(request.Reply(new string[0], Language.Text("无法保存语言设置，请检查工作区。", "Could not save language. Check workspace permissions.")));
                    break;
                case "reveal": Reveal(request); break;
                case "drop":
                    try
                    {
                        var paths = new List<string>();
                        foreach (object item in e.AdditionalObjects)
                        {
                            var file = item as CoreWebView2File;
                            if (file != null && !String.IsNullOrWhiteSpace(file.Path)
                                && Path.IsPathRooted(file.Path) && File.Exists(file.Path)) paths.Add(file.Path);
                        }
                        Send(request.Reply(paths.ToArray(), paths.Count == 0 ? Language.Text("没有可用的本地文件路径。", "No local files available.") : ""));
                    }
                    catch (Exception err) { Send(request.Reply(new string[0], err.Message)); }
                    break;
                case "pick":
                case "save":
                case "folder":
#if AUDIT
                    if (owner == null && request.action == "pick" && Audit.Current != null &&
                        String.Equals(e.Source, web.Source, StringComparison.Ordinal))
                    {
                        Send(Audit.Current.Pick(request));
                        break;
                    }
#endif
                    if (owner == null || dialogOpen) { Send(request.Reply(new string[0], "")); break; }
                    dialogOpen = true;
                    // Defer modal dialogs outside WebView2's callback to avoid COM re-entry.
                    ui.Post(delegate
                    {
                        try
                        {
                            if (!stopped) Send(FileDialogs.Show(owner, request));
                        }
                        finally { dialogOpen = false; }
                    }, null);
                    break;
                case "maximize":
                case "minimize":
                case "drag":
                case "close":
                    if (owner != null) ui.Post(delegate
                    {
                        if (!stopped) owner.WindowAction(request.action);
                    }, null);
                    break;
            }
        }

        internal void Suspend()
        {
            if (stopped) return;
            stopped = true;
            if (owner != null && fullscreen) owner.SetFullscreen(false);
            fullscreen = false;
            if (controller != null)
            {
                try { controller.IsVisible = false; }
                catch (InvalidOperationException) { }
                catch (COMException) { }
            }
        }

        public void Dispose()
        {
            Suspend();
            if (controller == null) return;
            try { controller.Close(); }
            catch (InvalidOperationException) { }
            catch (COMException) { }
            controller = null;
            web = null;
        }
    }
}
