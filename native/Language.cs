using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace HprStudio
{
    // This setting belongs to the workspace, not to any one game installation.
    // Use the display language, independently of regional and keyboard settings.
    internal static class Language
    {
        [DllImport("kernel32.dll")]
        private static extern ushort GetUserDefaultUILanguage();

        internal static string FromLangId(int langId)
        {
            return (langId & 0x3ff) == 4 ? "zh" : "en";
        }
        internal static readonly string SystemLanguage = FromLangId(GetUserDefaultUILanguage());
        internal static string Choice { get; private set; }
        internal static string Text(string chinese, string english)
        {
            return (Choice == "auto" || Choice == null ? SystemLanguage : Choice) == "zh" ? chinese : english;
        }
        private static bool Valid(string value)
        {
            return value == "auto" || value == "zh" || value == "en";
        }
        private static string Location()
        {
            return Path.Combine(Workspace.Check(AppDomain.CurrentDomain.BaseDirectory), "language.txt");
        }

        internal static void Load()
        {
            Choice = "auto";
            try
            {
                var file = new FileInfo(Location());
                if (!file.Exists || file.Length > 16 || (file.Attributes & FileAttributes.ReparsePoint) != 0) return;
                string value = File.ReadAllText(file.FullName, Encoding.UTF8).Trim();
                if (Valid(value)) Choice = value;
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        internal static bool Save(string value)
        {
            if (!Valid(value)) return false;
            string temp = null;
            try
            {
                string file = Location();
                string candidate = file + "." + Guid.NewGuid().ToString("N") + ".tmp";
                using (var stream = new FileStream(candidate, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    temp = candidate;
                    byte[] data = Encoding.ASCII.GetBytes(value);
                    stream.Write(data, 0, data.Length);
                    stream.Flush(true);
                }
                if (Location() != file) return false;
                if (File.Exists(file))
                {
                    if ((File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0) return false;
                    File.Replace(temp, file, null);
                }
                else File.Move(temp, file);
                temp = null;
                Choice = value;
                return true;
            }
            catch (IOException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
            finally
            {
                if (temp != null)
                {
                    try { if (temp.StartsWith(Location() + ".", StringComparison.Ordinal)) File.Delete(temp); }
                    catch (IOException) { }
                    catch (UnauthorizedAccessException) { }
                }
            }
        }
    }
}
