// Explicit --audit only. No picker automation, interception or path API in a release build.
#if AUDIT
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Microsoft.Win32.SafeHandles;

namespace HprStudio
{
    // Only plans can supply a selection. A web message cannot supply, alter or inspect
    // the pending paths. Each selection must be consumed by a single matching dialog.
    internal sealed class AuditPicker : IDisposable
    {
        private const int MiB = 1048576, MaxPaths = 16, MaxInputs = 64;
        private const long MaxTotalBytes = 4096L * MiB;
        private static readonly string Project = ProjectFromSource();
        private static readonly string Inputs = Path.Combine(Project, @"tmp\ui-inputs") + "\\";
        private static readonly string Exports = Path.Combine(Program.Root, @"workspace\exports") + "\\";
        private static readonly Regex Product = new Regex(
            @"\AHPR-映射-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}\.json\z", RegexOptions.CultureInvariant);
        private static readonly Regex Reserved = new Regex(
            @"\A(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:LPT|COM)[0-9¹²³])(?:\s*\.|\z)",
            RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);
        private static readonly HashSet<string> Images = new HashSet<string>(
            ".png .jpg .jpeg .gif .webp .bmp .tif .tiff .dds .tga .bin .bndl".Split(' '));
        private static readonly HashSet<string> Movies = new HashSet<string>(
            ".bik .bk2 .mp4 .m4v .mov .mkv .webm .avi .wmv .mpg .mpeg .ts .mts".Split(' '));
        private readonly List<IDisposable> pins = new List<IDisposable>();
        private readonly HashSet<string> opened = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        internal readonly List<object> Receipts = new List<object>();
        private long bytes;
        private string[] pending;
        private int armedAt;

        // The source root is fixed by the compiler. Neither JSON nor the web page can
        // change it. An isolated -OutDir still uses the source tree's tmp/ui-inputs.
        private static string ProjectFromSource([CallerFilePath] string source = "")
        {
            if (!Regex.IsMatch(source, @"\A[A-Za-z]:\\") ||
                Path.GetFileName(source) != "AuditPicker.cs")
                throw new InvalidOperationException("Build the audit host using native/build.ps1.");
            source = Char.ToUpperInvariant(source[0]) + source.Substring(1);
            return Path.GetDirectoryName(Path.GetDirectoryName(source));
        }

        private static void Check(bool ok, string reason)
        {
            if (!ok) throw new InvalidDataException("Audit pick: " + reason);
        }

        private static bool Under(string candidate, string prefix)
        {
            return candidate.StartsWith(prefix, StringComparison.OrdinalIgnoreCase);
        }

