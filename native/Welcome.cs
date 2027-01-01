using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;

namespace HprStudio
{
    internal sealed class Welcome : IDisposable
    {
        internal static readonly Color Background = Color.FromArgb(18, 20, 22);
        private static readonly Color Ink = Color.FromArgb(247, 248, 249);
        private static readonly Color Secondary = Color.FromArgb(177, 183, 189);
        private static readonly Color Accent = Color.FromArgb(255, 132, 55);
        internal string Status = Language.Text("正在准备工作区", "Preparing workspace");
        internal string Failure;
        internal bool Closing;
        internal Point Pointer = new Point(-1, -1);
        // Same vector paths as Mark.vue. The executable icon is a multi-resolution ICO
        // with PNG frames. .NET Framework Icon.ToBitmap may treat them as DIBs.
        private readonly GraphicsPath emblem = new GraphicsPath();

        internal Welcome()
        {
            emblem.AddPolygon(new[] {
                new PointF(0, 38), new PointF(14, 2), new PointF(27, 2), new PointF(22, 15),
                new PointF(37, 15), new PointF(42, 2), new PointF(55, 2), new PointF(41, 38),
                new PointF(28, 38), new PointF(33, 25), new PointF(18, 25), new PointF(13, 38)
            });
            emblem.AddPolygon(new[] {
                new PointF(46, 38), new PointF(53.5f, 19), new PointF(61, 19), new PointF(53.5f, 38)
            });
        }

        public void Dispose()
        {
            emblem.Dispose();
        }

        private static void Label(Graphics g, string value, RectangleF bounds, float size,
            Color color, bool strong, bool center, bool multiline)
        {
            using (var font = new Font("Microsoft YaHei UI", size, strong ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel))
            using (var format = new StringFormat {
                Alignment = center ? StringAlignment.Center : StringAlignment.Near,
                LineAlignment = multiline ? StringAlignment.Near : StringAlignment.Center,
                Trimming = StringTrimming.EllipsisCharacter,
                FormatFlags = multiline ? StringFormatFlags.LineLimit : StringFormatFlags.NoWrap })
            using (var brush = new SolidBrush(color))
                g.DrawString(value, font, brush, bounds, format);
        }

        private void Brand(Graphics g, float x, float y)
        {
            var logo = g.Save();
            g.TranslateTransform(x, y + 4);
            g.ScaleTransform(.72f, .72f);
            using (var fill = new SolidBrush(Color.FromArgb(255, 156, 69)))
                g.FillPath(fill, emblem);
            g.Restore(logo);
            using (var font = new Font("Segoe UI Semibold", 32, FontStyle.Regular, GraphicsUnit.Pixel))
            using (var brush = new SolidBrush(Ink))
                g.DrawString("HPR Studio", font, brush, x + 53, y - 2, StringFormat.GenericTypographic);
        }

        internal Rectangle CloseArea(Size size, float scale)
        {
            return new Rectangle(size.Width - (int)(48 * scale), 0, (int)(48 * scale), (int)(38 * scale));
        }

        internal Rectangle CopyArea(Size size, float scale)
        {
            return new Rectangle((int)(size.Width / 2f - 200 * scale),
                (int)(size.Height / 2f + 60 * scale), (int)(130 * scale), (int)(36 * scale));
        }

        internal Rectangle ExitArea(Size size, float scale)
        {
            Rectangle bounds = CopyArea(size, scale);
            bounds.X += (int)(142 * scale);
            bounds.Width = (int)(78 * scale);
            return bounds;
        }

        private void Button(Graphics g, Rectangle box, float scale, string text)
        {
            bool hover = box.Contains(Pointer);
            var rect = new RectangleF(box.Left / scale, box.Top / scale, box.Width / scale, box.Height / scale);
            using (var path = new GraphicsPath())
            using (var brush = new SolidBrush(hover ? Color.FromArgb(60, 64, 70) : Color.FromArgb(39, 42, 46)))
            using (var border = new Pen(Color.FromArgb(69, 72, 76)))
            {
                path.AddArc(rect.Left, rect.Top, 12, 12, 180, 90);
                path.AddArc(rect.Right - 12, rect.Top, 12, 12, 270, 90);
                path.AddArc(rect.Right - 12, rect.Bottom - 12, 12, 12, 0, 90);
                path.AddArc(rect.Left, rect.Bottom - 12, 12, 12, 90, 90);
                path.CloseFigure();
                g.FillPath(brush, path);
                g.DrawPath(border, path);
            }
            Label(g, text, rect, 13, Ink, false, true, false);
        }

        internal string CopyText = Language.Text("复制诊断信息", "Copy details");

        internal void Draw(Graphics g, Size size, float scale, long elapsed)
        {
            var state = g.Save();
            g.Clear(Background);
            g.ScaleTransform(scale, scale);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            float cx = size.Width / (2 * scale);
            float cy = size.Height / (2 * scale);
            if (!Closing)
            {
                bool hover = CloseArea(size, scale).Contains(Pointer);
                if (hover)
                    using (var brush = new SolidBrush(Color.FromArgb(180, 53, 48)))
                        g.FillRectangle(brush, cx * 2 - 48, 0, 48, 38);
                using (var pen = new Pen(hover ? Ink : Secondary, 1.35f))
                {
                    g.DrawLine(pen, cx * 2 - 29, 14, cx * 2 - 19, 24);
                    g.DrawLine(pen, cx * 2 - 19, 14, cx * 2 - 29, 24);
                }
            }
            if (!String.IsNullOrEmpty(Failure))
            {
                Brand(g, cx - 200, cy - 122);
                Label(g, Language.Text("工作区无法打开", "Could not open workspace"), new RectangleF(cx - 201, cy - 56, 400, 28),
                    17, Ink, true, false, false);
                Label(g, Failure, new RectangleF(cx - 201, cy - 20, 400, 68),
                    14, Secondary, false, false, true);
                Button(g, CopyArea(size, scale), scale, CopyText);
                Button(g, ExitArea(size, scale), scale, Language.Text("关闭", "Close"));
            }
            else
            {
                Brand(g, cx - 107, cy - 65);
                var track = new RectangleF(cx - 134, cy + 8, 268, 2);
                using (var brush = new SolidBrush(Color.FromArgb(48, 52, 56)))
                    g.FillRectangle(brush, track);
                float p = (float)(elapsed % 1650) / 1650;
                float x = track.Left - 84 + (track.Width + 84) * (float)(.5 - .5 * Math.Cos(p * Math.PI));
                var clip = g.Save();
                g.SetClip(track);
                using (var band = new LinearGradientBrush(new PointF(x, 0), new PointF(x + 84, 0),
                    Color.FromArgb(0, Accent), Accent))
                    g.FillRectangle(band, x, track.Top, 84, track.Height);
                g.Restore(clip);
                Label(g, Status, new RectangleF(cx - 225, cy + 23, 450, 26),
                    13.5f, Secondary, false, true, false);
            }
            g.Restore(state);
        }
    }
}
