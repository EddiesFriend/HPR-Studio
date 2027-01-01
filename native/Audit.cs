// Compiled only by build.ps1 -Dev. No TCP listener or remote debugger.
#if AUDIT
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Microsoft.Web.WebView2.Core;

namespace HprStudio
{
    internal sealed class Audit
    {
        public class View
        {
            public int width { get; set; }
            public int height { get; set; }
            public int scale { get; set; }
            public int timeout { get; set; }
        }
        public sealed class Plan : View
        {
            public string output { get; set; }
            public Step[] steps { get; set; }
        }
        public sealed class Step : View
        {
            public object pick { get; set; }
            public bool escape { get; set; }
            public bool gesture { get; set; }
            public string wait { get; set; }
            public string js { get; set; }
            public int delay { get; set; }
            public string shot { get; set; }
            public string splash { get; set; }
        }
        public sealed class Evaluation
        {
            public bool ok { get; set; }
            public object value { get; set; }
            public string error { get; set; }
        }
        public sealed class Problem
        {
            public string action { get; set; }
            public string message { get; set; }
        }

        internal static Audit Current { get; private set; }
        private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = 8388608 };
        private readonly List<string> errors = new List<string>();
        private readonly List<object> steps = new List<object>();
        private readonly AuditPicker picker = new AuditPicker();
        private readonly HashSet<string> images = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private readonly Stopwatch elapsed = Stopwatch.StartNew();
        private readonly Plan plan;
        private readonly string output;
        private CoreWebView2Controller view;
        private CoreWebView2 web;
        private int width = 1280, height = 720, scale = 100, index;
        private string version;
        private string rejectedPick;
        private bool failed;
        private Action publishState;
        private Action exitFullscreen;
        internal static void Load(string path)
        {
            Current = new Audit(Path.GetFullPath(path));
        }

