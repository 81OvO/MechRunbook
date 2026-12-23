using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Threading;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    internal sealed class LiveServer : IDisposable {
        const int Clients=8, MaxPending=4;
        readonly int owner=Thread.CurrentThread.ManagedThreadId;
        readonly D session;
        readonly PipeSecurity policy=new PipeSecurity();
        readonly string file;
        readonly object gate=new object(), logGate=new object();
        readonly Queue<Job> pending=new Queue<Job>();
        readonly HashSet<string> seen=new HashSet<string>();
        readonly HashSet<NamedPipeServerStream> active=new HashSet<NamedPipeServerStream>();
        readonly Func<string,D,Func<bool>,D> execute;
        volatile bool stop,quarantined;
        bool busy;
        Job lease;

        sealed class Job {
            internal readonly LiveRequest Request;
            internal volatile bool Cancelled;
            internal D Result;
            internal Job(LiveRequest request) {Request=request;}
        }

        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern bool CreateDirectoryW(string path,IntPtr security);
        static string PrivateFolder(string path, SecurityIdentifier sid) {
            var dir=new DirectoryInfo(path);
            LiveWire.Check(dir.Parent!=null && dir.FullName.Length<200 &&
                !dir.FullName.StartsWith(@"\\") && new DriveInfo(dir.Root.FullName).DriveType==DriveType.Fixed && dir.Parent.Exists);
            for(var part=dir.Parent;part!=null;part=part.Parent)
                LiveWire.Check((part.Attributes & FileAttributes.ReparsePoint)==0);
            if(!CreateDirectoryW(dir.FullName,IntPtr.Zero)) throw new IOException("New local folder required");
            var acl=new DirectorySecurity();
            acl.SetAccessRuleProtection(true,false);
            acl.SetAccessRule(new FileSystemAccessRule(sid,FileSystemRights.FullControl,
                InheritanceFlags.ObjectInherit|InheritanceFlags.ContainerInherit,PropagationFlags.None,AccessControlType.Allow));
            dir.SetAccessControl(acl);
            return Path.Combine(dir.FullName,"session.json");
        }
        internal LiveServer(string root,bool fixture,Func<string,D,Func<bool>,D> run) {
            var sid=WindowsIdentity.GetCurrent().User;
            file=PrivateFolder(root,sid);
            execute=run;
            byte[] key=new byte[32];
            using(var rng=RandomNumberGenerator.Create()) rng.GetBytes(key);
            using(var p=Process.GetCurrentProcess())
                session=new D{{"protocol",1},{"mode",fixture?"fixture":"addin"},{"pid",p.Id},
                    {"started_utc_ticks",p.StartTime.ToUniversalTime().Ticks},
                    {"pipe","MechLive_"+Guid.NewGuid().ToString("N")},{"token",LiveWire.Hex(key)}};
            policy.SetAccessRuleProtection(true,false);
            policy.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid,null),
                PipeAccessRights.FullControl,AccessControlType.Deny));
            policy.AddAccessRule(new PipeAccessRule(sid,PipeAccessRights.FullControl,AccessControlType.Allow));
            try {
                for(int n=0;n<Clients;n++) {
                    var pipe=OpenPipe();
                    new Thread(()=>Listen(pipe)){IsBackground=true,Name="MechLive IPC"}.Start();
                }
                File.WriteAllBytes(file+".new",LiveWire.Encode(session));
                File.Move(file+".new",file);
            } catch { Dispose(); throw; }
        }
        void Log(string stage,LiveRequest req,string status) {
            var entry=new D{{"utc",DateTime.UtcNow.ToString("o")},{"stage",stage},{"status",status}};
            if(req!=null) {
                entry["id"]=req.Id;
                entry["sha256"]=req.Digest;
                entry["op"]=req.Op;
                entry["mode"]=req.Mode;
            }
            try {
                lock(logGate)
                    File.AppendAllText(Path.Combine(Path.GetDirectoryName(file),"server.jsonl"),
                        LiveWire.Utf8.GetString(LiveWire.Encode(entry))+"\n",LiveWire.Utf8);
            } catch { quarantined=true; }
        }
        NamedPipeServerStream OpenPipe() {
            lock(gate) {
                if(stop) throw new ObjectDisposedException("LiveServer");
                var pipe=new NamedPipeServerStream((string)session["pipe"],PipeDirection.InOut,Clients,
                    PipeTransmissionMode.Byte,PipeOptions.Asynchronous,65536,65536,policy);
                active.Add(pipe);
                return pipe;
            }
        }
        void Listen(NamedPipeServerStream pipe) {
            while(!stop) {
                bool accepted=false;
                try {
                    pipe.WaitForConnection();
                    accepted=true;
                    Handle(pipe);
                } catch(Exception ex) {
                    if(!stop) Log("transport",null,ex.GetType().Name);
                } finally {
                    // A broken pipe may already report IsConnected=false but
                    // cannot accept another client. Never reuse such a handle.
                    lock(gate) active.Remove(pipe);
                    try { pipe.Dispose(); } catch { }
                }
                if(stop) return;
                if(!accepted) Thread.Sleep(100);
                try { pipe=OpenPipe(); }
                catch(Exception ex) {
                    if(!stop) {
                        quarantined=true;
                        Log("listener_closed",null,ex.GetType().Name);
                    }
                    return;
                }
            }
        }
        void Handle(NamedPipeServerStream pipe) {
            var bytes=LiveWire.Read(pipe,LiveWire.GetTickCount64()+5000,LiveWire.MaxRequest);
            var req=new LiveRequest(LiveWire.Decode(bytes),session);
            var job=new Job(req);
            Log("submitted",req,"received");
            try {
                lock(gate) {
                    if(stop || quarantined || pending.Count>=MaxPending || seen.Count>=65536 || !seen.Add(req.Id))
                        job.Result=LiveWire.Error("Session closed, busy, quarantined or duplicate request");
                    else pending.Enqueue(job);
                    while(job.Result==null && !stop && !quarantined && !req.Expired())
                        Monitor.Wait(gate,LiveWire.Remaining(req.Deadline));
                    if(job.Result==null) throw new TimeoutException();
                }
                var response=LiveWire.Encode(req.Reply(job.Result));
                LiveWire.Write(pipe,req.Deadline,response);
                if(req.Mode=="external" && (string)job.Result["status"]=="OK") {
                    // The external STA owns the session until a checked release.
                    // A crashed or stalled controller leaves it quarantined.
                    D done=LiveWire.Decode(LiveWire.Read(pipe,req.Deadline,1024));
                    LiveWire.Check((string)done["id"]==req.Id && (bool)done["closed"]);
                    lock(gate) { LiveWire.Check(lease==job); lease=null; }
                    Log("external_done",req,(string)done["status"]);
                    LiveWire.Write(pipe,req.Deadline,LiveWire.Encode(new D{{"released",req.Id}}));
                }
                // DisconnectNamedPipe can discard unread bytes. Wait for the
                // reader to acknowledge the entire frame (including large scans).
                LiveWire.Check(LiveWire.Read(pipe,req.Deadline,1)[0]==1);
                Log("response",req,(string)job.Result["status"]);
            } catch(Exception ex) {
                lock(gate) {
                    job.Cancelled=true;
                    if(lease==job) { quarantined=true; lease=null; }
                }
                Log("interrupted",req,ex.GetType().Name);
                throw;
            }
        }
        // Single entry for the STA. No pipe listener touches a COM object.
        internal bool Pump() {
            if(owner!=Thread.CurrentThread.ManagedThreadId || busy || stop || quarantined) return false;
            Job job;
            lock(gate) {
                if(lease!=null) return false;
                do {
                    if(pending.Count==0) return false;
                    job=pending.Dequeue();
                } while(job.Cancelled || job.Request.Expired());
                busy=true;
            }
            var req=job.Request;
            req.Queue.Stop();
            Func<bool> expired=()=>stop || quarantined || job.Cancelled || req.Expired();
            D result;
            try {
                Log("started",req,"running");
                if(expired()) throw new TimeoutException();
                result=execute(req.Mode=="external"?"lease":req.Op,req.Body,expired);
                LiveWire.Check(result!=null && result["status"] is string);
            } catch(Exception ex) {
                result=LiveWire.Error(ex.GetType().Name+": "+ex.Message);
            } finally { busy=false; }
            lock(gate) {
                if(expired()) {
                    if(req.Mode=="addin" && req.Op!="query") quarantined=true;
                    result=LiveWire.Error("Expired during execution. Check the session and output.");
                } else if(req.Mode=="external" && (string)result["status"]=="OK") lease=job;
                if(result.ContainsKey("cleanup_error")) quarantined=true;
                job.Result=result;
                Monitor.PulseAll(gate);
            }
            Log("completed",req,(string)result["status"]);
            return true;
        }
        internal bool InUse { get { lock(gate) return busy || lease!=null; } }
        public void Dispose() {
            lock(gate) {
                stop=true;
                Monitor.PulseAll(gate);
                foreach(var pipe in active) try { pipe.Dispose(); } catch { }
            }
            try { File.Delete(file); } catch { }
        }
    }
}
