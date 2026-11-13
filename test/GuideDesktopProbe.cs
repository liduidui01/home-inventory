// Test-only host: actual bundled DesktopWindow and download/navigation handlers.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using CefSharp;
using HomeInventory.Desktop;

internal static class GuideDesktopProbe
{
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    private static int exitCode = 1;

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length != 4) return 2;
        string url=args[0], data=args[1], report=args[2], work=Path.GetDirectoryName(args[2]);
        string script=File.ReadAllText(args[3], Encoding.UTF8);
        bool initialized=false;
        try
        {
            DesktopWindow.InitializeRuntime(data); initialized=true;
            using (DesktopWindow window=new DesktopWindow(url,data))
            using (Timer timer=new Timer())
            {
                // Only choose/cancel CEF's file dialog. Never replace the product
                // NativeDownloads or LocalNavigation, and never accept Documents.
                GuideDialogs dialogs=new GuideDialogs(work);
                window.Browser.DialogHandler=dialogs;
                window.Browser.JavascriptObjectRepository.Register("desktopProbe",new Clicks(window),isAsync:true,options:null);
                string downloadHandler=window.Browser.DownloadHandler.GetType().FullName;
                string requestHandler=window.Browser.RequestHandler.GetType().FullName;
                bool running=false,injected=false;
                DateTime deadline=DateTime.UtcNow.AddSeconds(70);
                timer.Interval=100;
                timer.Tick+=async delegate
                {
                    if(running)return;running=true;
                    try
                    {
                        if(DateTime.UtcNow>deadline)throw new TimeoutException("Guide desktop probe timed out");
                        if(!window.Browser.IsBrowserInitialized||!window.Browser.CanExecuteJavascriptInMainFrame)return;
                        if(!injected)
                        {
                            JavascriptResponse ready=await window.Browser.EvaluateScriptAsync("!!document.querySelector('#app')");
                            if(!ready.Success||!Object.Equals(ready.Result,true))return;
                            window.Browser.ExecuteScriptAsync(script);injected=true;
                        }
                        StatusStrip status=window.Controls.OfType<StatusStrip>().Single();
                        string nativeStatus=status.Visible?String.Join("",status.Items.Cast<ToolStripItem>().Select(x=>x.Text)):"";
                        window.Browser.ExecuteScriptAsync("window.__guideNative="+Json.Serialize(new {
                            html=File.Exists(Path.Combine(work,"saved-guide.html")),
                            markdown=File.Exists(Path.Combine(work,"saved-guide.md")),
                            cancelledFile=File.Exists(Path.Combine(work,"cancelled-guide.html")),
                            dialogs=dialogs.Snapshot(),status=nativeStatus,
                            downloadHandler=downloadHandler,requestHandler=requestHandler
                        })+";");
                        JavascriptResponse response=await window.Browser.EvaluateScriptAsync("JSON.stringify(window.__desktopResult||null)");
                        if(!response.Success)throw new InvalidOperationException(response.Message);
                        string result=response.Result as string;
                        if(String.IsNullOrEmpty(result)||result=="null")return;
                        Dictionary<string,object> parsed=Json.Deserialize<Dictionary<string,object>>(result);
                        if(!parsed.ContainsKey("done")||!Object.Equals(parsed["done"],true))return;
                        parsed["dialogs"]=dialogs.Snapshot();
                        parsed["download_handler"]=downloadHandler;parsed["request_handler"]=requestHandler;
                        parsed["native_status"]=nativeStatus;
                        File.WriteAllText(report,Json.Serialize(parsed),new UTF8Encoding(false));
                        exitCode=parsed.ContainsKey("error")&&!String.IsNullOrEmpty(parsed["error"] as string)?1:0;
                        timer.Stop();window.Close();
                    }
                    catch(Exception error)
                    {
                        File.WriteAllText(report,Json.Serialize(new {done=true,error=error.ToString(),dialogs=dialogs.Snapshot()}),new UTF8Encoding(false));
                        timer.Stop();window.Close();
                    }
                    finally{running=false;}
                };
                window.Shown+=delegate{timer.Start();};Application.Run(window);
            }
        }
        catch(Exception error){File.WriteAllText(report,Json.Serialize(new {done=true,error=error.ToString()}),new UTF8Encoding(false));}
        finally{if(initialized)Cef.Shutdown();}
        return exitCode;
    }

    public sealed class Clicks
    {
        private readonly DesktopWindow window;
        public Clicks(DesktopWindow window){this.window=window;}
        public void ClickAt(int x,int y)
        {
            window.BeginInvoke(new Action(delegate {
                window.Browser.Focus();IBrowserHost host=window.Browser.GetBrowser().GetHost();
                host.SendMouseMoveEvent(x,y,false,CefEventFlags.None);
                host.SendMouseClickEvent(x,y,MouseButtonType.Left,false,1,CefEventFlags.None);
                host.SendMouseClickEvent(x,y,MouseButtonType.Left,true,1,CefEventFlags.None);
            }));
        }
    }

    private sealed class GuideDialogs:CefSharp.Handler.DialogHandler
    {
        private readonly string work;
        private readonly object gate=new object();
        private readonly List<object> calls=new List<object>();
        public GuideDialogs(string work){this.work=work;}
        public object[] Snapshot(){lock(gate)return calls.ToArray();}
        protected override bool OnFileDialog(IWebBrowser web,IBrowser browser,CefFileDialogMode mode,string title,string defaultFilePath,
            IReadOnlyCollection<string> filters,IReadOnlyCollection<string> extensions,IReadOnlyCollection<string> descriptions,IFileDialogCallback callback)
        {
            lock(gate)
            {
                int index=calls.Count;
                string extension=Path.GetExtension(defaultFilePath).ToLowerInvariant();
                string expected=index==1?".md":".html";
                bool cancel=index==2;
                bool valid=mode==CefFileDialogMode.Save&&index<3&&extension==expected;
                string selected=Path.Combine(work,index==1?"saved-guide.md":index==0?"saved-guide.html":"cancelled-guide.html");
                calls.Add(new {mode=mode.ToString(),suggested=Path.GetFileName(defaultFilePath),selected=cancel?null:Path.GetFileName(selected),cancelled=cancel||!valid,valid=valid});
                using(callback){if(cancel||!valid)callback.Cancel();else callback.Continue(new List<string>{selected});}
            }
            return true;
        }
    }
}
