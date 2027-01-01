using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace HprStudio
{
    // A small typed bridge. No arbitrary methods, shell commands, or blind writes.
    internal sealed class Request
    {
        public string action { get; set; }
        public object id { get; set; }
        public string title { get; set; }
        public string filter { get; set; }
        public string filename { get; set; }
        public string path { get; set; }
        public string directory { get; set; }
        public bool multiple { get; set; }
        public double x { get; set; }
        public double y { get; set; }

        internal object Reply(string[] paths, string error)
        {
            return new {
                action, id, x, y, paths, path = paths.Length == 0 ? "" : paths[0],
                cancelled = paths.Length == 0 && String.IsNullOrEmpty(error), error = error ?? ""
            };
        }
    }

    internal static class FileDialogs
    {
        private static string Title(string custom, string defaultTitle)
        {
            return String.IsNullOrWhiteSpace(custom) ? defaultTitle : custom;
        }

        internal static object Show(Form owner, Request request)
        {
            string[] paths = new string[0];
            try
            {
                string directory = request.directory;
                if (String.IsNullOrWhiteSpace(directory) || !Path.IsPathRooted(directory)
                    || !Directory.Exists(directory)) directory = null;
                if (request.action == "folder")
                {
                    string folder = SelectFolder(owner.Handle, Title(request.title, Language.Text("选择文件夹", "Choose a folder")), directory);
                    if (folder != null) paths = new[] { folder };
                }
                else
                {
                    bool save = request.action == "save";
                    using (FileDialog dialog = save
                        ? (FileDialog)new SaveFileDialog { OverwritePrompt = true }
                        : new OpenFileDialog { CheckFileExists = true, Multiselect = request.multiple })
                    {
                        dialog.AutoUpgradeEnabled = true;
                        dialog.Title = Title(request.title, save ? Language.Text("导出文件", "Export file") : Language.Text("选择素材", "Choose assets"));
                        dialog.Filter = Title(request.filter, Language.Text("所有文件|*.*", "All files|*.*"));
                        dialog.RestoreDirectory = true;
                        dialog.CheckPathExists = true;
                        dialog.ValidateNames = true;
                        if (!String.IsNullOrWhiteSpace(request.filename))
                            dialog.FileName = Path.GetFileName(request.filename);
                        if (directory != null) dialog.InitialDirectory = directory;
                        if (dialog.ShowDialog(owner) == DialogResult.OK) paths = dialog.FileNames;
                    }
                }
                return request.Reply(paths, "");
            }
            catch (Exception error)
            {
                return request.Reply(paths, error.Message);
            }
        }

        // Use the Vista+ common item dialog rather than the legacy folder tree.
        private static string SelectFolder(IntPtr owner, string title, string directory)
        {
            const int Cancelled = unchecked((int)0x800704C7);
            const uint PickFolders = 0x20, ForceFileSystem = 0x40, NoChangeDir = 8,
                       PathMustExist = 0x800, FileSystemPath = 0x80058000;
            var dialog = (IFileDialog)new FileOpenDialog();
            IShellItem initial = null, selected = null;
            try
            {
                uint options;
                dialog.GetOptions(out options);
                dialog.SetOptions(options | PickFolders | ForceFileSystem | NoChangeDir | PathMustExist);
                dialog.SetTitle(title);
                if (directory != null)
                {
                    Guid iid = typeof(IShellItem).GUID;
                    if (SHCreateItemFromParsingName(directory, IntPtr.Zero, ref iid, out initial) >= 0)
                        dialog.SetFolder(initial);
                }
                int result = dialog.Show(owner);
                if (result == Cancelled) return null;
                Marshal.ThrowExceptionForHR(result);
                dialog.GetResult(out selected);
                string path;
                selected.GetDisplayName(FileSystemPath, out path);
                return path;
            }
            finally
            {
                if (selected != null) Marshal.ReleaseComObject(selected);
                if (initial != null) Marshal.ReleaseComObject(initial);
                Marshal.ReleaseComObject(dialog);
            }
        }

        [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern int SHCreateItemFromParsingName(string name, IntPtr bindContext,
            ref Guid iid, [MarshalAs(UnmanagedType.Interface)] out IShellItem result);

        [ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")]
        private class FileOpenDialog { }

        [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("42F85136-DB7E-439C-85F1-E4075D135FC8")]
        private interface IFileDialog
        {
            [PreserveSig] int Show(IntPtr owner);
            void SetFileTypes(uint count, IntPtr types);
            void SetFileTypeIndex(uint index);
            void GetFileTypeIndex(out uint index);
            void Advise(IntPtr events, out uint cookie);
            void Unadvise(uint cookie);
            void SetOptions(uint flags);
            void GetOptions(out uint flags);
            void SetDefaultFolder(IShellItem item);
            void SetFolder(IShellItem item);
            void GetFolder(out IShellItem item);
            void GetCurrentSelection(out IShellItem item);
            void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
            void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string name);
            void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
            void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
            void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
            void GetResult(out IShellItem item);
        }

        [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE")]
        private interface IShellItem
        {
            void BindToHandler(IntPtr bindContext, ref Guid bhid, ref Guid iid, out IntPtr result);
            void GetParent(out IShellItem parent);
            void GetDisplayName(uint format, [MarshalAs(UnmanagedType.LPWStr)] out string name);
        }
    }
}
