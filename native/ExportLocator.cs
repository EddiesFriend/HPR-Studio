using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

namespace HprStudio
{
    // File selection only. No launch verb, command line, shell string or arbitrary directory.
    internal static class ExportLocator
    {
        private const string Stamp = @"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}";
        private static readonly Regex Product = new Regex(
            @"\A(?:installs\\[0-9a-f]{24}\\)?exports\\(?:HPR-映射-" + Stamp +
            @"\.json|HPR-(?:hud|plate|collection|decals)-[0-9a-f]{12}\.hprpack|赛事加载图-" + Stamp + @"\.png|HPR-[0-9]{8}-[0-9]{6}-[0-9a-f]{12}\\manifest\.json)\z", RegexOptions.CultureInvariant);
        private static string Rejected { get { return Language.Text("仅能定位本工作区导出的分享包、素材清单、映射文件或加载图总览。请检查文件是否仍在原位置。", "Only sharing packs, asset manifests, mappings and contact sheets in this workspace can be shown. Check the original location."); } }
        private static string Hidden { get { return Language.Text("离屏验收已核对文件，不会打开文件资源管理器。", "Export checked. File Explorer stays closed during offscreen tests."); } }

        // Keep shell work out of the browser callback. Never dispatch in an HWND_MESSAGE audit.
        internal static Task<string> RevealAsync(string root, string input, bool interactive)
        {
            var done = new TaskCompletionSource<string>();
            var worker = new Thread(delegate()
            {
                try
                {
                    Action<string> select = interactive ? (Action<string>)SelectFile : null;
                    bool valid = WithExport(root, input, select);
                    done.TrySetResult(!valid ? Rejected : interactive ? "" : Hidden);
                }
                catch (Exception error)
                {
                    Log.Record("Reveal " + error.GetType().Name + " " + error.HResult);
                    done.TrySetResult(Language.Text("无法定位导出文件。请检查工作区和文件资源管理器是否可用。", "Cannot locate export. Check the workspace and File Explorer."));
                }
            });
            worker.Name = "HPR export location";
            worker.IsBackground = true;
            worker.SetApartmentState(ApartmentState.STA);
            worker.Start();
            return done.Task;
        }

        internal static bool WithExport(string root, string input, Action<string> onValid)
        {
            if (String.IsNullOrWhiteSpace(input) || input.Length >= 260 ||
                !Regex.IsMatch(root, @"\A[A-Za-z]:\\")) return false;
            string workspace = Path.GetFullPath(Path.Combine(root, "workspace")) + @"\";
            // Only an exact relative product name can reach any filesystem API.
            if (!input.StartsWith(workspace, StringComparison.OrdinalIgnoreCase)) return false;
            string relative = input.Substring(workspace.Length);
            if (!Product.IsMatch(relative)) return false;
            string target = workspace + relative;
            if (!String.Equals(target, Path.GetFullPath(target), StringComparison.Ordinal)) return false;
            string current = target.Substring(0, 3);
            var drive = new DriveInfo(current);
            if (drive.DriveType != DriveType.Fixed && drive.DriveType != DriveType.Removable) return false;

            var pins = new List<SafeFileHandle>();
            try
            {
                // Deny rename/deletion on the entire chain until the selection API returns.
                foreach (var part in target.Substring(3).Split('\\'))
                {
                    current = Path.Combine(current, part);
                    bool file = current.Length == target.Length;
                    const uint attributes = 0x80, read = 0x80000000, openExisting = 3;
                    const uint openReparsePoint = 0x00200000, backupSemantics = 0x02000000;
                    var handle = CreateFileW(current, file ? read : attributes,
                        file ? FileShare.Read : FileShare.ReadWrite, IntPtr.Zero, openExisting,
                        openReparsePoint | (file ? 0u : backupSemantics), IntPtr.Zero);
                    pins.Add(handle);
                    HandleInfo info;
                    if (handle.IsInvalid || !GetFileInformationByHandle(handle, out info)) return false;
                    const FileAttributes unsupported = FileAttributes.ReparsePoint |
                        FileAttributes.Device | FileAttributes.Offline;
                    if ((info.Attributes & unsupported) != 0 ||
                        ((info.Attributes & FileAttributes.Directory) != 0) == file ||
                        (file && info.Links != 1)) return false;
                    var canonical = new StringBuilder(512);
                    uint size = GetFinalPathNameByHandleW(handle, canonical, (uint)canonical.Capacity, 0);
                    if (size == 0 || size >= canonical.Capacity ||
                        !String.Equals(canonical.ToString(), @"\\?\" + current,
                                        StringComparison.OrdinalIgnoreCase)) return false;
                }
                using (var stream = new FileStream(pins[pins.Count - 1], FileAccess.Read))
                {
                    if (target.EndsWith(".hprpack", StringComparison.Ordinal))
                    {
                        var signature = new byte[4];
                        if (stream.Length < 48 || stream.Length > 128L * 1024 * 1024 ||
                            stream.Read(signature, 0, 4) != 4 || BitConverter.ToUInt32(signature, 0) != 0x04034b50U) return false;
                    }
                    else if (!HasExportEnvelope(stream, target.EndsWith(".png", StringComparison.Ordinal), target.EndsWith(@"\manifest.json", StringComparison.Ordinal))) return false;
                    if (onValid != null) onValid(target);
                    return true;
                }
            }
            finally
            {
                for (int i = pins.Count - 1; i >= 0; --i) pins[i].Dispose();
            }
        }