        private static string Local(string raw)
        {
            Check(!String.IsNullOrWhiteSpace(raw) && raw.Length < 260, "invalid path");
            string path = raw.Replace('/', '\\');
            if (Under(path, @"tmp\ui-inputs\")) path = Path.Combine(Project, path);
            else if (Under(path, @"workspace\exports\")) path = Path.Combine(Program.Root, path);
            bool map = Under(path, Exports);
            Check(Regex.IsMatch(path, @"\A[A-Za-z]:\\") && path.Length < 260 &&
                  (map || Under(path, Inputs)), "outside the selected input folders");
            string tail = path.Substring(map ? Exports.Length : Inputs.Length);
            var parts = tail.Split('\\');
            Check(parts.Length <= 8, "too many subdirectories");
            foreach (string part in parts)
                Check(!String.IsNullOrWhiteSpace(part) && part.IndexOfAny(Path.GetInvalidFileNameChars()) < 0
                      && part == part.TrimEnd('.', ' ') && !Reserved.IsMatch(part), "unsafe path component");
            string suffix = Path.GetExtension(tail).ToLowerInvariant();
            Check(map ? Product.IsMatch(tail) : Images.Contains(suffix) || Movies.Contains(suffix),
                  "unsupported extension or export name");
            Check(String.Equals(path, Path.GetFullPath(path), StringComparison.Ordinal),
                  "use a canonical path");
            return path;
        }

        internal void Arm(object value, int step)
        {
            Check(pending == null, "the last selection was not consumed");
            IList values = value is string ? new object[] { value } : value as IList;
            Check(values != null && values.Count > 0 && values.Count <= MaxPaths, "provide 1 to 16 files");
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var selected = new List<string>();
            foreach (object item in values)
            {
                string path = Local(item as string);
                Check(seen.Add(path), "duplicate path");
                if (opened.Add(path))
                {
                    Check(opened.Count <= MaxInputs, "more than 64 distinct inputs");
                    Pin(path);
                }
                selected.Add(path);
            }
            armedAt = step;
            pending = selected.ToArray();
        }

        private static bool AllowedByFilter(string path, string filter)
        {
            if (String.IsNullOrWhiteSpace(filter)) return true;
            var fields = filter.Split('|');
            if (fields.Length < 2 || fields.Length % 2 != 0) return false;
            string pattern = "*" + Path.GetExtension(path);
            for (int i = 1; i < fields.Length; i += 2)
                foreach (string entry in fields[i].Split(';'))
                {
                    string value = entry.Trim();
                    if (value == "*.*" || value == "*" ||
                        String.Equals(value, pattern, StringComparison.OrdinalIgnoreCase) ||
                        String.Equals(value, Path.GetFileName(path), StringComparison.OrdinalIgnoreCase)) return true;
                }
            return false;
        }

        internal object Consume(Request request, int step)
        {
            Check(request.action == "pick", "only a pick request can consume this selection");
            if (pending == null) return request.Reply(new string[0], "");
            string[] selected = pending;
            pending = null;
            Check(request.multiple || selected.Length == 1, "multiple files require multiple:true");
            var names = new List<string>();
            foreach (string path in selected)
            {
                Check(AllowedByFilter(path, request.filter), "selection does not match the dialog filter");
                names.Add(Path.GetFileName(path));
            }
            Receipts.Add(new { armedAt, consumedAt = step, names });
            return request.Reply(selected, "");
        }

        internal void Complete()
        {
            Check(pending == null, "no pick request consumed the selection from step " + armedAt);
        }

        // Keep the entire chain pinned until the audit finishes. A normal Read-only
        // consumer (the engine) is still free to open the media after the JS callback.
        private void Pin(string path)
        {
            string current = path.Substring(0, 3);
            var drive = new DriveInfo(current);
            Check(drive.DriveType == DriveType.Fixed || drive.DriveType == DriveType.Removable, "not a local drive");
            foreach (string part in path.Substring(3).Split('\\'))
            {
                current = Path.Combine(current, part);
                bool file = current.Length == path.Length;
                const uint attributes = 0x80, read = 0x80000000, openExisting = 3;
                const uint reparsePoint = 0x00200000, backupSemantics = 0x02000000;
                var handle = CreateFileW(current, file ? read : attributes,
                    file ? FileShare.Read : FileShare.ReadWrite, IntPtr.Zero, openExisting,
                    reparsePoint | (file ? 0u : backupSemantics), IntPtr.Zero);
                pins.Add(handle);
                HandleInfo info;
                if (handle.IsInvalid || !GetFileInformationByHandle(handle, out info))
                    throw new IOException("Audit pick: missing, unreadable or in use");
                const FileAttributes unsupported = FileAttributes.ReparsePoint | FileAttributes.Device | FileAttributes.Offline;
                Check((info.Attributes & unsupported) == 0 && ((info.Attributes & FileAttributes.Directory) != 0) != file
                      && (!file || info.Links == 1), "link or non-regular path");
                var final = new StringBuilder(512);
                uint size = GetFinalPathNameByHandleW(handle, final, (uint)final.Capacity, 0);
                Check(size > 0 && size < final.Capacity &&
                      String.Equals(final.ToString(), @"\\?\" + current, StringComparison.OrdinalIgnoreCase),
                      "redirected path");
                if (!file) continue;
                var stream = new FileStream(handle, FileAccess.Read);
                pins.Add(stream);
                string ext = Path.GetExtension(path).ToLowerInvariant();
                long limit = ext == ".json" ? 32L * MiB : Images.Contains(ext) ? 256L * MiB : 2048L * MiB;
                Check(stream.Length >= 12 && stream.Length <= limit &&
                      stream.Length <= MaxTotalBytes - bytes, "empty, undersized or oversized file");
                bytes += stream.Length;
                if (ext == ".json") CheckMap(stream);
                else Check(HasMediaEnvelope(stream, ext), "media signature does not match its extension");
            }
        }

        private static void CheckMap(FileStream stream)
        {
            using (var reader = new StreamReader(stream, new UTF8Encoding(false, true), false, 4096, true))
            {
                var serializer = new JavaScriptSerializer { MaxJsonLength = 32 * MiB, RecursionLimit = 64 };
                var map = serializer.DeserializeObject(reader.ReadToEnd()) as IDictionary;
                Check(map != null && (map["schema"] as string) == "hpr-studio.map/1" &&
                      map["created"] is string && map["notes"] is IDictionary && map["inventory"] is IList &&
                      map["events"] is IList, "invalid Studio map");
            }
        }

        // Bounded type identification only. The real media decoders in the engine
        // still have to open the input and check its size, dimensions and contents.
        private static bool HasMediaEnvelope(FileStream stream, string ext)
        {
            var h = new byte[(int)Math.Min(stream.Length, 512L)];
            if (stream.Read(h, 0, h.Length) != h.Length) return false;
            string sig = Encoding.ASCII.GetString(h);
            string four = sig.Substring(0, 4);
            switch (ext)
            {
                case ".bin": case ".bndl":
                    // The DEV harness only routes bounded PC bnd2 texture packages.
                    // Full structural and target checks stay in the real engine.
                    return h.Length >= 256 && four=="bnd2" && BitConverter.ToUInt32(h,4)==3 &&
                           BitConverter.ToUInt32(h,8)==1 && BitConverter.ToUInt32(h,20)==48 &&
                           BitConverter.ToUInt32(h,16)==(ext==".bin" ? 3u : 1u) &&
                           BitConverter.ToUInt32(h,32)<=stream.Length && stream.Length<=33554432;
                case ".png":
                    return h.Length >= 45 && BitConverter.ToString(h,0,16) ==
                        "89-50-4E-47-0D-0A-1A-0A-00-00-00-0D-49-48-44-52" &&
                        Ends(stream, "00-00-00-00-49-45-4E-44-AE-42-60-82", 12);
                case ".jpg": case ".jpeg":
                    return h.Length >= 24 && h[0] == 255 && h[1] == 216 && h[2] == 255 && Ends(stream,"FF-D9",2);
                case ".gif":
                    return h.Length >= 26 && (sig.Substring(0,6) == "GIF89a" || sig.Substring(0,6) == "GIF87a")
                        && Ends(stream, "3B", 1);
                case ".bmp": return h.Length >= 54 && sig.Substring(0,2) == "BM" && BitConverter.ToUInt32(h,2)==stream.Length;
                case ".webp": return h.Length >= 24 && four=="RIFF" && sig.Substring(8,4)=="WEBP" &&
                                       BitConverter.ToUInt32(h,4)+8L==stream.Length;
                case ".tiff": case ".tif": return four=="II*\0" || four=="MM\0*";
                case ".dds": return h.Length>128 && four=="DDS " && BitConverter.ToUInt32(h,4)==124;
                case ".tga": return h.Length>18 && h[1]<=1 && Array.IndexOf(new byte[]{1,2,3,9,10,11},h[2])>=0 &&
                                    BitConverter.ToUInt16(h,12)>0 && BitConverter.ToUInt16(h,14)>0 &&
                                    Array.IndexOf(new byte[]{8,15,16,24,32},h[16])>=0;
                case ".bik": case ".bk2":
                    return h.Length>=48 && (four=="BIKi" || four=="KB2j") &&
                            BitConverter.ToUInt32(h,4)+8L==stream.Length && BitConverter.ToUInt32(h,8)>0;
                case ".avi": return h.Length>=64 && four=="RIFF" && sig.Substring(8,4)=="AVI ";
                case ".mp4": case ".m4v": case ".mov":
                    if (h.Length<32) return false;
                    string box=sig.Substring(4,4);
                    return box=="ftyp" || (ext==".mov" && (box=="moov" || box=="mdat" || box=="wide"));
                case ".webm": case ".mkv":
                    return h.Length>=48 && BitConverter.ToString(h,0,4)=="1A-45-DF-A3" &&
                        (sig.Contains("webm") || sig.Contains("matroska"));
                case ".wmv": return h.Length>=48 && BitConverter.ToString(h,0,16)=="30-26-B2-75-8E-66-CF-11-A6-D9-00-AA-00-62-CE-6C";
                case ".ts": case ".mts": return h.Length>388 &&
                    ((h[0]==71 && h[188]==71 && h[376]==71) || (h[4]==71 && h[196]==71 && h[388]==71));
                case ".mpg": case ".mpeg":
                    return h.Length>=64 && h[0]==0 && h[1]==0 && h[2]==1 && (h[3]==186 || h[3]==179);
                default: return false;
            }
        }

        private static bool Ends(FileStream stream, string hex, int count)
        {
            var bytes = new byte[count];
            stream.Seek(-count, SeekOrigin.End);
            return stream.Read(bytes, 0, count) == count && BitConverter.ToString(bytes) == hex;
        }

        public void Dispose()
        {
            pending = null;
            for (int i = pins.Count - 1; i >= 0; --i) pins[i].Dispose();
            pins.Clear();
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
    }
}
#endif
