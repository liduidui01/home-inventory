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

        private StartupWindow()
        {
            Text = "家中物品 · 正在启动";
            Icon = DesktopWindow.LoadApplicationIcon();
            ClientSize = new Size(420, 176);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            StartPosition = FormStartPosition.CenterScreen;
            MaximizeBox = false;
            MinimizeBox = false;
            Font = new Font("Microsoft YaHei UI", 10F);
            BackColor = Color.FromArgb(246, 245, 241);
            message = new Label { Text = "正在打开你的家庭收纳空间…", AutoSize = false, Bounds = new Rectangle(24, 24, 372, 36) };
            ProgressBar progress = new ProgressBar { Style = ProgressBarStyle.Marquee, MarqueeAnimationSpeed = 30, Bounds = new Rectangle(24, 70, 372, 8) };
            cancel = new Button { Text = "取消启动", Bounds = new Rectangle(296, 112, 100, 34) };
            cancel.Click += delegate { Close(); };
            CancelButton = cancel;
            Controls.Add(message);
            Controls.Add(progress);
            Controls.Add(cancel);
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
