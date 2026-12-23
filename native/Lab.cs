using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Threading;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed class Lab {
        [DllImport("ole32.dll")] static extern int CreateBindCtx(uint flags,out IBindCtx ctx);
        [DllImport("user32.dll",SetLastError=true)] static extern bool PostMessage(IntPtr hwnd,uint msg,IntPtr a,IntPtr b);
        static void Drop(object o){if(o!=null && Marshal.IsComObject(o))Marshal.ReleaseComObject(o);}
        static void Only(int id){
            Process[] sessions=Process.GetProcessesByName("SLDWORKS");
            try{
                Job.Need(id==0?sessions.Length==0:sessions.Length==1 && sessions[0].Id==id,"existing, unexpected or missing SW process");
            }finally{foreach(Process p in sessions)p.Dispose();}
        }
        static void DedicatedVM(){
            using(var q=new ManagementObjectSearcher("SELECT Manufacturer,Model FROM Win32_ComputerSystem"))
            using(var rows=q.Get()){
                foreach(ManagementObject row in rows)using(row){
                    string model=((string)row["Model"]??"").ToLowerInvariant();
                    string vendor=((string)row["Manufacturer"]??"").ToLowerInvariant();
                    if((model=="virtual machine" && vendor=="microsoft corporation") ||
                        model.StartsWith("vmware") || model=="virtualbox" || model.StartsWith("kvm") || vendor=="qemu")return;
                }
            }
            throw new InvalidOperationException("dedicated disposable VM not recognized");
        }
        static ISldWorks Resolve(int id){
            IBindCtx ctx;Marshal.ThrowExceptionForHR(CreateBindCtx(0,out ctx));
            IRunningObjectTable rot=null;IEnumMoniker items=null;
            try{
                ctx.GetRunningObjectTable(out rot);rot.EnumRunning(out items);
                var slot=new IMoniker[1];
                while(items.Next(1,slot,IntPtr.Zero)==0){
                    try{
                        string entry;
                        try{slot[0].GetDisplayName(ctx,null,out entry);}catch(COMException){continue;}
                        entry=entry.TrimStart('!').ToLowerInvariant();
                        if(entry!="solidworks_pid_"+id && entry!="sldworks_pid_"+id)continue;
                        object o;Marshal.ThrowExceptionForHR(rot.GetObject(slot[0],out o));
                        var bound=(ISldWorks)o;
                        Job.Need(bound.GetProcessID()==id,"ROT PID mismatch");
                        return bound;
                    }finally{Drop(slot[0]);}
                }
                return null;
            }finally{Drop(items);Drop(rot);Drop(ctx);}
        }
        static IntPtr Frame(ISldWorks sw) {
            var frame=(IFrame)sw.Frame();
            try{return new IntPtr(frame.GetHWndx64());}finally{Drop(frame);}
        }
        static void CheckNativeFile(string path){
            using(var s=File.OpenRead(path)){
                byte[] data=new byte[8];
                // A coarse filter for placeholders only. Recent SOLIDWORKS files
                // need not start with the legacy OLE storage signature.
                Job.Need(s.Length>=512 && s.Read(data,0,8)==8 &&
                    (BitConverter.ToString(data)=="D0-CF-11-E0-A1-B1-1A-E1" ||
                     (data[4]==0 && data[5]==0 && data[6]==0 && data[7]==4)),
                    "unrecognized model or template header");
            }
        }
        readonly string jobPath,exe,destination,approved,template,environment;
#if MATES
        readonly Recipe input;
        readonly string partTemplate;
#else
        readonly Job input;
#endif
        Lab(string[] args,bool worker){
#if MATES
            Job.Need((args.Length==14 || args.Length==16) && (args[0]=="--isolated-vm" || args[0]=="--controlled-local") &&
                args[1]=="--job" && args[3]=="--sha256" && args[5]=="--app" && args[7]=="--out" &&
                args[9]=="--assembly-template" && args[11]=="--expect-dof" && args[13]=="--approved-mates" &&
                (args.Length==14 || args[14]=="--part-template"),"explicit reviewed mate operation required");
            foreach(int i in new[]{2,6,8,10,15}.Where(i=>i<args.Length))
                Job.Need(args[i]==Job.Local(args[i]),"canonical local paths required");
            environment=args[0].Substring(2);
            jobPath=args[2];approved=args[4];exe=args[6];destination=args[8];template=args[10];
            input=Recipe.Load(jobPath);
            Job.Need(input.Hash==approved && args[12]==input.Mobility.ToString(CultureInfo.InvariantCulture),
                "unexpected job hash or instantaneous mobility");
            Job.Regular(template,false);
            Job.Need(string.Equals(Path.GetExtension(template),".asmdot",StringComparison.OrdinalIgnoreCase),"blank assembly template required");
            CheckNativeFile(template);
            Job.Need((args.Length==16)==(!input.Editing && input.Plates.Count>0),"supply part template exactly when generating parts");
            if(args.Length==16){partTemplate=SwWorker.Template(args[15]);CheckNativeFile(partTemplate);}
            string resultPath=Path.Combine(destination,"results");
            Job.Need(resultPath.Length<=144 && input.Plates.Values.All(p=>Path.Combine(resultPath,"part-"+p.Name).Length<=144),
                "shorter native result directory required");
            foreach(string file in (input.Editing?input.EditFiles:input.Imports).Keys)CheckNativeFile(Path.Combine(input.Source,"model",file));
#else
            Job.Need((args.Length==9 || args.Length==11) && (args[0]=="--isolated-vm" || args[0]=="--controlled-local") &&
                args[1]=="--job" && args[3]=="--sha256" && args[5]=="--app" && args[7]=="--out" &&
                (args.Length==9 || args[9]=="--template"),"invalid or missing explicit lab options, see --help");
            foreach(int i in Enumerable.Range(1,(args.Length-1)/2)){
                string value=args[i*2];
                Job.Need(i==2 || (value==Job.Local(value) && !value.EndsWith("\\")),"canonical full local paths required");
            }
            environment=args[0].Substring(2);
            jobPath=args[2];approved=args[4];exe=args[6];destination=args[8];
            input=Job.Load(jobPath);Job.Need(input.Hash==approved,"unexpected job hash");
            if(input.Operation=="part"){
                Job.Need(args.Length==11,"template is required");
                template=SwWorker.Template(args[10]);CheckNativeFile(template);
            }else{
                Job.Need(args.Length==9,"assembly does not take a template");
                foreach(string file in input.Files.Keys)CheckNativeFile(Path.Combine(input.Source,"model",file));
            }
#endif
            Job.Regular(exe,false);
            var v=FileVersionInfo.GetVersionInfo(exe);
            Job.Need(Path.GetFileName(exe).ToLowerInvariant()=="sldworks.exe" && v.FileMajorPart==31 &&
                v.FileMinorPart==5 && v.FileBuildPart==0 && !v.IsPreRelease && v.CompanyName!=null &&
                v.CompanyName.EndsWith("SolidWorks Corporation",StringComparison.OrdinalIgnoreCase),"SW 2023 SP5 executable required");
            if(worker)Job.Regular(destination,true);
            else SwWorker.Destination(destination,input.Source);
        }
        void CheckEnvironment(){
            if(environment=="isolated-vm")DedicatedVM();
            else Job.Need(environment=="controlled-local","missing explicit environment");
            Only(0);
        }
        string stage="environment";
        int? swPid,swCode,workerPid,workerCode;
        string swStart,swExit,workerStart,workerExit,component;
        bool reserved,closePosted,timedOut;

        // Inspect the original retained handle before disposal. Values that
        // could not be observed (including timeouts) must remain null.
        void Observe(Process process,bool cad){
            try {
                if(!process.HasExited)return;
                if(cad){
                    swCode=process.ExitCode;
                    swExit=process.ExitTime.ToString("o");
                }else{
                    workerCode=process.ExitCode;
                    workerExit=process.ExitTime.ToString("o");
                }
            }catch(InvalidOperationException){}
             catch(System.ComponentModel.Win32Exception){}
        }
        static object Error(Exception ex){
            return new {type=ex.GetType().Name,message=ex.Message,hresult=ex.HResult};
        }
        string Failure(Exception ex,bool worker){
            string observed=DateTime.UtcNow.ToString("o");
            if(worker)return Job.Json(new {
                schema=1,tool="sw.lab",status="ERROR",environment,job_sha256=approved,operation=input.Operation,
                stage,observed,sw_pid=swPid,sw_start=swStart,sw_exit=swExit,sw_exit_code=swCode,
                sw_exit_hex=swCode.HasValue?"0x"+unchecked((uint)swCode.Value).ToString("X8"):null,
                timed_out=timedOut,close_posted=closePosted,component_complete=component!=null,
                recorded_component=component,error=Error(ex),engineering_release=false});
            return Job.Json(new {
                schema=1,tool="sw.lab",status="ERROR",environment,job_sha256=approved,operation=input.Operation,
                stage,observed,worker_pid=workerPid,worker_start=workerStart,worker_exit=workerExit,
                worker_exit_code=workerCode,timed_out=timedOut||ex is TimeoutException,
                error=Error(ex),engineering_release=false});
        }
#if MATES
        // On an error stop modeling. Never open or save anything during cleanup.
        // This process and private desktop were both empty before the job.
        static void DiscardPrivateWork(ISldWorks sw,Action guard,string root){
            string prefix=Path.GetFullPath(root).TrimEnd('\\')+"\\";
            while(true){
                guard();
                int count=sw.GetDocumentCount();
                if(count==0)return;
                var docs=sw.GetDocuments() as object[];
                Job.Need(docs!=null && docs.Length==count,"cannot verify cleanup inventory");
                var models=docs.Cast<IModelDoc2>().ToArray();
                Job.Need(models.Count(d=>string.IsNullOrEmpty(d.GetPathName()))<=1,"unowned unsaved documents");
                foreach(var d in models){
                    string location=d.GetPathName();
                    Job.Need((d.GetType()==1 || d.GetType()==2) &&
                        (string.IsNullOrEmpty(location) || Job.Local(location).StartsWith(prefix,StringComparison.OrdinalIgnoreCase)),
                        "cannot discard an unrecognized document");
                }
                var first=models.OrderByDescending(d=>d.GetType()).First();
                string title=first.GetTitle();
                Job.Need(!string.IsNullOrWhiteSpace(title) &&
                    models.Count(d=>String.Equals(title,d.GetTitle(),StringComparison.OrdinalIgnoreCase))==1,"ambiguous close target");
                guard();sw.CloseDoc(title);
                Job.Need(sw.GetDocumentCount()<count,"private cleanup did not close document");
            }
        }
#endif
        int Work(LabIsolation isolation){
            Only(0);
            stage="spawn";
            using(var child=isolation.Spawn(exe,destination,"/r","/b","/ForceSoftwareOGL")){
                try {
                    stage="registration";
                    swPid=child.Id;
                    DateTime start=child.StartTime;
                    swStart=start.ToString("o");
                    var watch=Stopwatch.StartNew();
                    ISldWorks sw=null;
                    while(watch.Elapsed.TotalSeconds<90){
                        Job.Need(!child.HasExited,"created process exited before attachment");
                        Only(child.Id);
                        try {
                            if(sw==null)sw=Resolve(child.Id);
                            if(sw!=null && sw.StartupProcessCompleted)break;
                        }catch(COMException ex){
                            // The registered STA can reject a call while initializing.
                            if(ex.ErrorCode!=unchecked((int)0x80010001) && ex.ErrorCode!=unchecked((int)0x8001010A))throw;
                        }
                        Thread.Sleep(400);
                    }
                    if(watch.Elapsed.TotalSeconds>=90 || sw==null){
                        timedOut=true;
                        throw new TimeoutException("SW registration timeout");
                    }
                    stage="identity";
                    Job.Need(sw.StartupProcessCompleted && sw.GetProcessID()==child.Id &&
                        sw.GetDocumentCount()==0 && !sw.CommandInProgress,"unexpected startup session");
                    var window=Frame(sw);
                    Action guard=delegate {
                        Only(child.Id);isolation.VerifyWindow(child,window);
                        Job.Need(sw.GetProcessID()==child.Id && Frame(sw)==window && sw.RevisionNumber()=="31.5.0","session identity changed");
                    };
                    guard();
                    stage="component";
#if MATES
                    // Let startup add-ins complete their first idle cycle before creating the first sketch.
                    Thread.Sleep(3000);
                    guard();
                    Job.Need(sw.GetDocumentCount()==0 && sw.ActiveDoc==null && !sw.CommandInProgress,"session no longer idle");
                    Exception failed=null;
                    try{
                        // Keep the worker stack out of the shutdown phase, and keep
                        // component and shutdown diagnostics separate.
                        string result=MateWorker.Execute(sw,child,guard,jobPath,approved,template,partTemplate,Path.Combine(destination,"results"));
                        component=(string)new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(result)["status"];
                    }catch(Exception err){
                        failed=err;
                        stage="failure_cleanup";
                        DiscardPrivateWork(sw,guard,Path.Combine(destination,"results"));
                    }
#else
                    string result=SwWorker.Execute(sw,child,guard,jobPath,approved,template,Path.Combine(destination,"results"));
                    var report=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(result);
                    component=(string)report["status"];
#endif
                    stage="shutdown_guard";
                    guard();
                    Job.Need(sw.GetDocumentCount()==0 && sw.ActiveDoc==null && !sw.CommandInProgress,"unsafe shutdown");
                    Drop(sw);sw=null;
                    GC.Collect();GC.WaitForPendingFinalizers();
                    Only(child.Id);isolation.VerifyWindow(child,window);
                    Job.Need(!child.HasExited && child.StartTime==start,"process changed during shutdown");
                    stage="close_request";
                    Job.Need(PostMessage(window,0x10,IntPtr.Zero,IntPtr.Zero),"owned frame close request failed");
                    closePosted=true;
                    stage="shutdown";
                    if(!child.WaitForExit(30000)){
                        timedOut=true;
                        throw new TimeoutException("SW shutdown exceeded 30 seconds");
                    }
                    Job.Need(child.ExitCode==0,"nonzero SW exit code");
                    stage="post_exit";
                    Only(0);
#if MATES
                    if(failed!=null){stage="component";throw failed;}
#endif
                    bool hit=component=="INTERFERENCE";
                    SwWorker.NewFile(Path.Combine(destination,"worker.json"),Job.Json(new{
                        schema=1,component,sw_exit_code=child.ExitCode,job_sha256=approved,
                        environment,sw_pid=child.Id,sw_start=start.ToString("o"),sw_exit=child.ExitTime.ToString("o"),
                        events="UNVERIFIED",settings="UNVERIFIED",engineering_release=false}));
                    return hit?1:3;
                }finally{Observe(child,true);}
            }
        }
        int Run(string[] args) {
            CheckEnvironment();
            SwWorker.Fresh(destination);
            reserved=true;
            stage="private_desktop";
            using(var isolation=new LabIsolation(null)){
                var command=new[]{"--private-worker",isolation.Name}.Concat(args).ToArray();
                string self=typeof(Lab).Assembly.Location;
                using(var p=isolation.Spawn(self,destination,command)){
                    try {
                        stage="worker_wait";
                        workerPid=p.Id;
                        workerStart=p.StartTime.ToString("o");
                        if(!p.WaitForExit(300000)){
                            timedOut=true;
                            throw new TimeoutException("worker exceeded 300 seconds");
                        }
                    }finally{Observe(p,false);}
                    stage="job_drain";
                    isolation.WaitEmpty();
                    stage="worker_result";
                    Job.Need((p.ExitCode==1||p.ExitCode==3) && File.Exists(Path.Combine(destination,"worker.json")),
                        "worker failure; inspect isolated evidence");
                    Only(0);
                    stage="supervisor_receipt";
                    var outcome=new {schema=1,tool="sw.lab",environment,status=p.ExitCode==1?"INTERFERENCE":"UNVERIFIED",
                        job_sha256=approved,operation=input.Operation,worker_exit_code=p.ExitCode,sw_exit_code=0,
                        active_job_processes=0,events="UNVERIFIED",settings="UNVERIFIED",engineering_release=false};
                    string json=Job.Json(outcome);
                    SwWorker.NewFile(Path.Combine(destination,"lab.json"),json);
                    Console.WriteLine(json);
                    return p.ExitCode;
                }
            }
        }
        [STAThread] static int Main(string[] args) {
            bool test=args.Length>0 && args[0]=="--test-child";
            bool worker=test || args.Length>=2 && args[0]=="--private-worker";
            Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
            if(!worker)Console.OutputEncoding=Job.Utf8;
            Lab request=null;
            try{
                if(test)return IsolationTest.Child(args);
                if(args.Length>0 && args[0]=="--isolation-test")return IsolationTest.Run(args);
                if(args.Length==1 && args[0]=="--help"){
                    Console.WriteLine(Job.Json(new {schema=1,status="OK",tool="sw.lab",cad_started=false,
                        offline="--isolation-test --out NEW_DIRECTORY",
#if MATES
                        usage="Use sw mate-execute with a separately reviewed job, templates, DOF and exclusive monitored authorization.",
#else
                        usage="(--isolated-vm | --controlled-local) --job JOB.JSON --sha256 REVIEWED_DIGEST --app SLDWORKS.EXE --out NEW_DIRECTORY [--template BLANK.PRTDOT]",
#endif
                        safety="Prefer a dedicated disposable VM. Controlled local requires separate risk approval and monitoring. All paths absolute. No verified success exit code."}));
                    return 0;
                }
                if(worker){
                    using(var isolation=new LabIsolation(args[1])){
                        request=new Lab(args.Skip(2).ToArray(),true);
                        request.CheckEnvironment();
                        return request.Work(isolation);
                    }
                }
                request=new Lab(args,false);
                bool created;
                using(var gate=new Mutex(false,@"Local\MechRunbook_SwLab",out created)){
                    Job.Need(created,"another lab execution is active");
                    return request.Run(args);
                }
            } catch(Exception ex){
                string json=request!=null?request.Failure(ex,worker):Job.Json(new{
                    schema=1,tool="sw.lab",status="ERROR",error=Error(ex),engineering_release=false});
                if(!worker)Console.WriteLine(json);
                if(request!=null && (worker || request.reserved))try{
                    string file=worker?"worker-error.json":"lab-error.json";
                    SwWorker.NewFile(Path.Combine(request.destination,file),json);
                }catch(IOException){}catch(UnauthorizedAccessException){}
                return 2;
            }
        }
    }
}
