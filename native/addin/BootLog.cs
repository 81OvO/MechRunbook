using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
namespace MechRunbook.Live {
    internal enum BootStage {
        Constructed, Connect, Existing, Mode, Root, Apartment, Identity, Cast, Exclusive, Canonical, ProcessId,
        Documents, Callback, DocumentEvent, Copy, IdleEvent, Server, Connected, FirstIdle, IdleFault,
        WakeReady, WakePost, FirstWake, WakePump, WakeClosed,
        Disconnect, Absent, WrongThread, InUse, ServerDispose, IdleRemove, SessionDispose, Disconnected
    }
    // Private diagnostics only. Authorization requires a fresh, owner-only,
    // preprovisioned directory. Never create the session directory or append
    // to caller-owned files. Telemetry failure never changes COM behavior.
    internal sealed class BootLog {
        readonly string directory;
        readonly string id;
        readonly int pid;
        int seq;
        [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
        static bool Private(string path) {
            if(String.IsNullOrWhiteSpace(path) || path.Length>180 ||
                !Regex.IsMatch(path,@"\A[A-Za-z]:\\") || path.IndexOf(':',2)>=0 ||
                Path.GetFullPath(path)!=path ||
                !Regex.IsMatch(Path.GetFileName(path),@"\ABoot-[a-f0-9]{32}\z") ||
                new DriveInfo(path.Substring(0,3)).DriveType!=DriveType.Fixed) return false;
            var dir=new DirectoryInfo(path);
            string here=dir.Root.FullName;
            foreach(string item in path.Substring(3).Split('\\')) {
                if(item.TrimEnd(' ','.')!=item || item.Length==0) return false;
                here=Path.Combine(here,item);
                var attr=File.GetAttributes(here);
                if((attr & (FileAttributes.ReparsePoint|FileAttributes.Directory))!=FileAttributes.Directory)
                    return false;
            }
            var acl=dir.GetAccessControl(AccessControlSections.Access|AccessControlSections.Owner);
            using(var identity=WindowsIdentity.GetCurrent()) {
                var user=identity.User;
                if(!acl.AreAccessRulesProtected || !user.Equals(acl.GetOwner(typeof(SecurityIdentifier))))return false;
                var rules=acl.GetAccessRules(true,true,typeof(SecurityIdentifier));
                if(rules.Count!=1) return false;
                var rule=(FileSystemAccessRule)rules[0];
                return user.Equals(rule.IdentityReference) && rule.AccessControlType==AccessControlType.Allow &&
                    rule.PropagationFlags==PropagationFlags.None && rule.FileSystemRights==FileSystemRights.FullControl &&
                    rule.InheritanceFlags==(InheritanceFlags.ObjectInherit|InheritanceFlags.ContainerInherit);
            }
        }
        internal BootLog() {
            try {
                string path=Environment.GetEnvironmentVariable("MECHRUNBOOK_LIVE_DIAG");
                if(!Private(path))return;
                using(var p=Process.GetCurrentProcess())pid=p.Id;
                id=Guid.NewGuid().ToString("N");
                directory=path;
                Begin(BootStage.Constructed);
            } catch {}
        }
        internal FileStream OpenDrain(string lab) {
            if(!Private(directory) || Path.GetDirectoryName(directory)!=Path.GetDirectoryName(lab) ||
                attached!=detached || failures!=0) throw new InvalidOperationException();
            return new FileStream(Path.Combine(directory,id+"-drain.jsonl"),FileMode.CreateNew,FileAccess.Write,FileShare.Read);
        }
        int attached,detached,failures;
        internal void Connection(string kind,string action,Exception ex) {
            if(ex!=null)failures++;
            else if(action=="advise")attached++;
            else if(action=="unadvise")detached++;
            ConnectionRecord(kind,action,ex);
        }
        internal void Summary(){ConnectionRecord("all","summary",null);}
        int events;
        void ConnectionRecord(string kind,string action,Exception ex) {
            if(directory==null)return;
            try {
                int n=Interlocked.Increment(ref events);
                if((n>2048 && action!="summary") || !Private(directory))return;
                string file=Path.Combine(directory,id+"-events-"+n.ToString("D5",CultureInfo.InvariantCulture)+".json");
                string line=String.Format(CultureInfo.InvariantCulture,
                    "{{\"utc\":\"{0:o}\",\"sequence\":{1},\"pid\":{2},\"managed_tid\":{3},\"os_tid\":{4},\"stage\":\"ConnectionPoint\",\"source\":\"{5}\",\"action\":\"{6}\",\"advised\":{7},\"unadvised\":{8},\"errors\":{9},\"hresult\":{10}}}",
                    DateTime.UtcNow,n,pid,Thread.CurrentThread.ManagedThreadId,GetCurrentThreadId(),kind,action,
                    attached,detached,failures,ex==null?"null":"\"0x"+unchecked((uint)ex.HResult).ToString("X8",CultureInfo.InvariantCulture)+"\"");
                byte[] bytes=Encoding.ASCII.GetBytes(line+"\n");
                using(var f=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.Read)) {
                    f.Write(bytes,0,bytes.Length);f.Flush(true);
                }
            } catch {}
        }
        internal void Listeners(int started,int retired,int joined,int handles,int discarded,double ms,bool clean) {
            if(directory==null)return;
            try {
                if(!Private(directory))return;
                string file=Path.Combine(directory,id+"-listeners.json");
                string line=String.Format(CultureInfo.InvariantCulture,
                    "{{\"utc\":\"{0:o}\",\"pid\":{1},\"managed_tid\":{2},\"os_tid\":{3},\"stage\":\"ListenerSummary\",\"started\":{4},\"retired\":{5},\"joined\":{6},\"active_pipes\":{7},\"discarded\":{8},\"elapsed_ms\":{9:F3},\"clean\":{10}}}",
                    DateTime.UtcNow,pid,Thread.CurrentThread.ManagedThreadId,GetCurrentThreadId(),started,retired,joined,handles,discarded,ms,clean?"true":"false");
                byte[] bytes=Encoding.ASCII.GetBytes(line+"\n");
                using(var stream=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.Read)) {
                    stream.Write(bytes,0,bytes.Length);stream.Flush(true);
                }
            } catch {}
        }
        internal void WakeSummary(int posted,int received,int used,int errors) {
            if(directory==null)return;
            try {
                if(!Private(directory))return;
                string file=Path.Combine(directory,id+"-wake.json");
                string line=String.Format(CultureInfo.InvariantCulture,
                    "{{\"utc\":\"{0:o}\",\"pid\":{1},\"managed_tid\":{2},\"os_tid\":{3},\"stage\":\"WakeSummary\",\"posted\":{4},\"received\":{5},\"pumped\":{6},\"errors\":{7}}}",
                    DateTime.UtcNow,pid,Thread.CurrentThread.ManagedThreadId,GetCurrentThreadId(),posted,received,used,errors);
                byte[] bytes=Encoding.ASCII.GetBytes(line+"\n");
                using(var stream=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.Read)) {
                    stream.Write(bytes,0,bytes.Length);stream.Flush(true);
                }
            } catch {}
        }
        internal void Begin(BootStage stage) { Record(stage,"enter",null); }
        internal bool Refuse(BootStage stage) { Record(stage,"refused",null);return false; }
        internal void Failed(BootStage stage,Exception ex) { Record(stage,"exception",ex); }
        internal void End(BootStage stage,bool ok) { Record(stage,ok?"ok":"failed",null); }
        void Record(BootStage stage,string outcome,Exception ex) {
            if(directory==null)return;
            try {
                int n=Interlocked.Increment(ref seq);
                if(n<=0 || n>64 || !Private(directory))return;
                string file=Path.Combine(directory,id+"-"+n.ToString("D3",CultureInfo.InvariantCulture)+".json");
                string line=String.Format(CultureInfo.InvariantCulture,
                    "{{\"utc\":\"{0:o}\",\"sequence\":{1},\"pid\":{2},\"managed_tid\":{3},\"os_tid\":{4},\"apartment\":\"{5}\",\"stage\":\"{6}\",\"outcome\":\"{7}\",\"hresult\":{8}}}",
                    DateTime.UtcNow,n,pid,Thread.CurrentThread.ManagedThreadId,GetCurrentThreadId(),
                    Thread.CurrentThread.GetApartmentState(),stage,outcome,
                    ex==null?"null":"\"0x"+unchecked((uint)ex.HResult).ToString("X8",CultureInfo.InvariantCulture)+"\"");
                byte[] bytes=Encoding.ASCII.GetBytes(line+"\n");
                using(var f=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.Read)) {
                    f.Write(bytes,0,bytes.Length); f.Flush(true);
                }
            } catch {}
        }
    }
}