        private Audit(string path)
        {
            plan = json.Deserialize<Plan>(File.ReadAllText(path, Encoding.UTF8));
            if (plan == null || String.IsNullOrWhiteSpace(plan.output) || plan.steps == null
                || plan.steps.Length == 0) throw new InvalidDataException("Specify audit output and steps.");
            output = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(path), plan.output));
            Directory.CreateDirectory(output);
        }

        internal object Pick(Request request)
        {
            try { return picker.Consume(request, index); }
            catch (Exception error)
            {
                rejectedPick = Log.Redact(error.Message);
                errors.Add(rejectedPick);
                return request.Reply(new string[0], rejectedPick);
            }
        }

        internal async Task BindAsync(CoreWebView2Controller controller, string runtimeVersion, Action refreshState, Action escape)
        {
            version = runtimeVersion;
            publishState = refreshState;
            exitFullscreen = escape;
            view = controller;
            web = view.CoreWebView2;
            view.ShouldDetectMonitorScaleChanges = false;
            Resize(plan);
            web.Settings.AreDefaultScriptDialogsEnabled = false;
            web.WebMessageReceived += (s, e) =>
            {
                if (e.Source != web.Source) return;
                try
                {
                    var message = json.Deserialize<Problem>(e.WebMessageAsJson);
                    if (message != null && message.action == "__auditError" && errors.Count < 100)
                        errors.Add(Log.Redact(message.message));
                }
                catch (Exception) { }
            };
            await web.AddScriptToExecuteOnDocumentCreatedAsync(@"(() => {
              const report = (kind, text) => chrome.webview.postMessage({
                action:'__auditError', message:(kind+': '+text).slice(0,4096)
              });
              addEventListener('error',event => {
                if (event instanceof ErrorEvent) report('error',event.error?.stack||event.message)
              },true);
              addEventListener('unhandledrejection',event => report('rejection',
                event.reason?.stack||String(event.reason)));
              const original = console.error.bind(console);
              console.error = (...args) => {
                report('console.error',args.map(arg=>arg?.stack||String(arg)).join(' '));
                original(...args);
              };
            })();");
        }

        private void Resize(View dimensions)
        {
            if (dimensions.width != 0) width = dimensions.width;
            if (dimensions.height != 0) height = dimensions.height;
            if (dimensions.scale != 0) scale = dimensions.scale;
            if (width < 480 || width > 8192 || height < 270 || height > 4320 ||
                (long)width * height > 24000000 || scale < 75 || scale > 300)
                throw new InvalidDataException("Invalid audit viewport dimensions or scale.");
            view.Bounds = new Rectangle(0, 0, width, height);
            view.RasterizationScale = scale / 100.0;
            publishState();
        }

        private static async Task Limit(Task operation, int timeout)
        {
            if (await Task.WhenAny(operation, Task.Delay(timeout)) != operation)
                throw new TimeoutException("Audit step exceeded " + timeout + " ms.");
            await operation;
        }

        // ExecuteScriptAsync doesn't await Promises. Hold the serialized result in
        // a per-invocation slot, so a rejected Promise or cyclic result fails the step.
        private async Task<object> Evaluate(string body, bool gesture = false)
        {
            string slot = "__hpr" + Guid.NewGuid().ToString("N");
            string run = "(()=>{window." + slot + "=null;(async()=>{\n" + body +
                "\n})().then(v=>{window." + slot + "=JSON.stringify({ok:true,value:v??null})})" +
                ".catch(e=>{window." + slot + "=JSON.stringify({ok:false,error:e?.stack||String(e)})});return true})()";
            if (gesture)
            {
                // A hidden HWND cannot take focus. Only this explicit dev-only step
                // asks the embedded view for transient user activation.
                view.MoveFocus(CoreWebView2MoveFocusReason.Programmatic);
                await Task.Delay(75);
            }
            var start = await web.ExecuteScriptWithResultAsync(run);
            if (!start.Succeeded) throw new InvalidDataException(start.Exception.Message);
            string value;
            while ((value = await web.ExecuteScriptAsync("window." + slot)) == "null")
                await Task.Delay(45);
            await web.ExecuteScriptAsync("delete window." + slot);
            var result = json.Deserialize<Evaluation>(json.Deserialize<string>(value));
            if (!result.ok) throw new InvalidOperationException(result.error);
            return result.value;
        }

        private async Task Settle()
        {
            string conditions = String.Format(System.Globalization.CultureInfo.InvariantCulture,
                "Math.abs(devicePixelRatio-{0}/100)<0.01 && Math.abs(innerWidth*devicePixelRatio-{1})<=2" +
                " && Math.abs(innerHeight*devicePixelRatio-{2})<=2", scale, width, height);
            await Evaluate("while(!(" + conditions +
                ")){await new Promise(r=>setTimeout(r,35))} await document.fonts.ready;");
            await Task.Delay(120);
        }

        private async Task<object> Capture(Step step)
        {
            string name = step.shot;
            if (!name.EndsWith(".png", StringComparison.OrdinalIgnoreCase)) name += ".png";
            if (name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || !images.Add(name))
                throw new InvalidDataException("Provide a unique PNG base name.");
            string target = Path.Combine(output, name);
            if (step.splash != null)
            {
                using (var painter = new Welcome())
                using (var bitmap = new Bitmap(width, height))
                using (var g = Graphics.FromImage(bitmap))
                {
                    if (step.splash == "error") painter.Failure = "未找到 engine\\HprEngine.exe。请将完整程序包解压到同一目录。";
                    else if (step.splash == "closing") { painter.Status = "正在等待本地资源任务完成"; painter.Closing = true; }
                    else if (step.splash != "loading") throw new InvalidDataException("Invalid splash state.");
                    painter.Draw(g, bitmap.Size, scale / 100f, 810);
                    bitmap.Save(target, ImageFormat.Png);
                }
                return new { width, height };
            }
            using (var stream = new MemoryStream())
            {
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, stream);
                stream.Position = 0;
                using (var bitmap = Image.FromStream(stream))
                {
                    // Fractional CSS pixels can expand a backing surface by one physical
                    // pixel. Preserve genuine compositor bytes without cropping or resampling.
                    int rounding = (int)Math.Ceiling(scale / 100.0) - 1;
                    if (Math.Abs(bitmap.Width - width) > rounding || Math.Abs(bitmap.Height - height) > rounding)
                        throw new InvalidDataException("WebView2 captured " + bitmap.Width + " by " + bitmap.Height);
                    File.WriteAllBytes(target, stream.ToArray());
                    return new { width = bitmap.Width, height = bitmap.Height };
                }
            }
        }

        private async Task DoStep(Step step)
        {
            long start = elapsed.ElapsedMilliseconds;
            if (step == null) throw new InvalidDataException("An audit step cannot be null.");
            if (step.pick != null) picker.Arm(step.pick, index);
            if (step.width != 0 || step.height != 0 || step.scale != 0)
            {
                Resize(step);
                await Settle();
            }
            if (step.wait != null)
                await Evaluate("while(!(await (" + step.wait + "))){await new Promise(r=>setTimeout(r,60))}");
            object value = null;
            if (step.js != null) value = await Evaluate(step.js, step.gesture);
            if (step.escape) exitFullscreen();
            if (step.delay > 0) await Task.Delay(step.delay);
            object png = String.IsNullOrEmpty(step.shot) ? null : await Capture(step);
            object actual = json.DeserializeObject(await web.ExecuteScriptAsync(
                "({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,visibility:document.visibilityState," +
                "scrollWidth:document.documentElement.scrollWidth,scrollHeight:document.documentElement.scrollHeight})"));
            steps.Add(new { index, width, height, scale, actual, png, value, step.shot, step.splash,
                fullscreen = web.ContainsFullScreenElement, step.escape, step.gesture,
                tookMs = elapsed.ElapsedMilliseconds - start });
        }

        internal async Task RunAsync()
        {
            try
            {
                int timeout = plan.timeout > 0 ? plan.timeout : 30000;
                await Limit(Settle(), timeout);
                foreach (Step step in plan.steps)
                {
                    if (failed) return;
                    index++;
                    await Limit(DoStep(step), step != null && step.timeout > 0 ? step.timeout : timeout);
                    if (failed) return;
                    if (rejectedPick != null) throw new InvalidDataException(rejectedPick);
                    Report(false, null);
                }
                await Task.Delay(60);
                if (failed) return;
                picker.Complete();
                if (errors.Count > 0) throw new InvalidOperationException("Page reported " + errors.Count + " errors.");
                Report(true, null);
            }
            finally { picker.Dispose(); }
        }

        internal void Fail(string detail)
        {
            if (failed) return;
            failed = true;
            try { Report(false, detail); }
            catch (Exception error)
            {
                // An oversized or deeply nested JS return value must not hide
                // the failed step behind the previous report.
                Log.Record(error.ToString());
                try
                {
                    steps.Clear();
                    Report(false, (detail ?? "") + " (Audit details exceed the report limit.)");
                }
                catch (Exception retry) { Log.Record(retry.ToString()); }
            }
            finally { picker.Dispose(); }
        }

        private void Report(bool ok, string failure)
        {
            string report = Log.Redact(json.Serialize(new { ok, failure, index, version, steps, errors,
                picks = picker.Receipts,
                host = "WebView2 HWND_MESSAGE", totalMs = elapsed.ElapsedMilliseconds }));
            File.WriteAllText(Path.Combine(output, "report.json"), report, new UTF8Encoding(false));
        }
    }
}
#endif
