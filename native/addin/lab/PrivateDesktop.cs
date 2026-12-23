using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Linq;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // Launch only our own binary on a previously attested MR desktop.
    // Neither switch the input desktop nor add this client to the SW job.
    internal static class PrivateDesktop {
        [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)]
        struct Startup {
            public int size;
            public string reserved,desktop,title;
            public uint x,y,width,height,xchars,ychars,fill,flags;
            public ushort show,reserved2;
            public IntPtr more,input,output,error;
        }
        [StructLayout(LayoutKind.Sequential)] struct Info { public IntPtr process,thread; public int pid,tid; }
        [StructLayout(LayoutKind.Sequential)]
        struct Limit { public long user,job; public uint flags; public UIntPtr min,max; public uint active; public UIntPtr affinity; public uint priority,scheduling; }
        [StructLayout(LayoutKind.Sequential)]
        struct Extended { public Limit limits; public ulong r,w,o,rb,wb,ob; public UIntPtr p,j,pp,jp; }
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool CreateProcess(string path,StringBuilder cmd,IntPtr a,IntPtr b,bool inherit,uint flags,IntPtr env,string directory,ref Startup startup,out Info child);
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr OpenJobObject(uint access,bool inherit,string name);
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr security,string name);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool IsProcessInJob(IntPtr process,IntPtr job,out bool member);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr h,int kind,ref Extended value,int size);
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool QueryFullProcessImageName(IntPtr handle,uint flags,StringBuilder name,ref int size);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateProcess(IntPtr handle,uint code);
        [DllImport("kernel32.dll",SetLastError=true)] static extern uint ResumeThread(IntPtr h);
        [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr GetStdHandle(int id);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool GetHandleInformation(IntPtr handle,out uint flags);
        [DllImport("kernel32.dll",SetLastError=true)] static extern uint GetFileType(IntPtr h);
        [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
        [DllImport("user32.dll",SetLastError=true)] static extern IntPtr GetThreadDesktop(uint tid);
        [DllImport("user32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool GetUserObjectInformation(IntPtr h,int what,StringBuilder value,int size,out int count);
        [DllImport("user32.dll",SetLastError=true)] static extern uint GetWindowThreadProcessId(IntPtr window,out int pid);
        static readonly Stopwatch Timer=Stopwatch.StartNew();
        static string root,log,tag,desktop,stage;
        static int pid;
        static uint tid;
        static long ticks;
        static IntPtr frame;
        static bool worker;
        static void Native(bool ok){if(!ok)throw new Win32Exception(Marshal.GetLastWin32Error());}
        static void Record(object data){
            if(log==null)return;
            using(var file=new FileStream(log,FileMode.Append,FileAccess.Write,FileShare.Read))
            using(var w=new StreamWriter(file,LiveWire.Utf8))w.WriteLine(LiveWire.Utf8.GetString(LiveWire.Encode(data)));
        }
        internal static void Trace(string name,object details=null){
            stage=name;
            Record(new{stage,role=worker?"worker":"launcher",utc=DateTime.UtcNow.ToString("o"),offset_ms=Timer.Elapsed.TotalMilliseconds,details});
        }
        internal static void Failure(Exception ex){
            try {
                var native=ex as Win32Exception;
                Record(new{role=worker?"worker":"launcher",stage="error",failed_stage=stage,utc=DateTime.UtcNow.ToString("o"),
                    type=ex.GetType().Name,hresult=ex.HResult,win32=native==null?(int?)null:native.NativeErrorCode});
            } catch {}
            Console.Error.WriteLine(ex.GetType().Name);
        }
        static void Regular(string path,bool dir) {
            var attr=File.GetAttributes(path);
            LiveWire.Check((attr&FileAttributes.ReparsePoint)==0 && ((attr&FileAttributes.Directory)!=0)==dir);
            for(var p=Directory.GetParent(path);p!=null;p=p.Parent)
                LiveWire.Check(p.Exists && (p.Attributes&FileAttributes.ReparsePoint)==0);
        }
        static D Read(string file){
            var path=Path.Combine(root,file);
            Regular(path,false);
            LiveWire.Check(new FileInfo(path).Length<=1024*1024);
            return LiveWire.Decode(File.ReadAllBytes(path));
        }
        static void Belongs(IntPtr handle,string name) {
            IntPtr job=OpenJobObject(4,false,name);
            Native(job!=IntPtr.Zero);
            try {
                bool member;
                Native(IsProcessInJob(handle,job,out member));
                LiveWire.Check(member);
            } finally {CloseHandle(job);}
        }
        static void OnDesktop(uint id) {
            var name=new StringBuilder(260);
            int count;
            var h=GetThreadDesktop(id);
            Native(h!=IntPtr.Zero);
            Native(GetUserObjectInformation(h,2,name,name.Capacity*2,out count));
            LiveWire.Check(name.ToString()==desktop);
        }
        internal static void Identity(Process proc) {
            LiveWire.Check(proc.Id==pid && MechRunbook.Native.ExitWatch.Running(proc) &&
                proc.StartTime.ToUniversalTime().Ticks==ticks && !File.Exists(Path.Combine(root,"abort.go")));
            Belongs(proc.Handle,desktop);
            if(worker){
                int owner;
                LiveWire.Check(GetWindowThreadProcessId(frame,out owner)==tid && owner==pid);
                OnDesktop(tid);OnDesktop(GetCurrentThreadId());
            }
        }
        internal static void VerifyFrame(long observed){
            LiveWire.Check(observed==frame.ToInt64());
            int owner;
            LiveWire.Check(GetWindowThreadProcessId(frame,out owner)==tid && owner==pid);
            OnDesktop(tid);
        }
        internal static D Session(){
            var desc=Read(@"session\session.json");
            LiveWire.Check(desc.Count==6 && (string)desc["mode"]=="addin" && (int)desc["protocol"]==1 &&
                (int)desc["pid"]==pid && LiveWire.Integer(desc["started_utc_ticks"])==ticks);
            return desc;
        }
        internal static bool Setup(string[] args){
            worker=args.Length==2 && args[0]=="--private";
            LiveWire.Check(worker || args.Length==0);
            tag=worker?args[1]:Guid.NewGuid().ToString("N");
            LiveWire.Check(Regex.IsMatch(tag,@"\A[a-f0-9]{32}\z"));
            root=Environment.GetEnvironmentVariable("MECHRUNBOOK_EXTERNAL_LAB");
            LiveWire.Check(!String.IsNullOrWhiteSpace(root) && Path.GetFullPath(root)==root &&
                Regex.IsMatch(root,@"\A[A-Za-z]:\\") && root.IndexOf(':',2)<0 &&
                new DriveInfo(Path.GetPathRoot(root)).DriveType==DriveType.Fixed);
            Regular(root,true);
            string path=Path.Combine(root,"external-"+tag+".jsonl");
            if(worker)Regular(path,false);
            else using(new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.Read)){}
            log=path;
            Trace("attestation");
            var own=Read("owner.json");
            var ready=Read("ready.json");
            var sample=Read("modules-loaded.json");
            desktop=(string)own["job"];
            pid=(int)own["pid"];
            ticks=LiveWire.Integer(own["started_utc_ticks"]);
            tid=checked((uint)LiveWire.Integer(sample["window_thread_id"]));
            frame=new IntPtr(LiveWire.Integer(sample["frame"]));
            LiveWire.Check(Regex.IsMatch(desktop,@"\AMR_[a-f0-9]{32}\z") && pid>0 && tid!=0 && frame!=IntPtr.Zero &&
                ticks>0 && !(bool)own["dry_run"] && !(bool)ready["dry_run"] && (int)ready["sw_pid"]==pid &&
                (string)ready["stage"]=="ready" && (int)sample["pid"]==pid && (string)sample["phase"]=="loaded" &&
                LiveWire.Integer(sample["started_utc_ticks"])==ticks && String.Equals((string)ready["session"],
                    Path.Combine(root,@"session\session.json"),StringComparison.OrdinalIgnoreCase));
            Session();
            Trace("owned_process",new{pid,tid});
            using(var proc=Process.GetProcessById(pid)){
                Identity(proc);
                LiveWire.Exclusive(pid);
                LiveWire.Check(String.Equals(Path.GetFileName(proc.MainModule.FileName),"SLDWORKS.exe",StringComparison.OrdinalIgnoreCase));
            }
            if(worker){
                Trace("private_desktop");
                using(var self=Process.GetCurrentProcess())Belongs(self.Handle,"MR_EXT_"+tag);
                OnDesktop(GetCurrentThreadId());
                Trace("desktop_verified");
            }
            return worker;
        }
        static IntPtr Redirected(int number){
            var h=GetStdHandle(number);
            uint flags;
            Native(GetHandleInformation(h,out flags));
            LiveWire.Check(GetFileType(h)==3 && (flags&1)!=0);
            return h;
        }
        internal static int Launch(){
            Trace("redirected_handles");
            var exe=typeof(PrivateDesktop).Assembly.Location;
            Regular(exe,false);
            var startup=new Startup { size=Marshal.SizeOf(typeof(Startup)),desktop=desktop,flags=0x100,
                input=Redirected(-10),output=Redirected(-11),error=Redirected(-12) };
            var command=new StringBuilder("\""+exe+"\" --private "+tag);
            Trace("controller_job");
            var job=CreateJobObject(IntPtr.Zero,"MR_EXT_"+tag);
            int error=Marshal.GetLastWin32Error();
            if(job==IntPtr.Zero)throw new Win32Exception(error);
            try {
                LiveWire.Check(error!=183);
                var limit=new Extended();limit.limits.flags=0x2000;
                Native(SetInformationJobObject(job,9,ref limit,Marshal.SizeOf(typeof(Extended))));
                Trace("launch_suspended");
                Info child;
                Native(CreateProcess(exe,command,IntPtr.Zero,IntPtr.Zero,true,0x08000004,IntPtr.Zero,Path.GetDirectoryName(exe),ref startup,out child));
                bool assigned=false;
                try {
                    Native(AssignProcessToJobObject(job,child.process));assigned=true;
                    using(var held=Process.GetProcessById(child.pid)){
                        Belongs(held.Handle,"MR_EXT_"+tag);
                        var image=new StringBuilder(32768);int length=image.Capacity;
                        Native(QueryFullProcessImageName(held.Handle,0,image,ref length));
                        LiveWire.Check(String.Equals(image.ToString(),exe,StringComparison.OrdinalIgnoreCase));
                        Trace("resume_sta",new{child.pid});
                        Native(ResumeThread(child.thread)==1);
                        var proof=new D();
                        LiveWire.Check(MechRunbook.Native.ExitWatch.Observe(proof,held,"worker",605000));
                        Trace("worker_exit",proof);
                        return (int)proof["worker_exit_code"];
                    }
                } finally {
                    if(!assigned)TerminateProcess(child.process,995);
                    CloseHandle(child.thread);CloseHandle(child.process);
                }
            } finally {CloseHandle(job);}
        }
    }
}
