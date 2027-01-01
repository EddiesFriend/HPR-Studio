using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

namespace HprStudio
{
    // Runs before starting either writer. Early failures must not fall back to
    // creating a log, browser profile or database in the rejected location.
    internal static class Workspace
    {
        internal static string Check(string root)
        {
            var chain = new Stack<DirectoryInfo>();
            for (var part = new DirectoryInfo(root); part != null; part = part.Parent)
                chain.Push(part);
            foreach (var part in chain) CheckDirectory(part.FullName, false);
            string data = Path.Combine(root, "workspace");
            CheckDirectory(data, true);
            CheckDirectory(Path.Combine(data, "webview2"), true);
            CheckDirectory(Path.Combine(data, "logs"), true);
            return data;
        }

        private static void CheckDirectory(string folder, bool optional)
        {
            FileAttributes attrs;
            try { attrs = File.GetAttributes(folder); }
            catch (DirectoryNotFoundException) { if (optional) return; throw; }
            catch (FileNotFoundException) { if (optional) return; throw; }
            if ((attrs & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                throw new InvalidOperationException(Language.Text("工作室及工作区需使用独立目录，请勿通过链接或重定向打开。", "Open the app and workspace from a local folder without links or redirection."));
            const string game = "NFS11Remastered.exe";
            if (File.Exists(Path.Combine(folder, game)) ||
                (File.Exists(Path.Combine(folder, "manifest.json")) &&
                    (File.Exists(Path.Combine(folder, "verified.json")) || File.Exists(Path.Combine(folder, "game", game)))))
                throw new InvalidOperationException(Language.Text("请将完整的 HPR Studio 文件夹移到游戏安装目录和接管备份以外，再打开工作室。", "Move the full HPR Studio folder outside the game installation and backup folders before opening it."));
        }
    }

    // The engine issues a fresh capability on stdout. Never print it in a log.
    internal sealed class Endpoint
    {
        internal readonly string Address;
        internal readonly string Origin;
        private static readonly Regex Handshake = new Regex(
            @"\Ahttp://127\.0\.0\.1:([1-9][0-9]{0,4})/[A-Za-z0-9_-]{32,}/\z",
            RegexOptions.CultureInvariant);

        internal Endpoint(string line)
        {
            Uri uri;
            if (String.IsNullOrEmpty(line))
                throw new InvalidOperationException(Language.Text("资源服务在就绪前退出。请检查程序文件和工作区权限。", "The local service exited before startup. Check the app files and workspace permissions."));
            if (!Handshake.IsMatch(line) || !Uri.TryCreate(line, UriKind.Absolute, out uri)
                || uri.Port <= 0 || uri.Port > 65535)
                throw new InvalidOperationException(Language.Text("资源服务没有返回有效的本地地址。请核对程序和引擎版本。", "Invalid local service address. Check the app and engine versions."));
            Address = uri.AbsoluteUri;
            Origin = uri.GetLeftPart(UriPartial.Authority);
        }

        internal bool Contains(string address)
        {
            if (String.IsNullOrEmpty(address) || !address.StartsWith(Address, StringComparison.Ordinal))
                return false;
            Uri uri;
            if (!Uri.TryCreate(address, UriKind.Absolute, out uri)
                || !uri.AbsoluteUri.StartsWith(Address, StringComparison.Ordinal)) return false;
            string path = Uri.UnescapeDataString(address.Split('?', '#')[0]);
            return path.IndexOf('\\') < 0 && path.IndexOf('\0') < 0
                && !("/" + path + "/").Contains("/../");
        }
    }

    internal sealed class Engine : IDisposable
    {
        private readonly TaskCompletionSource<string> first = new TaskCompletionSource<string>();
        private readonly TaskCompletionSource<bool> stdoutEnd = new TaskCompletionSource<bool>();
        private readonly TaskCompletionSource<bool> stderrEnd = new TaskCompletionSource<bool>();
        private readonly Queue<string> errors = new Queue<string>();
        private Process child;
        private bool inputClosed;
        internal Task<int> Exit { get; private set; }

        internal string Diagnostics
        {
            get { lock (errors) return String.Join(Environment.NewLine, errors); }
        }

        internal async Task<Endpoint> StartAsync(string root)
        {
            string exe = Path.Combine(root, "engine", "HprEngine.exe");
            string args = "";
            if (!File.Exists(exe))
            {
#if AUDIT
                exe = Path.Combine(root, "runtime-env", "Scripts", "python.exe");
                args = "-m hpr.server";
                if (!File.Exists(exe) || !File.Exists(Path.Combine(root, "hpr", "server.py")))
#endif
                    throw new FileNotFoundException(Language.Text("未找到 engine\\HprEngine.exe。请将完整程序包解压到同一目录。", "Missing engine\\HprEngine.exe. Extract the entire package into a single folder."));
            }
            var info = new ProcessStartInfo(exe, args)
            {
                WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardInput = true, RedirectStandardOutput = true,
                RedirectStandardError = true, StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            info.EnvironmentVariables["PYTHONUTF8"] = "1";
            info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            info.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
            info.EnvironmentVariables.Remove("PYTHONPATH");
            info.EnvironmentVariables.Remove("PYTHONHOME");

            child = new Process { StartInfo = info };
            child.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data == null) stdoutEnd.TrySetResult(true);
                first.TrySetResult(e.Data);
            };
            child.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data == null) stderrEnd.TrySetResult(true);
                if (String.IsNullOrEmpty(e.Data)) return;
                lock (errors)
                {
                    if (errors.Count >= 24) errors.Dequeue();
                    errors.Enqueue(Log.Redact(e.Data.Substring(0, Math.Min(800, e.Data.Length))));
                }
            };
            if (!child.Start()) throw new InvalidOperationException(Language.Text("未能启动本地资源服务。", "Could not start the local service."));
            Exit = Task.Run(delegate
            {
                // Wait indefinitely for the engine itself. The parameterless .NET
                // overload also waits for pipes a separately launched app may
                // have inherited. Bound only that post-exit pipe drain.
                while (!child.WaitForExit(60000)) { }
                int code = child.ExitCode;
                Task.WaitAll(new Task[] { stdoutEnd.Task, stderrEnd.Task }, 500);
                first.TrySetResult(null);
                return code;
            });
            child.BeginOutputReadLine();
            child.BeginErrorReadLine();
            return new Endpoint(await first.Task);
        }

