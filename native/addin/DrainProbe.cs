using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Threading;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // Isolated diagnostic only. Retain no Addin, CAD or event objects.
    // The callback never waits for this observer, a collection or a finalizer.
    internal sealed class DrainProbe {
        const string Option="MECHRUNBOOK_DRAIN", Enabled="explicit-unload-v1";
        const int GateMs=1200, TotalMs=3000;
        static int scheduled;
        readonly string lab;
        readonly BootLog log;
        readonly int sta;
        readonly Stopwatch elapsed=new Stopwatch();
        DateTime detached;
        int pid;
        long start;
        FileStream file;

        DrainProbe(string folder,BootLog trace) {
            lab=folder; log=trace; sta=Thread.CurrentThread.ManagedThreadId;
        }
        internal static DrainProbe Capture(string root,BootLog trace) {
            try {
                if(Environment.GetEnvironmentVariable(Option,EnvironmentVariableTarget.Process)!=Enabled ||
                   Thread.CurrentThread.GetApartmentState()!=ApartmentState.STA ||
                   Environment.GetEnvironmentVariable("MECHRUNBOOK_LIVE_MODE")!="controlled-local" ||
                   Path.GetFullPath(root)!=root || Path.GetFileName(root)!="session")return null;
                string lab=Path.GetDirectoryName(root);
                if(Path.GetFileName(lab)=="lab")return new DrainProbe(lab,trace);
            } catch {}
            return null;
        }
        static Thread Background(ThreadStart run) {
            var worker=new Thread(run){IsBackground=true,Name="MechLive drain diagnostic"};
            worker.SetApartmentState(ApartmentState.MTA);
            if(ExecutionContext.IsFlowSuppressed())worker.Start();
            else using(ExecutionContext.SuppressFlow())worker.Start();
            return worker;
        }
        internal void Schedule() {
            try {
                if(sta!=Thread.CurrentThread.ManagedThreadId || Stopping() ||
                   Interlocked.CompareExchange(ref scheduled,1,0)!=0)return;
                detached=DateTime.UtcNow;
                elapsed.Start();
                Background(Observe);
            } catch {} // Diagnostic cannot change DisconnectFromSW's return.
        }
        static bool Stopping() {
            return Environment.HasShutdownStarted || AppDomain.CurrentDomain.IsFinalizingForUnload() ||
                Environment.GetEnvironmentVariable(Option,EnvironmentVariableTarget.Process)!=Enabled;
        }
        static void PathCheck(string path,bool directory) {
            var bits=File.GetAttributes(path)&(FileAttributes.Directory|FileAttributes.ReparsePoint);
            LiveWire.Check(bits==(directory?FileAttributes.Directory:0));
        }
        byte[] Read(string name,int maximum,bool admitting=false) {
            string path=Path.Combine(lab,name);
            PathCheck(path,false);
            using(var source=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite)) {
                long length=source.Length;
                LiveWire.Check(length>0 && length<=maximum);
                var bytes=new byte[(int)length];
                for(int i=0;i<length;) {
                    int n=source.Read(bytes,i,bytes.Length-i);
                    if(n==0)throw new EndOfStreamException();
                    i+=n;
                }
#if DRAIN_OFFLINE
                Offline.AfterSnapshot(path,admitting);
#endif
                long end=source.Length;
                // Only a bounded append on this same, still-open event handle
                // can defer admission. Never retry identity or operation reads.
                if(admitting && name=="events.jsonl" && end>=length && end<=maximum &&
                   (end>length || bytes[bytes.Length-1]!=10))return null;
                LiveWire.Check(end==length);
                return bytes;
            }
        }
        static DateTime When(D row) {
            return DateTime.ParseExact((string)row["utc"],"o",CultureInfo.InvariantCulture,DateTimeStyles.RoundtripKind);
        }
        // Only the explicit host handshake authorizes GC. A callback alone,
        // e.g. on application exit or Connect rollback, never does.
        bool Ready(bool admitting=false) {
            if(Stopping() || elapsed.ElapsedMilliseconds>=TotalMs)return false;
            PathCheck(lab,true);
            string session=Path.Combine(lab,"session");
            PathCheck(session,true);
            if(File.Exists(Path.Combine(session,"session.json")) || File.Exists(Path.Combine(lab,"abort.go")))return false;
            var owner=LiveWire.Decode(Read("owner.json",2048));
            LiveWire.Check((int)owner["pid"]==pid && LiveWire.Integer(owner["started_utc_ticks"])==start &&
                           !(bool)owner["dry_run"]);
            var events=Read("events.jsonl",262144,admitting);
            if(events==null)return false;
            string[] lines=LiveWire.Utf8.GetString(events).Split('\n');
            int n=lines.Length;
            if(n<4 || lines[n-1]!="")return false;
            var settle=LiveWire.Decode(LiveWire.Utf8.GetBytes(lines[n-2]));
            if((string)settle["stage"]!="preclose_settle")return false;
            var returned=LiveWire.Decode(LiveWire.Utf8.GetBytes(lines[n-3]));
            var unload=LiveWire.Decode(LiveWire.Utf8.GetBytes(lines[n-4]));
            return (string)unload["stage"]=="unload" && (string)returned["stage"]=="unload_return" &&
                LiveWire.Integer(returned["details"])==0 &&
                LiveWire.Integer(((D)settle["details"])["milliseconds"])==6000 &&
                When(unload)<=detached && detached<=When(returned) && When(returned)<=When(settle) &&
                !Stopping() && elapsed.ElapsedMilliseconds<TotalMs;
        }
        void Record(string stage,int round) {
            byte[] bytes=LiveWire.Encode(new D{
                {"utc",DateTime.UtcNow.ToString("o",CultureInfo.InvariantCulture)},{"pid",pid},
                {"started_utc_ticks",start},{"managed_tid",Thread.CurrentThread.ManagedThreadId},
                {"owner_tid",sta},{"apartment",Thread.CurrentThread.GetApartmentState().ToString()},
                {"stage",stage},{"round",round},{"elapsed_ms",elapsed.Elapsed.TotalMilliseconds},
                {"max_gen",GC.MaxGeneration},{"collections",GC.CollectionCount(GC.MaxGeneration)}
            });
            file.Write(bytes,0,bytes.Length); file.WriteByte(10); file.Flush(true);
        }
        // A CLR wait is not cancellable. Time out the observer only; a late
        // return from this single operation can never start a subsequent one.
        bool Step(string operation,int round,Action work) {
            if(!Ready()){Record("guard_lost",round);return false;}
            Record(operation,round);
            bool completed=false;
            var thread=Background(delegate {
                try {
                    if(!Ready() || elapsed.ElapsedMilliseconds>=TotalMs)return;
                    work();
                    completed=true;
                } catch {}
            });
            int left=(int)Math.Max(0L,TotalMs-elapsed.ElapsedMilliseconds);
            if(!thread.Join(left) || elapsed.ElapsedMilliseconds>=TotalMs) {
                Record("timeout",round);return false;
            }
            if(!completed){Record("failed",round);return false;}
            Record(operation+"_done",round);
            return true;
        }
        void Observe() {
            try {
                using(var p=Process.GetCurrentProcess()){pid=p.Id;start=p.StartTime.ToUniversalTime().Ticks;}
                using(file=log.OpenDrain(lab)) {
                    try {
                        Record("checking",0);
                        while(elapsed.ElapsedMilliseconds<GateMs && !Stopping() && !Ready(true))Thread.Sleep(20);
                        if(elapsed.ElapsedMilliseconds>=GateMs || !Ready()){Record("unconfirmed",0);return;}
                        for(int round=1;round<=2;round++) {
                            if(!Step("collect",round,delegate{GC.Collect(GC.MaxGeneration,GCCollectionMode.Forced,true);}) ||
                               !Step("finalizers",round,GC.WaitForPendingFinalizers))return;
                        }
                        Record(Ready()?"complete":"guard_lost",2);
                    } catch { Record("failed",0); }
                }
            } catch {} // No private audit sink means no diagnostic work.
        }
    }
}
