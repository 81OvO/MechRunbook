using System;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.ComponentModel;

namespace MechRunbook.Native {
    internal sealed class LabIsolation : IDisposable {
        [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)]
        struct StartInfo {
            public int size;
            public string reserved, desktop, title;
            public uint x,y,width,height,xchars,ychars,fill,flags;
            public ushort show,reserved2;
            public IntPtr more,input,output,error;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct Info { public IntPtr process, thread; public int pid,tid; }
        [StructLayout(LayoutKind.Sequential)]
        struct Limit { public long user,job; public uint flags; public UIntPtr min,max; public uint active; public UIntPtr affinity; public uint priority,scheduling; }
        [StructLayout(LayoutKind.Sequential)]
        struct Extended {
            public Limit limits;
            public ulong reads,writes,others,readBytes,writeBytes,otherBytes;
            public UIntPtr processLimit,jobLimit,procPeak,jobPeak;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct Stats {
            public long user,kernel,periodUser,periodKernel;
            public uint faults,total,live,dead;
        }
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)]
        static extern bool CreateProcess(string path,StringBuilder command,IntPtr sa,IntPtr ta,bool inherit,
            uint flags,IntPtr env,string directory,ref StartInfo startup,out Info proc);
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool QueryFullProcessImageName(IntPtr handle,uint flags,StringBuilder name,ref int size);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateProcess(IntPtr process,uint code);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateJobObject(IntPtr job,uint code);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool IsProcessInJob(IntPtr process,IntPtr job,out bool member);
        [DllImport("kernel32.dll",SetLastError=true)] static extern uint ResumeThread(IntPtr thread);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool CloseHandle(IntPtr handle);
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr unused,string name);
        [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr OpenJobObject(uint access,bool inherit,string name);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr handle,int type,ref Extended limits,int size);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr handle,int type,out Stats info,int size,IntPtr unused);
        [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
        [DllImport("user32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern IntPtr CreateDesktop(string name,string device,IntPtr dm,uint flags,uint rights,IntPtr sa);
        [DllImport("user32.dll",SetLastError=true)] static extern bool CloseDesktop(IntPtr desktop);
        [DllImport("user32.dll",SetLastError=true)] static extern IntPtr GetThreadDesktop(uint tid);
        [DllImport("user32.dll",SetLastError=true,CharSet=CharSet.Unicode)] static extern bool GetUserObjectInformation(IntPtr h,int what,StringBuilder value,int size,out int count);
        [DllImport("user32.dll",SetLastError=true)] static extern uint GetWindowThreadProcessId(IntPtr h,out int pid);
        internal readonly string Name;
        IntPtr desktop,job;
        readonly bool supervisor;
        internal LabIsolation(string id){
            supervisor=id==null;
            Name=id??"MR_"+Guid.NewGuid().ToString("N");
            try{
                if(supervisor) {
                    job=CreateJobObject(IntPtr.Zero,Name);
                    Check(job!=IntPtr.Zero);
                    if(Marshal.GetLastWin32Error()==183){
                        CloseHandle(job);job=IntPtr.Zero;
                        throw new InvalidOperationException("Job name already in use");
                    }
                    var limit=new Extended();limit.limits.flags=0x2000; // kill only this job on last close
                    Check(SetInformationJobObject(job,9,ref limit,Marshal.SizeOf(typeof(Extended))));
                    desktop=CreateDesktop(Name,null,IntPtr.Zero,0,0x1ff,IntPtr.Zero);Check(desktop!=IntPtr.Zero);
                }else {
                    Job.Need(System.Text.RegularExpressions.Regex.IsMatch(Name,@"\AMR_[a-f0-9]{32}\z"),"private execution context required");
                    VerifyDesktop(GetCurrentThreadId());
                    job=OpenJobObject(4,false,Name);Check(job!=IntPtr.Zero);
                    using(var self=Process.GetCurrentProcess()) Membership(self.Handle);
                    CloseHandle(job);job=IntPtr.Zero; // supervisor alone holds the lifetime handle
                }
            }catch{Dispose();throw;}
        }
        static void Check(bool ok){if(!ok)throw new Win32Exception(Marshal.GetLastWin32Error());}
        void VerifyDesktop(uint tid){
            var s=new StringBuilder(260);int n;
            Check(GetUserObjectInformation(GetThreadDesktop(tid),2,s,s.Capacity*2,out n));
            Job.Need(s.ToString()==Name,"private desktop mismatch");
        }
        void Membership(IntPtr process){
            IntPtr handle=job==IntPtr.Zero?OpenJobObject(4,false,Name):job;
            Check(handle!=IntPtr.Zero);
            try{
                bool member;
                Check(IsProcessInJob(process,handle,out member));
                Job.Need(member,"process is not owned by this job");
            }finally{if(job==IntPtr.Zero)CloseHandle(handle);}
        }
        internal void VerifyOutside(){
            Job.Need(supervisor && job!=IntPtr.Zero,"supervisor required");
            using(var self=Process.GetCurrentProcess()){
                bool member;
                Check(IsProcessInJob(self.Handle,job,out member));
                Job.Need(!member,"supervisor unexpectedly in test Job");
            }
        }
        internal void VerifyWindow(Process process,IntPtr window) {
            VerifyDesktop(GetCurrentThreadId());
            Job.Need(!supervisor && !process.HasExited,"lost isolated process");
            Membership(process.Handle);
            int pid;
            uint tid=GetWindowThreadProcessId(window,out pid);
            Job.Need(tid!=0 && pid==process.Id,"invalid window owner");
            VerifyDesktop(tid);
        }
        static string Quote(string value){
            Job.Need(!string.IsNullOrWhiteSpace(value) && !value.Contains("\"") && !value.EndsWith("\\"),"invalid command-line value");
            if(value=="/r" || value=="/b" || value=="/ForceSoftwareOGL")return value;
            return "\""+value+"\"";
        }
        internal Process Spawn(string exe,string folder,params string[] args){
            var command=new StringBuilder(Quote(exe)+" "+string.Join(" ",args.Select(Quote)));
            var start=new StartInfo {size=Marshal.SizeOf(typeof(StartInfo)),desktop=Name};
            Info info;
            Check(CreateProcess(exe,command,IntPtr.Zero,IntPtr.Zero,false,4|0x08000000,IntPtr.Zero,folder,ref start,out info));
            Process owned=null;
            try{
                // The CLI child is suspended until assigned; CAD inherits the exact same job.
                if(supervisor)Check(AssignProcessToJobObject(job,info.process));
                Membership(info.process);
                owned=Process.GetProcessById(info.pid);
                Membership(owned.Handle);
                var image=new StringBuilder(32768);int size=image.Capacity;
                Check(QueryFullProcessImageName(info.process,0,image,ref size));
                Job.Need(!owned.HasExited && string.Equals(image.ToString(),exe,StringComparison.OrdinalIgnoreCase),"created executable changed");
                Check(ResumeThread(info.thread)==1);
                return owned;
            }catch{
                TerminateProcess(info.process,995); // just-created, still suspended, retained handle
                if(owned!=null)owned.Dispose();
                throw;
            }finally{CloseHandle(info.thread);CloseHandle(info.process);}
        }
        internal void WaitEmpty(){
            for(int k=0;k<80;k++){
                Stats stats;Check(QueryInformationJobObject(job,1,out stats,Marshal.SizeOf(typeof(Stats)),IntPtr.Zero));
                if(stats.live==0)return;
                Thread.Sleep(100);
            }
            throw new TimeoutException("residual job processes");
        }
        public void Dispose(){
            if(job!=IntPtr.Zero){
                if(supervisor)TerminateJobObject(job,995);
                CloseHandle(job);job=IntPtr.Zero;
            }
            if(desktop!=IntPtr.Zero){CloseDesktop(desktop);desktop=IntPtr.Zero;}
        }
    }
}
