using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using SldWorks = SolidWorks.Interop.sldworks.SldWorks;
using SolidWorks.Interop.swpublished;
using D = System.Collections.Generic.Dictionary<string,object>;

[assembly:ComVisible(false)]

namespace MechRunbook.Live {
    // SetAddinCallbackInfo2 marshals its callback object as IDispatch.
    // ISwAddin itself is IUnknown-based. Expose no automation commands.
    [ComVisible(true), Guid("5F27B05B-CC76-47E2-BD14-80F209419965")]
    [InterfaceType(ComInterfaceType.InterfaceIsIDispatch)]
    public interface ILiveCallbacks {}

    [ComDefaultInterface(typeof(ILiveCallbacks))]
    [ComVisible(true), Guid("0C9E68E3-D45F-43F3-881E-17B2273D87B7")]
    [ProgId("MechRunbook.Live"),ClassInterface(ClassInterfaceType.None)]
    public sealed class Addin : ISwAddin, ILiveCallbacks {
        readonly BootLog log=new BootLog();
        int idleSeen,idleFault;
        bool disconnecting;
        DrainProbe drain;
        SldWorks app;
        LiveServer server;
        CadSession session;
        CopyEngine copy;
        int owner,pid;

        public bool ConnectToSW(object ThisSW,int cookie) {
            BootStage stage=BootStage.Connect;
            log.Begin(stage);
            string root;
            try {
                root=Environment.GetEnvironmentVariable("MECHRUNBOOK_LIVE_ROOT");
                if(app!=null) return log.Refuse(BootStage.Existing);
                stage=BootStage.Mode;
                if(Environment.GetEnvironmentVariable("MECHRUNBOOK_LIVE_MODE")!="controlled-local")
                    return log.Refuse(stage);
                stage=BootStage.Root;
                if(String.IsNullOrWhiteSpace(root) || !Path.IsPathRooted(root)) return log.Refuse(stage);
                stage=BootStage.Apartment;
                if(Thread.CurrentThread.GetApartmentState()!=ApartmentState.STA) return log.Refuse(stage);
            } catch(Exception ex) { log.Failed(stage,ex);throw; }
            try {
                log.Begin(stage=BootStage.Identity);
                owner=Thread.CurrentThread.ManagedThreadId;
                using(var process=Process.GetCurrentProcess()) pid=process.Id;
                log.Begin(stage=BootStage.Cast);
                app=(SldWorks)ThisSW;
                log.Begin(stage=BootStage.Exclusive);
                LiveWire.Exclusive(pid);
                log.Begin(stage=BootStage.Canonical);
                LiveWire.Check(Path.GetFullPath(root)==root);
                log.Begin(stage=BootStage.ProcessId);
                LiveWire.Check(app.GetProcessID()==pid);
                log.Begin(stage=BootStage.Documents);
                LiveWire.Check(app.GetDocumentCount()==0);
                log.Begin(stage=BootStage.Callback);
                LiveWire.Check(app.SetAddinCallbackInfo2(0,this,cookie));
                log.Begin(stage=BootStage.DocumentEvent);
                session=new CadSession(app,log,OnIdle);
                log.Begin(stage=BootStage.Copy);
                copy=new CopyEngine(app,session);
                log.Begin(stage=BootStage.Server);
                server=new LiveServer(root,false,Dispatch,log);
                log.End(BootStage.Connected,true);
                drain=DrainProbe.Capture(root,log);
                return true;
            } catch(Exception ex) {
                log.Failed(stage,ex);
                Trace.TraceError("MechRunbook connection refused: {0}",ex.GetType().Name);
                DisconnectFromSW();
                return false;
            }
        }

        D Dispatch(string op,D body,Func<bool> expired) {
            LiveWire.Exclusive(pid);
            LiveWire.Check(!expired() && app.GetProcessID()==pid && app.StartupProcessCompleted && !app.CommandInProgress);
            if(op=="query" || op=="select") return session.Execute(op,body,expired);
            LiveWire.Check(app.GetDocumentCount()==0 && !expired());
            if(op=="lease") return new D{{"status","OK"},{"lease",true}};
            return op=="batch" ? session.Execute(op,body,expired) : copy.Execute(op,body,expired);
        }

        int OnIdle() {
            if(disconnecting)return 0;
            if(Interlocked.Exchange(ref idleSeen,1)==0) log.Begin(BootStage.FirstIdle);
            try { if(server!=null) server.Pump(); }
            catch(Exception ex) {
                if(Interlocked.Exchange(ref idleFault,1)==0) log.Failed(BootStage.IdleFault,ex);
                Trace.TraceError("MechRunbook dispatch error: {0}",ex.GetType().Name);
            }
            return 0;
        }

        public bool DisconnectFromSW() {
            log.Begin(BootStage.Disconnect);
            if(app==null) {log.End(BootStage.Absent,true);return true;}
            if(Thread.CurrentThread.ManagedThreadId!=owner) return log.Refuse(BootStage.WrongThread);
            if(disconnecting || (server!=null && server.InUse))return log.Refuse(BootStage.InUse);
            disconnecting=true;
            var pending=server!=null && session!=null ? drain : null;
            drain=null;
            bool ok=true;
            if(server!=null) {
                log.Begin(BootStage.ServerDispose);
                try {server.Dispose();}
                catch(Exception ex) { log.Failed(BootStage.ServerDispose,ex);ok=false; }
                finally {server=null;}
            }
            try { if(session!=null) session.Dispose(); }
            catch(Exception ex) {log.Failed(BootStage.SessionDispose,ex);ok=false;}
            log.Summary();
            copy=null;
            session=null;
            app=null;
            disconnecting=false;
            log.End(BootStage.Disconnected,ok);
            if(ok && pending!=null)pending.Schedule();
            return ok;
        }
    }
}