        // Bounded identification, not content validation or proof of authorship.
        private static bool HasExportEnvelope(FileStream stream, bool image, bool bundle)
        {
            if (stream.Length < 48) return false;
            byte[] buffer = new byte[48];
            if (stream.Read(buffer, 0, buffer.Length) != buffer.Length) return false;
            bool ok = image
                ? BitConverter.ToString(buffer, 0, 16) == "89-50-4E-47-0D-0A-1A-0A-00-00-00-0D-49-48-44-52"
                : bundle ? Regex.IsMatch(Encoding.ASCII.GetString(buffer), @"\A\{\s*""schema""\s*:\s*1,\s*""app""\s*:\s*""HPR Studio""\s*,")
                : Regex.IsMatch(Encoding.ASCII.GetString(buffer), @"\A\{\s*""schema""\s*:\s*""hpr-studio\.map/1""\s*,");
            if (!ok) return false;
            stream.Seek(-12, SeekOrigin.End);
            if (stream.Read(buffer, 0, 12) != 12) return false;
            return image ? BitConverter.ToString(buffer, 0, 12) == "00-00-00-00-49-45-4E-44-AE-42-60-82"
                         : Encoding.ASCII.GetString(buffer, 0, 12).TrimEnd().EndsWith("}", StringComparison.Ordinal);
        }

        private static void SelectFile(string target)
        {
            const uint Sta = 2;
            Marshal.ThrowExceptionForHR(CoInitializeEx(IntPtr.Zero, Sta));
            IntPtr item = IntPtr.Zero;
            try
            {
                Marshal.ThrowExceptionForHR(SHParseDisplayName(target, IntPtr.Zero, out item, 0, IntPtr.Zero));
                if (item == IntPtr.Zero) throw new IOException("No item identifier.");
                // cidl == 0 selects this one absolute PIDL in its parent folder.
                Marshal.ThrowExceptionForHR(SHOpenFolderAndSelectItems(item, 0, IntPtr.Zero, 0));
            }
            finally
            {
                if (item != IntPtr.Zero) Marshal.FreeCoTaskMem(item);
                CoUninitialize();
            }
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct HandleInfo
        {
            internal FileAttributes Attributes;
            internal System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Updated;
            internal uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern SafeFileHandle CreateFileW(string path, uint access, FileShare share,
            IntPtr security, uint creation, uint flags, IntPtr template);
        [DllImport("kernel32.dll")]
        private static extern bool GetFileInformationByHandle(SafeFileHandle file, out HandleInfo info);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern uint GetFinalPathNameByHandleW(SafeFileHandle file, StringBuilder path,
            uint size, uint flags);
        [DllImport("ole32.dll")] private static extern int CoInitializeEx(IntPtr reserved, uint init);
        [DllImport("ole32.dll")] private static extern void CoUninitialize();
        [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern int SHParseDisplayName(string path, IntPtr context, out IntPtr item,
            uint attributes, IntPtr result);
        [DllImport("shell32.dll", ExactSpelling = true)]
        private static extern int SHOpenFolderAndSelectItems(IntPtr item, uint count, IntPtr children, uint flags);
    }
}
