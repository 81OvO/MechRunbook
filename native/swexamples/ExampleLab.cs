using System;
using System.IO;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Threading;
using System.Linq;
using System.Globalization;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;
using Env=System.Environment;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
  internal sealed partial class ExampleLab {
    static readonly string[] ServerArgs={"/r","/b","/ForceSoftwareOGL"};
    readonly Stopwatch elapsed=Stopwatch.StartNew();
    int rotPasses,rotMatches,rotObjects,rotRetries,startupPolls;
    const string Mode="MECHRUNBOOK_LIVE_MODE",Root="MECHRUNBOOK_LIVE_ROOT";
    const string Diagnostic="MECHRUNBOOK_LIVE_DIAG";
    readonly string kind="none",exitKind="wm";
    readonly bool dry;
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window,out int pid);
    readonly string folder,app,axisMode,axisSource;
    readonly double axisLead,positionMm;
    bool FiveMode { get {return axisMode!=null && axisMode.StartsWith("five-",StringComparison.Ordinal);} }
    bool FormMode { get {return axisMode!=null && axisMode.StartsWith("form-",StringComparison.Ordinal);} }
    bool ShopMode {get{return axisMode=="manufacture";}}
    bool RotaryMode {get{return axisMode=="rotary-issue" || axisMode=="rotary-reopen";}}
    bool BridgeMode {get{return axisMode=="bridge-issue";}}
    bool SimulationMode {get{return axisMode=="simulation-probe" || axisMode=="simulation-solve";}}
    double? ReportLead { get {return FiveMode||FormMode||ShopMode||SimulationMode||RotaryMode||BridgeMode?(double?)null:axisLead;} }
    readonly string[] templates;
    readonly string[] hashes;
    readonly SwRelease release;
    readonly D state=new D{{"engineering_release",false},{"sw_exit_code",null},{"sw_exit_hex",null},
                           {"close_posted",false},{"load_code",null},{"unload_code",null}};
    string stage="init";
    string At(string name) {return Path.Combine(folder,name);}
    string Session {get{return At(@"session\session.json");}}
    static readonly string Self=typeof(ExampleLab).Assembly.Location;
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool CreateDirectoryW(string path,IntPtr unused);
    [DllImport("user32.dll",SetLastError=true)]
    static extern bool PostMessage(IntPtr hwnd,uint msg,IntPtr w,IntPtr l);
    [DllImport("ole32.dll")] static extern int CreateBindCtx(uint flags,out IBindCtx ctx);
    static void Drop(object o){if(o!=null && Marshal.IsComObject(o))Marshal.ReleaseComObject(o);}
    static string Canonical(string value) {
        Job.Need(Job.Local(value)==value && !value.EndsWith("\\"),"expected absolute local canonical path");
        return value;
    }
    ExampleLab(string[] args,bool worker) {
        Job.Need(args.Length>=3 && args.Length%2==1 &&
            (args[0]=="--dry-run" || args[0]=="--controlled-local"),"explicit run mode required");
        dry=args[0]=="--dry-run";
        var values=new Dictionary<string,string>();
        var allowed=dry?new[]{"--out"}:
            new[]{"--app","--part","--assembly","--drawing","--out","--axis","--lead-mm","--source","--position-mm"};
        for(int i=1;i<args.Length;i+=2) {
            Job.Need(allowed.Contains(args[i]) && !String.IsNullOrWhiteSpace(args[i+1]),"unknown option");
            values.Add(args[i],args[i+1]);
        }
        folder=Canonical(values["--out"]);
        values.TryGetValue("--axis",out axisMode);
        Job.Need((axisMode=="position-check")==values.ContainsKey("--position-mm"),"position argument mismatch");
        if(axisMode=="position-check"){
            Job.Need(double.TryParse(values["--position-mm"],NumberStyles.Float,CultureInfo.InvariantCulture,out positionMm)
                && Job.Finite(positionMm) && Math.Abs(positionMm)>.1 && Math.Abs(positionMm)<65,"invalid expected travel");
            state["expected_position_mm"]=positionMm;
        }
        if(axisMode!=null){
            Job.Need(new[]{"position","position-check","probe","build","variant","verify","draw","update","inspect-drawings",
                "retrofit","retrofit-verify","retrofit-draw","five-build","five-draw","five-verify","five-issue","five-reopen",
                "form-build","form-draw","form-verify","manufacture","rotary-issue","rotary-reopen","bridge-issue"
#if SIMULATION
                ,"simulation-probe","simulation-solve"
#endif
                }.Contains(axisMode),
                "unknown axis operation");
            if(FiveMode||FormMode||ShopMode||SimulationMode||RotaryMode||BridgeMode) Job.Need(!values.ContainsKey("--lead-mm"),"unexpected axis lead");
            else Job.Need(double.TryParse(values["--lead-mm"],NumberStyles.AllowDecimalPoint,CultureInfo.InvariantCulture,out axisLead)
                && Job.Finite(axisLead) && axisLead>=0.5 && axisLead<=20,"lead must be within 0.5 to 20 mm/rev");
            bool input=axisMode!="probe" && axisMode!="build" && axisMode!="five-build" && axisMode!="five-issue" && !ShopMode && !SimulationMode;
            Job.Need(input==values.ContainsKey("--source"),"axis input folder mismatch");
            if(input){
                axisSource=Canonical(values["--source"]);
                Job.Regular(axisSource,true);
                Job.Need(!folder.StartsWith(axisSource+"\\",StringComparison.OrdinalIgnoreCase),"source and destination must be separate");
            }
            state["axis_mode"]=axisMode;
            state["lead_mm_rev"]=ReportLead;
        } else Job.Need(!values.ContainsKey("--lead-mm") && !values.ContainsKey("--source"),"unexpected axis arguments");
        if(!dry){
            templates=new[]{Canonical(values["--part"]),Canonical(values["--assembly"]),Canonical(values["--drawing"])};
            var extensions=new[]{".prtdot",".asmdot",".drwdot"};
            for(int k=0;k<3;k++){
                Job.Regular(templates[k],false);
                Job.Need(Same(Path.GetExtension(templates[k]),extensions[k]) && new FileInfo(templates[k]).Length>0,"wrong template");
            }
            hashes=templates.Select(Job.Sha).ToArray();
            state["template_sha256"]=hashes;
        }
        state["sw_arguments"]=ServerArgs;
        state["load_mode"]="none";
        state["exit_mode"]=exitKind;
        state["manual_drag_verified"]=false;
        if(!dry) {
            app=Canonical(values["--app"]);
            state["sw_command_line"]="\""+app+"\" "+String.Join(" ",ServerArgs);
            release=SwRelease.Read(app);
        }
        Job.Need(At("session").Length<200,"shorter scratch folder required");
        if(worker)Job.Regular(folder,true);
        else Job.Regular(Path.GetDirectoryName(folder),true);
        state["dry_run"]=dry;
        state["pid"]=Process.GetCurrentProcess().Id;
        state["started"]=Now();
    }
    void VerifyInputs(){
        if(!dry)Job.Need(hashes.SequenceEqual(templates.Select(Job.Sha)),"template changed");
    }
    static bool Same(string a,string b){return String.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
    void FirstError(Exception ex){
        if(state.ContainsKey("operation_error"))return;
        state["operation_error"]=Err(ex);
        state["failed_stage"]=stage;
        Trace("first_failure",new{failed=stage,error=Err(ex)});
    }
    void NoAddin(Process child,string phase){
        var items=Modules(child,phase);
        Job.Need(!File.Exists(Session) && !items.Any(m=>Same(m.ModuleName,"MechRunbook.Addin.dll")),
            "MechRunbook session or module unexpectedly present");
    }
    static string Now(){return DateTime.UtcNow.ToString("o");}
    static object Err(Exception ex){return new{type=ex.GetType().Name,message=ex.Message,hresult=ex.HResult,stack=ex.StackTrace};}
    static void Write(string path,object data) {
        string tmp=path+"."+Guid.NewGuid().ToString("N");
        using(var f=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
        using(var s=new StreamWriter(f,Job.Utf8))s.WriteLine(Job.Json(data));
        File.Move(tmp,path);
    }
    static D Read(string path) {
        Job.Regular(path,false);
        return new JavaScriptSerializer().Deserialize<D>(File.ReadAllText(path,Job.Utf8));
    }
    void Trace(string operation,object details=null) {
        stage=operation;
        File.AppendAllText(At("events.jsonl"),Job.Json(new{utc=Now(),offset_ms=elapsed.Elapsed.TotalMilliseconds,stage,details})+"\n",Job.Utf8);
    }
    void StopCheck() {
        if(File.Exists(At("abort.go")))throw new OperationCanceledException("abort.go");
    }
    void Signal(string name,object details=null) {
        StopCheck(); Trace(name,details);
        Write(At(name+".json"),new{utc=Now(),stage=name,dry_run=dry,sw_pid=dry?null:state["sw_pid"],
            session=dry || kind=="none"?null:Session,details});
    }
    static void Exclusive(int pid) {
        var sessions=Process.GetProcessesByName("SLDWORKS");
        try { Job.Need(pid==0 ? sessions.Length==0 : sessions.Length==1 && sessions[0].Id==pid,
                         "preexisting, missing or unexpected SOLIDWORKS process"); }
        finally {foreach(var p in sessions)p.Dispose();}
    }
    ISldWorks Resolve(int id) {
        Trace("rot_scan",new{pid=id,pass=++rotPasses});
        IBindCtx ctx; Marshal.ThrowExceptionForHR(CreateBindCtx(0,out ctx));
        IRunningObjectTable rot=null; IEnumMoniker items=null;
        try {
            ctx.GetRunningObjectTable(out rot);rot.EnumRunning(out items);
            var slot=new IMoniker[1];
            while(items.Next(1,slot,IntPtr.Zero)==0) {
                try {
                    string entry;
                    try {slot[0].GetDisplayName(ctx,null,out entry);} catch(COMException) {continue;}
                    entry=entry.TrimStart('!').ToLowerInvariant();
                    if(entry!="solidworks_pid_"+id && entry!="sldworks_pid_"+id)continue;
                    Trace("rot_match",new{pid=id,entry,match=++rotMatches});
                    object obj=null;
                    try {
                        int hr=rot.GetObject(slot[0],out obj);
                        Trace("rot_get",new{pid=id,hresult=hr,non_null=obj!=null});
                        Marshal.ThrowExceptionForHR(hr);
                        if(obj==null)return null;
                        ++rotObjects;
                        var bound=(ISldWorks)obj;
                        Trace("rot_identity",new{pid=id});
                        Job.Need(bound.GetProcessID()==id,"ROT identity mismatch");
                        Trace("rot_bound",new{pid=id});
                        obj=null;
                        return bound;
                    } finally {Drop(obj);}
                } finally {Drop(slot[0]);}
            }
            return null;
        } finally {Drop(items);Drop(rot);Drop(ctx);}
    }
    static IntPtr Frame(ISldWorks sw) {
        var frame=(IFrame)sw.Frame();
        try{return new IntPtr(frame.GetHWndx64());}finally{Drop(frame);}
    }
    Process Spawn(LabIsolation isolation) {
        string root=Env.GetEnvironmentVariable(Root),mode=Env.GetEnvironmentVariable(Mode);
        string prior=Env.GetEnvironmentVariable(Diagnostic);
        try {
            Env.SetEnvironmentVariable(Mode,kind=="none"?null:"controlled-local");
            Env.SetEnvironmentVariable(Root,kind=="none"?null:At("session"));
            Env.SetEnvironmentVariable(Diagnostic,null);
            return dry ? isolation.Spawn(Self,folder,new[]{"--dry-child",isolation.Name,folder,kind,"-",exitKind}
                            .Concat(ServerArgs).ToArray()) : isolation.Spawn(app,folder,ServerArgs);
        } finally {Env.SetEnvironmentVariable(Root,root);Env.SetEnvironmentVariable(Mode,mode);Env.SetEnvironmentVariable(Diagnostic,prior);}
    }
    static int DryChild(string[] args) {
        using(new LabIsolation(args[1])){
            string folder=Canonical(args[2]);
            Job.Need(args.Skip(6).SequenceEqual(ServerArgs) &&
                     Env.CommandLine.EndsWith(" "+String.Join(" ",ServerArgs),StringComparison.Ordinal),"wrong dry switches");
            bool bare=args[3]=="none";
            Job.Need(Env.GetEnvironmentVariable(Root)==(bare?null:Path.Combine(folder,"session")) &&
                Env.GetEnvironmentVariable(Mode)==(bare?null:"controlled-local") &&
                Env.GetEnvironmentVariable(Diagnostic)==(args[4]=="-"?null:args[4]),"child scope");
            Write(Path.Combine(folder,"child-verified.json"),new{utc=Now(),env=true,job=args[1],dry_server_arguments=args.Skip(6).ToArray()});
            for(int i=0;i<6000;i++){
                if(File.Exists(Path.Combine(folder,"dry-close.go"))){
                    return 0;
                }
                Thread.Sleep(20);
            }
            return 2;
        }
    }
    void Settle(Process child,bool afterUnload) {
        // This worker is a separate process. Leave the server's STA free of
        // automation calls, including status polling, throughout the interval.
        string label=afterUnload?"preclose_settle":"startup_settle";
        int delay=afterUnload?6000:3000;
        Trace(label,new{milliseconds=delay});
        var clock=Stopwatch.StartNew();
        while(clock.ElapsedMilliseconds<delay) {
            if(!afterUnload)StopCheck();
            Job.Need(ExitWatch.Running(child),"owned process exited while settling");
            Thread.Sleep(40);
        }
        state[label+"_ms"]=clock.Elapsed.TotalMilliseconds;
        Trace(label+"_done",state[label+"_ms"]);
    }
    void Exercise(Process child) {
        try {
            for(int i=0;i<100 && !File.Exists(At("child-verified.json"));i++)Thread.Sleep(30);
            Job.Need(File.Exists(At("child-verified.json")),"dry child verification failed");
            var probe=new D();
            Job.Need(!ExitWatch.Observe(probe,child,"probe",0) && (uint)probe["probe_wait_result"]==258 &&
                probe["probe_exit_code"]==null && probe["probe_exit_utc"]==null &&
                !ExitWatch.ValidTimes(1,1,0) && !ExitWatch.ValidTimes(1,2,3) &&
                !ExitWatch.ValidTimes(2,2,1),"dry exit guard");
            state["dry_timeout_probe"]=probe;
            Settle(child,false);
            Signal("ready",new{mode="isolation-only"});
            ExampleModels.DryCheck();
            state["plan_checked"]=true;
        } finally {
            Settle(child,true);
            var close=Stopwatch.StartNew();
            Write(At("dry-close.go"),new{utc=Now()});
            Job.Need(ExitWatch.Observe(state,child,"helper",5000) && (int)state["helper_exit_code"]==0,"dry child did not exit cleanly");
            state["dry_exit_wait_ms"]=close.Elapsed.TotalMilliseconds;
        }
    }
    void Work(LabIsolation isolation) {
        StopCheck();
        VerifyInputs();
        if(!dry)Exclusive(0);
        Trace("spawning",dry?null:state["sw_command_line"]);
        using(var child=Spawn(isolation)){
            string prefix=dry?"helper":"sw";
            try {
                var start=child.StartTime.ToUniversalTime();
                state[prefix+"_pid"]=child.Id; state[prefix+"_start_utc"]=start.ToString("o");
                state[prefix+"_started_utc_ticks"]=start.Ticks;
                var identity=new{pid=child.Id,started_utc_ticks=start.Ticks,job=isolation.Name,dry_run=dry};
                Write(At("owner.json"),identity); Trace("spawned",identity);
                if(dry)Exercise(child);
                else Native(isolation,child,start);
            } finally {
                if(!state.ContainsKey(prefix+"_exit_confirmed"))ExitWatch.Observe(state,child,prefix,0);
            }
        }
    }
    ProcessModule[] Modules(Process child,string phase) {
        child.Refresh();
        var snapshot=child.Modules.Cast<ProcessModule>().ToArray();
        var names=snapshot.Select(m=>m.ModuleName)
            .OrderBy(n=>n,StringComparer.OrdinalIgnoreCase).ToArray();
        Job.Need(names.Length!=0,"no modules in verified process");
        Write(At("modules-"+phase+".json"),new{utc=Now(),phase,pid=child.Id,started_utc_ticks=child.StartTime.ToUniversalTime().Ticks,
            frame=state["frame"],window_thread_id=state["window_thread_id"],names});
        Trace("modules_"+phase,new{count=names.Length});
        return snapshot;
    }
    // No model, feature or solver RCW should stay rooted by the caller
    // while the application is idle or shutting down.
    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    void RunDocuments(ISldWorks sw,Action guard,Action empty,Process child) {
        var models=new ExampleModels(sw,delegate{guard();StopCheck();},guard,Trace,At("models"),templates);
        try{
            if(axisMode==null)models.Run();
            else {
                models.Results.Add("operation",axisMode);
                models.Results.Add("requested_lead_mm_rev",ReportLead);
#if SIMULATION
                if(SimulationMode)models.RunSimulation(axisMode,child,app);
                else
#endif
                if(ShopMode)models.RunManufacture();
                else if(RotaryMode)models.RunRotary(axisMode,axisSource);
                else if(BridgeMode)models.RunBridge(axisSource);
                else if(axisMode=="position" || axisMode=="position-check")
                    models.RunPosition(axisSource,axisLead,axisMode=="position",positionMm);
                else if(FormMode)models.RunFormProject(axisMode,axisSource);
                else if(FiveMode)models.RunFiveProject(axisMode,axisSource);
                else if(axisMode.StartsWith("retrofit",StringComparison.Ordinal))
                    models.RunRetrofit(axisMode,axisLead,axisSource);
                else if(axisMode=="draw" || axisMode=="update" || axisMode=="inspect-drawings")
                    models.RunAxisDrawings(axisMode,axisLead,axisSource);
                else {
                    models.RunAxis(axisMode,axisLead,axisSource);
                }
            }
            Write(At("results.json"),models.Results);
            if(BridgeMode)Job.Need(models.BridgeChecksPassed,"bridge findings retained in results.json");
            state["save_reopen_verified"]=true;
        } catch(Exception ex) {
            FirstError(ex);
            // Keep a self-contained prefix of the append-only stream before
            // cleanup. A later exception or process failure cannot certify it.
            if(BridgeMode)try{
                var events=At("events.jsonl");
                Write(At("bridge-incomplete.json"),new{utc=Now(),stage,error=Err(ex),
                    event_bytes=new FileInfo(events).Length,event_sha256=Job.Sha(events),
                    complete=false,engineering_release=false});
            }catch(Exception capture){state["bridge_capture_error"]=Err(capture);}
            throw;
        }
        finally {
            try{models.CloseOwned();empty();state["documents_closed"]=true;}
            catch(Exception close){state["document_cleanup_error"]=Err(close);throw;}
        }
    }
    static void DrainAutomation(){
        for(int pass=0;pass<2;pass++){
            GC.Collect();GC.WaitForPendingFinalizers();
        }
    }
    // Observe only after the final COM release. A busy process at the
    // deadline still receives its one normal close request after verification.
    // Never turn a missed observation into a successful receipt.
    void ObserveIdle(Process child){
        var watch=Stopwatch.StartNew();
        var previous=child.TotalProcessorTime;
        int quiet=0, samples=0;
        while(watch.ElapsedMilliseconds<12000) {
            Thread.Sleep(250);
            Job.Need(ExitWatch.Running(child),"early exit during release");
            child.Refresh();
            var cpu=child.TotalProcessorTime;
            quiet=(cpu-previous).TotalMilliseconds<=32?quiet+1:0;
            previous=cpu;
            ++samples;
            if(watch.ElapsedMilliseconds>=3000 && quiet>=4)break;
        }
        state["release_idle_ms"]=watch.Elapsed.TotalMilliseconds;
        state["release_samples"]=samples;
        state["release_quiet"]=quiet>=4;
    }
    void Native(LabIsolation isolation,Process child,DateTime start) {
        ISldWorks sw=null;
        Trace("registration");
        var clock=Stopwatch.StartNew();
        while(true) {
            StopCheck();
            if(clock.Elapsed.TotalSeconds>=90) throw new TimeoutException("registration");
            Job.Need(ExitWatch.Running(child),"created process exited before attachment");Exclusive(child.Id);
            try {
                if(sw==null)sw=Resolve(child.Id);
                if(sw!=null) {
                    Trace("startup_poll",new{poll=++startupPolls});
                    bool ready=sw.StartupProcessCompleted;
                    Trace(ready?"startup_ready":"startup_not_ready",new{poll=startupPolls,elapsed_ms=clock.Elapsed.TotalMilliseconds});
                    if(ready)break;
                }
            } catch(COMException ex) {
                bool retry=ex.ErrorCode==unchecked((int)0x80010001) || ex.ErrorCode==unchecked((int)0x8001010A);
                string failed=stage;
                if(retry)++rotRetries;
                Trace(retry?"registration_retry":"registration_error",new{failed,error=Err(ex),retry,attempt=rotRetries});
                if(!retry)throw;
            }
            Thread.Sleep(350);
        }
        state["registration_ms"]=clock.Elapsed.TotalMilliseconds;
        Trace("identity");
        var frame=Frame(sw);
        Action guard=delegate {
            Exclusive(child.Id);isolation.VerifyWindow(child,frame);
            Job.Need(ExitWatch.Running(child) && child.StartTime.ToUniversalTime()==start &&
                     sw.GetProcessID()==child.Id && Frame(sw)==frame,"lost owned frame");
            release.VerifyRevision(sw.RevisionNumber());
        };
        Action empty=delegate {
            guard();
            Job.Need(sw.GetDocumentCount()==0 && sw.ActiveDoc==null && !sw.CommandInProgress,"non-empty or busy session");
        };
        release.VerifyImage(SwRelease.Read(child.MainModule.FileName));
        guard();
        int windowPid;
        uint tid=GetWindowThreadProcessId(frame,out windowPid);
        Job.Need(tid!=0 && windowPid==child.Id,"window identity lost");
        state["revision"]=sw.RevisionNumber();state["frame"]=frame.ToInt64();state["window_thread_id"]=tid;
        bool visible=sw.Visible;
        state["sw_visible"]=visible;
        Trace("verified_window",new{window_thread_id=tid,pid=windowPid,sw_visible=visible});
        Exception error=null;
        try {
            Settle(child,false);empty();StopCheck();
            NoAddin(child,"startup");
            Signal("ready",new{mode=axisMode??"drive_and_drawing",lead_mm_rev=ReportLead});
            RunDocuments(sw,guard,empty,child);
            state["component_complete"]=true;
        } catch(Exception ex) {
            FirstError(ex);error=ex;
            Trace("failure",Err(ex));
        }
        var shutdown=Stopwatch.StartNew();
        try {
            empty();
            VerifyInputs();
            DrainAutomation();
            empty();
            state["document_scope_drained"]=true;
            Trace("document_scope_drained",new{documents=0});
            NoAddin(child,"pre_shutdown");
        } catch(Exception ex) {
            state["cleanup_error"]=Err(ex);Trace("cleanup_failure",Err(ex));if(error==null)error=ex;
        }
        Settle(child,true);
        Trace("shutdown_guard");
        empty();
        NoAddin(child,"pre_close");
        empty();
        state["session_before_close"]=File.Exists(Session);
        Job.Need(!File.Exists(Session),"unexpected session");
        var closeTimer=new Stopwatch();
        {
            GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();GC.WaitForPendingFinalizers();
            int remaining=Marshal.ReleaseComObject(sw);sw=null;
            state["application_rcw_remaining"]=remaining;
            GC.Collect();GC.WaitForPendingFinalizers();
            Exclusive(child.Id);isolation.VerifyWindow(child,frame);
            Job.Need(ExitWatch.Running(child) && child.StartTime.ToUniversalTime()==start &&
                GetWindowThreadProcessId(frame,out windowPid)==tid && windowPid==child.Id,"shutdown identity changed");
            ObserveIdle(child);
            Exclusive(child.Id);isolation.VerifyWindow(child,frame);
            Job.Need(ExitWatch.Running(child) && child.StartTime.ToUniversalTime()==start &&
                GetWindowThreadProcessId(frame,out windowPid)==tid && windowPid==child.Id,"shutdown identity changed");
            Trace("close_request");
            state["pre_close_ms"]=shutdown.Elapsed.TotalMilliseconds;
            closeTimer.Start();
            Job.Need(PostMessage(frame,0x10,IntPtr.Zero,IntPtr.Zero),"WM_CLOSE failed");
            state["close_posted"]=true;
        }
        state["close_call_ms"]=closeTimer.Elapsed.TotalMilliseconds;
        Trace("wait_exit",state["close_call_ms"]);
        bool exited=ExitWatch.Observe(state,child,"sw",45000);
        state["close_to_exit_ms"]=closeTimer.Elapsed.TotalMilliseconds;
        state["shutdown_ms"]=shutdown.Elapsed.TotalMilliseconds;
        state["session_removed"]=!File.Exists(Session);
        Trace("exit_observed",new{exited,elapsed_ms=state["close_to_exit_ms"],removed=state["session_removed"]});
        if(BridgeMode){
            object code;
            var events=At("events.jsonl");
            Write(At("bridge-exit.json"),new{utc=Now(),exited,
                exit_code=state.TryGetValue("sw_exit_code",out code)?code:null,
                operation_error=state.ContainsKey("operation_error"),close_posted=state["close_posted"],
                session_removed=state["session_removed"],release_quiet=state["release_quiet"],
                rcw_remaining=state["application_rcw_remaining"],event_bytes=new FileInfo(events).Length,
                event_sha256=Job.Sha(events),engineering_release=false});
        }
        if(!exited)throw new TimeoutException("application exit not confirmed within 45s: "+state["sw_exit_reason"]);
        Job.Need(!File.Exists(Session),"session survived application shutdown");
        Job.Need((int)state["sw_exit_code"]==0,"nonzero application exit");Exclusive(0);
        VerifyInputs();

        if(error!=null)throw error;
        Job.Need((int)state["application_rcw_remaining"]==0 && (bool)state["document_scope_drained"],"incomplete COM cleanup");
        Job.Need((bool)state["release_quiet"],"no quiet interval after COM release");
        state["bytes_unchanged"]=true;
    }
    int Worker(string job) {
        int status=2;
        try {
            using(var isolation=new LabIsolation(job)) {
                state["job"]=job;Trace("private_worker");
                Work(isolation);Trace("complete");status=dry?0:3;
            }
        } catch(Exception ex){
            if(state.ContainsKey("operation_error")) {
                state["error"]=state["operation_error"];
                if(Job.Json(Err(ex))!=Job.Json(state["error"]))state["shutdown_error"]=Err(ex);
            } else state["error"]=Err(ex);
        }
        state["rot_passes"]=rotPasses;state["rot_matches"]=rotMatches;state["rot_objects"]=rotObjects;
        state["registration_retries"]=rotRetries;state["startup_polls"]=startupPolls;
        state["stage"]=stage;state["finished"]=Now();state["status"]=Status(status);
        Write(At("worker.json"),state);
        return status;
    }
    static string Status(int n){return n==0?"DRY_RUN":n==3?"UNVERIFIED":"ERROR";}
    int Supervisor(string[] args) {
        Job.Need(CreateDirectoryW(folder,IntPtr.Zero),"new local output required");
        int status=2;Process worker=null,child=null;
        state.Remove("close_posted"); state.Remove("load_code"); state.Remove("unload_code");
        var watch=Stopwatch.StartNew();
        try {
            if(!dry)Exclusive(0);
            using(var isolation=new LabIsolation(null)) {
                isolation.VerifyOutside();state["job"]=isolation.Name;
                worker=isolation.Spawn(Self,folder,new[]{"--worker",isolation.Name}.Concat(args).ToArray());
                state["worker_pid"]=worker.Id;
                state["worker_start_utc"]=worker.StartTime.ToUniversalTime().ToString("o");
                double? abort=null;
                while(ExitWatch.Running(worker,100)){
                    if(child==null && File.Exists(At("owner.json"))) {
                        var id=Read(At("owner.json"));
                        Job.Need((string)id["job"]==isolation.Name && (bool)id["dry_run"]==dry,"wrong job");
                        Process observed=null;
                        try {
                            observed=Process.GetProcessById((int)id["pid"]);
                            isolation.Membership(observed.Handle);
                            Job.Need(observed.StartTime.ToUniversalTime().Ticks==Convert.ToInt64(id["started_utc_ticks"]),
                                "process creation mismatch");
                            child=observed;state[dry?"helper_pid":"sw_pid"]=child.Id;
                            state["owner"]=id;
                        } catch(ArgumentException){if(observed!=null)observed.Dispose();}
                    }
                    double elapsed=watch.Elapsed.TotalSeconds;
                    if(File.Exists(At("abort.go")) && abort==null)abort=elapsed;
                    if(elapsed>(axisMode==null?480:900) || (abort.HasValue && elapsed-abort.Value>75) ||
                       (elapsed>165 && !File.Exists(At("ready.json")) && !File.Exists(At("abort.go"))))
                        throw new TimeoutException("hard deadline for private Job");
                }
                Job.Need(ExitWatch.Observe(state,worker,"worker",0),"worker exit unconfirmed");
                isolation.WaitEmpty();state["job_empty"]=true;
                string prefix=dry?"helper":"sw";
                Job.Need(child!=null && ExitWatch.Observe(state,child,prefix,5000),"independent child exit unconfirmed");
                Job.Need(File.Exists(At("worker.json")) && (int)state["worker_exit_code"]==(dry?0:3),"private worker failed");
                if(!dry)Exclusive(0);
                Job.Need((int)state[prefix+"_exit_code"]==0 && (dry || !File.Exists(Session)),
                    "independent exit or session check failed");
                status=(int)state["worker_exit_code"];
            }
        } catch(Exception ex){state["error"]=Err(ex);}
        finally {
            foreach(var owned in new[]{worker,child}) {
                if(owned==null)continue;
                string prefix=owned==worker?"worker":dry?"helper":"sw";
                if(!state.ContainsKey(prefix+"_exit_confirmed")) {
                    state[prefix+"_observed_after_job_dispose"]=true;
                    ExitWatch.Observe(state,owned,prefix,5000);
                }
                owned.Dispose();
            }
        }
        try {
            if(File.Exists(At("worker.json"))) {
                var record=Read(At("worker.json"));
                string prefix=dry?"helper":"sw";
                if(status!=2) {
                    Job.Need((bool)record[prefix+"_exit_confirmed"] && (int)record[prefix+"_exit_code"]==0 &&
                        Object.Equals(record[prefix+"_exit_utc"],state[prefix+"_exit_utc"]) &&
                        (int)record[prefix+"_pid"]==(int)state[prefix+"_pid"],"independent exit observations disagree");
                    VerifyInputs();
                    if(dry)Job.Need((bool)record["plan_checked"],"missing dry probe");
                    else Job.Need((bool)record["bytes_unchanged"] && (bool)record["save_reopen_verified"] &&
                        (bool)record["component_complete"] && (bool)record["documents_closed"] && File.Exists(At("results.json")),
                        "missing example evidence");
                }
                foreach(string field in new[]{"sw_visible","startup_settle_ms","exit_api_called","exit_api_error","window_thread_id","close_posted","session_removed","failed_stage","operation_error","cleanup_error","component_complete",
                    "rot_passes","rot_matches","rot_objects","registration_retries","startup_polls","registration_ms","preclose_settle_ms","session_before_close",
                    "pre_close_ms","close_call_ms","close_to_exit_ms","shutdown_ms","dry_exit_wait_ms","dry_timeout_probe",
                    "release_idle_ms","release_samples","release_quiet","expected_position_mm","application_rcw_remaining","document_scope_drained","bytes_unchanged","documents_closed","plan_checked","save_reopen_verified",
                    "document_cleanup_error","restore_error","shutdown_error"})
                    if(record.ContainsKey(field))state[field]=record[field];
            }
        } catch(Exception ex){state["record_error"]=Err(ex);status=2;}
        state["native_component_passed"]=!dry && status==3;
        state["status"]=Status(status);state["finished"]=Now();state["elapsed_ms"]=watch.Elapsed.TotalMilliseconds;
        Write(At("supervisor.json"),state); Console.WriteLine(Job.Json(state));return status;
    }
    [STAThread] static int Main(string[] args) {
        Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
        try {
            if(args.Length==6+ServerArgs.Length && args[0]=="--dry-child")return DryChild(args);
            if(args.Length>=3 && args[0]=="--worker")return new ExampleLab(args.Skip(2).ToArray(),true).Worker(args[1]);
            Console.OutputEncoding=Job.Utf8;
            bool created;
            var lab=new ExampleLab(args,false);
            using(var gate=new Mutex(false,lab.dry?@"Local\MechRunbook_LiveDry":@"Local\MechRunbook_SwLab",out created)){
                Job.Need(created,"another lab run is active");return lab.Supervisor(args);
            }
        } catch(Exception ex) {Console.WriteLine(Job.Json(new{status="ERROR",error=Err(ex)}));return 2;}
    }
  }
}
