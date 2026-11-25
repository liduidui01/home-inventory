using System;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace HomeInventory.Desktop
{
    // Shows progress while PHP opens the local database, without blocking the UI thread.
    internal sealed class StartupWindow : Form
    {
        private readonly Label message;
        private readonly Button cancel;
        private bool finished;
        private bool closingRequested;

        private static Color Accent(bool dark) { return dark ? Color.FromArgb(143,186,255) : Color.FromArgb(21,93,195); }
        private static Color Secondary(bool dark) { return dark ? Color.FromArgb(182,195,212) : Color.FromArgb(88,99,115); }
        private static Color Surface(bool dark) { return dark ? Color.FromArgb(32,39,51) : Color.White; }

        private StartupWindow()
        {
            Text = "家中物品 · 正在启动";
            Icon = DesktopWindow.LoadApplicationIcon();
            ClientSize = new Size(460, 224);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            StartPosition = FormStartPosition.CenterScreen;
            MaximizeBox = false;
            MinimizeBox = false;
            Font = new Font("Microsoft YaHei UI", 10F);
            bool dark = DesktopWindow.SystemUsesDarkApps();
            BackColor = DesktopWindow.AppBackground(dark);
            AutoScaleMode = AutoScaleMode.Dpi;
            Label heading = new Label { Text = "家中物品", Font = new Font(Font.FontFamily, 17F, FontStyle.Bold), ForeColor = Accent(dark), Bounds = new Rectangle(28, 24, 400, 40) };
            message = new Label { Text = "正在打开你的家庭收纳空间…", AutoSize = false, ForeColor = Secondary(dark), Bounds = new Rectangle(28, 76, 404, 36) };
            ProgressBar progress = new ProgressBar { Style = DesktopWindow.SystemReducesMotion() ? ProgressBarStyle.Blocks : ProgressBarStyle.Marquee, MarqueeAnimationSpeed = 30, Bounds = new Rectangle(28, 126, 404, 8) };
            cancel = new Button { Text = "取消启动", Bounds = new Rectangle(320, 164, 112, 40), FlatStyle = FlatStyle.Flat, BackColor = Surface(dark), ForeColor = Accent(dark) };
            cancel.Click += delegate { Close(); };
            CancelButton = cancel;
            Controls.Add(message);
            Controls.Add(heading);
            Controls.Add(progress);
            Controls.Add(cancel);
        }

        public static void ShowFailure(string reason)
        {
            using (Form window = new Form())
            {
                window.Text = "家中物品 · 启动未完成";
                window.Icon = DesktopWindow.LoadApplicationIcon();
                window.Font = new Font("Microsoft YaHei UI", 10F);
                window.AutoScaleMode = AutoScaleMode.Dpi;
                window.ClientSize = new Size(540, 326);
                window.FormBorderStyle = FormBorderStyle.FixedDialog;
                window.StartPosition = FormStartPosition.CenterScreen;
                window.MaximizeBox = false; window.MinimizeBox = false;
                bool dark = DesktopWindow.SystemUsesDarkApps();
                window.BackColor = DesktopWindow.AppBackground(dark);
                Label title = new Label { Text = "暂时无法打开家中物品", Font = new Font(window.Font.FontFamily, 16F, FontStyle.Bold), ForeColor = Accent(dark), Bounds = new Rectangle(28,24,484,40) };
                Label description = new Label { Text = "请查看原因后重新打开应用。已保存的家庭数据仍保留在本机。", ForeColor = Secondary(dark), Bounds = new Rectangle(28,76,484,48) };
                TextBox details = new TextBox { Text = reason, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, BackColor = Surface(dark), ForeColor = Secondary(dark), BorderStyle = BorderStyle.FixedSingle, Bounds = new Rectangle(28,136,484,104) };
                Button close = new Button { Text = "关闭", DialogResult = DialogResult.OK, FlatStyle = FlatStyle.Flat, BackColor = Accent(dark), ForeColor = dark ? Color.FromArgb(21,43,73) : Color.White, Bounds = new Rectangle(400,262,112,40) };
                window.Controls.Add(title); window.Controls.Add(description); window.Controls.Add(details); window.Controls.Add(close);
                window.AcceptButton = close; window.CancelButton = close;
                window.ShowDialog();
            }
        }

        public static bool WaitFor(Func<bool> start, Action requestStop)
        {
            DesktopWindow.PrepareApplication();
            Exception failure = null;
            bool ready = false;
            using (StartupWindow window = new StartupWindow())
            {
                window.FormClosing += delegate(object sender, FormClosingEventArgs args)
                {
                    if (window.finished) return;
                    args.Cancel = true;
                    if (window.closingRequested) return;
                    window.closingRequested = true;
                    window.message.Text = "正在取消启动…";
                    window.cancel.Enabled = false;
                    requestStop();
                };
                window.Shown += async delegate
                {
                    try { ready = await Task.Run(start); }
                    catch (Exception error) { failure = error; }
                    finally { window.finished = true; window.Close(); }
                };
                Application.Run(window);
            }
            if (failure != null) throw failure;
            return ready;
        }
    }
}
