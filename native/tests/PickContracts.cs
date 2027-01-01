// Compiled only for the private tmp/native-check copy, never part of the host.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace HprStudio
{
    internal static class Program
    {
        internal static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
        private const string Image = @"tmp\ui-inputs\公路 图.jpg";
        private const string Map = @"workspace\exports\HPR-映射-20270101-042241-abcd.json";
        private static int count;
        private static readonly List<object> sizes = new List<object>();
        private static void Verify(bool ok, string description)
        {
            if (!ok) throw new InvalidOperationException(description);
            count++;
        }

        private static void Reject(Action<AuditPicker> test, string id)
        {
            using (var picker = new AuditPicker())
            {
                try { test(picker); }
                catch (IOException) { ++count; return; }
                catch (InvalidDataException) { ++count; return; }
                catch (ArgumentException) { ++count; return; }
                throw new InvalidOperationException("Unexpected acceptance: " + id);
            }
        }

        private static void TestInputs()
        {
            string project = Directory.GetParent(Root.TrimEnd('\\')).FullName;
            string path = Path.Combine(project, Image);
            string directory = Path.GetDirectoryName(path);
            var json = new JavaScriptSerializer();
            var request = new Request { action = "pick", id = "contract", filter = "图片|*.jpg;*.png" };
            using (var picker = new AuditPicker())
            {
                picker.Arm(Image.Replace('\\','/'), 1);
                using (var reader = File.OpenRead(path))
                    Verify(reader.Length > 48, "concurrent input reader");
                bool locked = false;
                try { using (File.Open(path,FileMode.Open,FileAccess.Write,FileShare.ReadWrite)) { } }
                catch (IOException) { locked = true; }
                Verify(locked, "audit selection denies concurrent modification");
                var response = json.Deserialize<Dictionary<string,object>>(json.Serialize(picker.Consume(request, 2)));
                Verify((string)response["path"] == path && (string)response["id"] == "contract", "canonical selection: " + response["path"] + " expected " + path + " id " + response["id"]);
                response = json.Deserialize<Dictionary<string,object>>(json.Serialize(picker.Consume(request, 2)));
                Verify((bool)response["cancelled"] && (string)response["path"]=="", "one-shot binding");
                picker.Arm(path,3);
                picker.Consume(request,3);
                picker.Arm(new[] { Map },4);
                picker.Consume(new Request { action="pick", filter="映射|*.json" },4);
                picker.Complete();
                Verify(picker.Receipts.Count == 3, "receipt count");
            }
            using (var writer = File.Open(path,FileMode.Open,FileAccess.Write,FileShare.ReadWrite))
                Verify(writer.CanWrite, "pin released");
            foreach (string bad in new[] {
                "", " ", ".", @"..\foo.png", @"\tmp\ui-inputs\bad.png", @"\\localhost\share\0.jpg",
                @"\\?\" + path, @"file:///" + path, path + ":stream.jpg", path + "\0",
                Path.Combine(project, @"tmp\ui-inputs-other\image.jpg"),
                Path.Combine(directory, ".") + @"\公路 图.jpg",
                directory + @"\..\ui-inputs\公路 图.jpg", directory + @"\\公路 图.jpg",
                directory + @"\file.TXT", directory + @"\.hidden.", directory + @"\NUL.jpg",
                directory + @"\LPT1.mp4", directory + @"\*.jpg", directory + @"\Junction\file.jpg",
                directory + @"\hardlink.jpg", directory + @"\dir.jpg", directory + @"\not-real.jpg",
                directory + @"\invalid.png", directory + @"\invalid.mp4", directory + @"\bad.jpg ",
                directory + @"\fake.json", directory + @"\raw.bndl", directory + @"\missing.jpeg",
                directory + @"\missing\" + new string('x',260) + ".png",
                @"workspace\exports\HPR-映射-20270101-042241-eeee.json",
                @"workspace\exports\HPR-映射-20270101-042241-bbbb.json",
                @"workspace\exports\HPR-映射-20270101-042241-1111.json",
                @"workspace\exports\changed.json", @"workspace\exports\other.jpg",
                @"workspace\installs\00112233445566778899aabb\exports\HPR-映射-20270101-042241-abcd.json",
                @"workspace\exports\..\exports\HPR-映射-20270101-042241-abcd.json",
                Path.Combine(project,Map), Path.Combine(Root,Image) })
                Reject(p => p.Arm(bad, 1), bad);
            foreach (object bad in new object[] { true, 9, new object[0], new string[17],
                    new object[] { Image, null }, new object[] { Image, 4 }, new[] { Image, path.ToUpperInvariant() } })
                Reject(p => p.Arm(bad, 1), "type/count/duplicate");
            Reject(p => { p.Arm(Image,1); p.Arm(Map,2); }, "overwriting pending pick");
            Reject(p => { p.Arm(Image,1); p.Complete(); }, "unused pick");
            Reject(p => { p.Arm(new[] {Image, Map},1); p.Consume(request,2); }, "multiple disabled");
            Reject(p => { p.Arm(Map,1); p.Consume(request,1); }, "wrong filter");
            Reject(p => { p.Arm(Image,1); p.Consume(new Request { action="save" },1); }, "save");
            Reject(p => { p.Arm(Image,1); p.Consume(new Request { action="folder" },1); }, "folder");
        }

        private static void TestWindow()
        {
            using (var form = new StudioWindow())
            {
                form.WindowState = FormWindowState.Normal;
                var data = Marshal.AllocHGlobal(40);
                try
                {
                    var area = Screen.FromHandle(form.Handle).WorkingArea;
                    foreach (int dpi in new[] {96,120,144})
                    {
                        Marshal.Copy(new int[] { 0,0,1280,720 },0,data,4);
                        SendMessage(form.Handle,0x02e0,(IntPtr)(dpi | dpi<<16),data);
                        Marshal.Copy(new int[10],0,data,10);
                        SendMessage(form.Handle,0x0024,IntPtr.Zero,data);
                        int width=Marshal.ReadInt32(data,24), height=Marshal.ReadInt32(data,28);
                        Verify(width==Math.Min(area.Width,(int)Math.Round(810*dpi/96.0)), "minimum width");
                        Verify(height==Math.Min(area.Height,(int)Math.Round(440*dpi/96.0)), "minimum height");
                        form.Bounds = new Rectangle(area.X,area.Y,width,height);
                        var viewport = form.Viewport;
                        int edge=dpi/24;
                        Verify(viewport.Size==new Size(width-edge*2,height-edge*2), "viewport");
                        var before = form.Bounds;
                        form.SetFullscreen(true);
                        Verify(form.Fullscreen && form.Bounds==Screen.FromHandle(form.Handle).Bounds,
                            "hidden fullscreen coverage");
                        form.SetFullscreen(false);
                        Verify(!form.Fullscreen && form.Bounds==before && form.Viewport==viewport, "restore minimum");
                        Verify(!form.Visible, "check window must never be shown");
                        sizes.Add(new { dpi, width, height, viewWidth=viewport.Width,viewHeight=viewport.Height });
                    }
                }
                finally { Marshal.FreeHGlobal(data); }
            }
        }

        [STAThread]
        private static int Main()
        {
            try
            {
                Console.OutputEncoding = System.Text.Encoding.UTF8;
                TestInputs();
                TestWindow();
                Console.WriteLine(new JavaScriptSerializer().Serialize(new { count,sizes }));
                return 0;
            }
            catch (Exception exc) { Console.Error.WriteLine(exc); return 1; }
        }

        [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr hwnd,int msg,IntPtr w,IntPtr l);
    }
}
