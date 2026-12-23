using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Security.Principal;
using System.Text.RegularExpressions;
using SldWorks = SolidWorks.Interop.sldworks.SldWorks;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // A one-request STA for the external COM leg only. It cannot start CAD.
    internal static class External {
        [DllImport("ole32.dll")] static extern int CreateBindCtx(uint flags,out IBindCtx ctx);
        [DllImport("kernel32.dll")] static extern bool GetNamedPipeServerProcessId(IntPtr pipe,out int pid);
        static void Drop(object value) {
            if(value!=null && Marshal.IsComObject(value)) Marshal.ReleaseComObject(value);
        }
        static void Trace(string stage) { PrivateDesktop.Trace(stage); }
        static void Verify(SldWorks app,Process proc) {
            PrivateDesktop.Identity(proc);
            LiveWire.Check(app.GetProcessID()==proc.Id && app.StartupProcessCompleted &&
                           app.GetDocumentCount()==0 && app.ActiveDoc==null && !app.CommandInProgress);
            var frame=(SolidWorks.Interop.sldworks.IFrame)app.Frame();
            try {PrivateDesktop.VerifyFrame(frame.GetHWndx64());}finally{Drop(frame);}
        }
        static SldWorks Resolve(int pid) {
            Trace("rot_bind");
            IBindCtx context;
            Marshal.ThrowExceptionForHR(CreateBindCtx(0,out context));
            IRunningObjectTable rot=null;
            IEnumMoniker list=null;
            try {
                context.GetRunningObjectTable(out rot);
                Trace("rot_enumerate");
                rot.EnumRunning(out list);
                var item=new IMoniker[1];
                while(list.Next(1,item,IntPtr.Zero)==0) {
                    try {
                        string display;
                        try {item[0].GetDisplayName(context,null,out display);}
                        catch(COMException) {continue;}
                        string name=display.TrimStart('!').ToLowerInvariant();
                        if(name!="solidworks_pid_"+pid && name!="sldworks_pid_"+pid) continue;
                        Trace("rot_match");
                        object value;
                        Marshal.ThrowExceptionForHR(rot.GetObject(item[0],out value));
                        Trace("rot_cast");
                        var app=(SldWorks)value;
                        Trace("rot_pid");
                        LiveWire.Check(app.GetProcessID()==pid);
                        return app;
                    } finally {Drop(item[0]);}
                }
            } finally {Drop(list); Drop(rot); Drop(context);}
            Trace("rot_missing_pid");
            throw new InvalidOperationException("Dedicated session absent from running object table");
        }
        static byte[] Run(byte[] bytes) {
            Trace("validate_request");
            var packet=LiveWire.Decode(bytes);
            var session=PrivateDesktop.Session();
            var req=new LiveRequest(packet,session);
            string pipeName=(string)session["pipe"];
            int pid=(int)session["pid"];
            LiveWire.Check(req.Mode=="external" && Regex.IsMatch(pipeName,@"\AMechLive_[a-f0-9]{32}\z"));
            using(var proc=Process.GetProcessById(pid))
            using(var pipe=new NamedPipeClientStream(".",pipeName,PipeDirection.InOut,PipeOptions.Asynchronous,
                                                    TokenImpersonationLevel.Identification)) {
                Trace("verify_process");
                LiveWire.Exclusive(pid);
                PrivateDesktop.Identity(proc);
                LiveWire.Check(LiveWire.SameProcess(proc,session));
                Trace("pipe_connect");
                pipe.Connect(LiveWire.Remaining(req.Deadline));
                int serverId;
                LiveWire.Check(GetNamedPipeServerProcessId(pipe.SafePipeHandle.DangerousGetHandle(),out serverId)
                               && serverId==pid);
                Trace("lease_request");
                LiveWire.Write(pipe,req.Deadline,bytes);
                var ack=LiveWire.Decode(LiveWire.Read(pipe,req.Deadline,8192));
                LiveWire.Check((string)ack["id"]==req.Id && (string)ack["sha256"]==req.Digest &&
                    (string)ack["mode"]==req.Mode && (bool)((D)ack["result"])["lease"]);
                req.Queue.Stop();
                Trace("lease_confirmed");
                PrivateDesktop.Identity(proc);
                LiveWire.Check(!req.Expired() && LiveWire.SameProcess(proc,session));
                SldWorks app=Resolve(pid);
                D result;
                try {
                    Trace("verify_empty_frame");
                    Verify(app,proc);
                    Trace("execute_copy");
                    Func<bool> expired=()=>req.Expired() || proc.HasExited || !pipe.IsConnected;
                    using(var cad=new CadSession(app))
                        result=cad.Execute(req.Op,req.Body,expired);
                    Trace("verify_cleanup");
                    LiveWire.Exclusive(pid);
                    Verify(app,proc);
                    LiveWire.Check(!result.ContainsKey("cleanup_error") && app.GetDocumentCount()==0 && LiveWire.SameProcess(proc,session) && !expired());
                } finally {Drop(app);}
                Trace("lease_release");
                LiveWire.Write(pipe,req.Deadline,LiveWire.Encode(new D{{"id",req.Id},{"closed",true},{"status",result["status"]}}));
                var released=LiveWire.Decode(LiveWire.Read(pipe,req.Deadline,1024));
                LiveWire.Check((string)released["released"]==req.Id);
                LiveWire.Write(pipe,req.Deadline,new byte[]{1});
                Trace("lease_released");
                var reply=req.Reply(result);
                reply["queue_ms"]=ack["queue_ms"];
                return LiveWire.Encode(reply);
            }
        }
        [STAThread] static int Main(string[] args) {
            try {
                if(!PrivateDesktop.Setup(args))return PrivateDesktop.Launch();
                Trace("read_packet");
                var input=Console.OpenStandardInput();
                byte[] raw=new byte[LiveWire.MaxRequest+1];
                int size=0,n;
                while(size<raw.Length && (n=input.Read(raw,size,raw.Length-size))>0) size+=n;
                LiveWire.Check(size>0 && size<=LiveWire.MaxRequest);
                Array.Resize(ref raw,size);
                var reply=Run(raw);
                Trace("write_reply");
                Console.OpenStandardOutput().Write(reply,0,reply.Length);
                return 0;
            } catch(Exception ex) { PrivateDesktop.Failure(ex); return 2; }
        }
    }
}