        // The engine drains in-flight writes on EOF. Never terminate it on a timer.
        internal void CompleteInput()
        {
            if (child == null || inputClosed) return;
            inputClosed = true;
            try { child.StandardInput.Close(); }
            catch (InvalidOperationException) { }
            catch (IOException) { }
        }

        public void Dispose()
        {
            CompleteInput();
            if (child != null) child.Dispose();
        }
    }

    internal static class Log
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct FileInfoByHandle
        {
            public FileAttributes Attributes;
            public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Updated;
            public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [DllImport("kernel32.dll")]
        private static extern bool GetFileInformationByHandle(SafeFileHandle handle, out FileInfoByHandle info);

        private static FileStream OpenLog(string path)
        {
            try
            {
                if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException(Language.Text("日志路径已重定向", "The log path is redirected."));
            }
            catch (FileNotFoundException) { }
            var stream = new FileStream(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read);
            FileInfoByHandle info;
            if (GetFileInformationByHandle(stream.SafeFileHandle, out info) && info.Links == 1)
                return stream;
            stream.Dispose();
            throw new IOException(Language.Text("日志文件链接异常", "Unexpected log file link."));
        }

        private static readonly Regex LocalSession = new Regex(
            @"http://127\.0\.0\.1(?::\d+)?/[a-zA-Z0-9_\-]{32,}", RegexOptions.CultureInvariant);

        internal static string Redact(string text)
        {
            return LocalSession.Replace(text ?? "", "http://127.0.0.1/[session]");
        }

        internal static void Record(string text)
        {
            try
            {
                string root = AppDomain.CurrentDomain.BaseDirectory;
                string folder = Path.Combine(Workspace.Check(root), "logs");
                Directory.CreateDirectory(folder);
                Workspace.Check(root);
                string path = Path.Combine(folder, "native.log");
                string line = DateTimeOffset.Now.ToString("o") + "  " + Redact(text) + Environment.NewLine;
                using (var current = OpenLog(path))
                {
                    if (current.Length >= 256 * 1024)
                    {
                        using (var previous = OpenLog(path + ".previous"))
                        {
                            previous.SetLength(0);
                            current.CopyTo(previous);
                            previous.Flush(true);
                        }
                        current.SetLength(0);
                    }
                    byte[] bytes = Encoding.UTF8.GetBytes(line);
                    current.Seek(0, SeekOrigin.End);
                    current.Write(bytes, 0, bytes.Length);
                }
            }
            catch (Exception) { /* Never mask an unwritable workspace error with another one. */ }
        }
    }
}
