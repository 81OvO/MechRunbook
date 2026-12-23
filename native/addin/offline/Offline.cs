using System;
using System.IO;
using System.Threading;
using System.Diagnostics;
using System.Runtime.CompilerServices;
using System.Linq;
using System.Globalization;
using D = System.Collections.Generic.Dictionary<string,object>;
namespace MechRunbook.Live {
    class Offline {
        sealed class Token {
            ~Token() {
                Interlocked.Increment(ref hits);
                if(delay)hang.WaitOne(5500);
            }
        }
        static volatile bool delay;
        static int hits;
        static readonly ManualResetEvent hang=new ManualResetEvent(false);
        [MethodImpl(MethodImplOptions.NoInlining)] static void Drop(){new Token();}
        static string Now(){return DateTime.UtcNow.ToString("o",CultureInfo.InvariantCulture);}
        static string Event(string stage,object details) {
            return LiveWire.Utf8.GetString(LiveWire.Encode(new{utc=Now(),offset_ms=10.15,stage,details}))+"\n";
        }
        // Only the standalone fixture defines DRAIN_OFFLINE. Synchronize an
        // actual second writer between the snapshot and the final length read.
        static readonly ManualResetEvent snapshot=new ManualResetEvent(false), appended=new ManualResetEvent(false);
        static string race;
        static int gateReads, strictReads, collisions;
        internal static void AfterSnapshot(string path,bool admitting) {
            bool owner=Path.GetFileName(path)=="owner.json";
            if(owner && race=="owner_growth" && Interlocked.Increment(ref collisions)==1)
                File.AppendAllText(path," ",LiveWire.Utf8);
            if(owner)return;
            int count=admitting?Interlocked.Increment(ref gateReads):Interlocked.Increment(ref strictReads);
            if(admitting && (race=="append" || race=="partial" || race=="oversize") && count==1) {
                Interlocked.Increment(ref collisions);
                snapshot.Set();
                LiveWire.Check(appended.WaitOne(800));
            }
            if(admitting && race=="partial" && count==3) {
                // Complete the split UTF-8 code point and the pending row.
                using(var f=new FileStream(path,FileMode.Append,FileAccess.Write,FileShare.Read))
                    f.Write(new byte[]{0xa9,34,125,125,10},0,5);
                Interlocked.Increment(ref collisions);
            }
            // One final gate recheck, two guards on collect, then the first
            // finalizer guard. Changing the log here must not retry or proceed.
            if(!admitting && race=="strict_growth" && count==4) {
                File.AppendAllText(path,Event("shutdown_guard",null),LiveWire.Utf8);
                Interlocked.Increment(ref collisions);
            }
        }
        [STAThread]
        static int Main(string[] argv) {
            string boot=argv[0], test=argv[1], lab=Path.Combine(Path.GetDirectoryName(boot),"lab"), root=Path.Combine(lab,"session");
            race=test;
            Directory.CreateDirectory(root);
            Environment.SetEnvironmentVariable("MECHRUNBOOK_LIVE_DIAG",boot);
            Environment.SetEnvironmentVariable("MECHRUNBOOK_LIVE_MODE","controlled-local");
            Environment.SetEnvironmentVariable("MECHRUNBOOK_DRAIN",test=="off"?null:test=="wrong"?"1":"explicit-unload-v1");
            var log=new BootLog();
            using(var p=Process.GetCurrentProcess()) File.WriteAllBytes(Path.Combine(lab,"owner.json"),
                LiveWire.Encode(new{pid=p.Id+(test=="foreign"?1:0),started_utc_ticks=p.StartTime.ToUniversalTime().Ticks+(test=="stale"?1:0),job="MR_"+Guid.NewGuid().ToString("N"),dry_run=test=="dry"}));
            string events=Path.Combine(lab,"events.jsonl");
            File.WriteAllText(events,Event("modules_pre_shutdown",null)+Event(test=="auto"?"defer_disconnect":"unload",null),LiveWire.Utf8);
            if(test=="session") File.WriteAllText(Path.Combine(root,"session.json"),"{}");
            if(test=="abort") File.WriteAllText(Path.Combine(lab,"abort.go"),"");
            var probe=DrainProbe.Capture(root,log);
            if(test=="off" || test=="wrong") {
                LiveWire.Check(probe==null);
                Console.WriteLine(test+" disabled");return 0;
            }
            LiveWire.Check(probe!=null);
            if(test=="revoked") Environment.SetEnvironmentVariable("MECHRUNBOOK_DRAIN",null);
            delay=test=="timeout";
            Drop();
            var elapsed=Stopwatch.StartNew();
            if(test=="mta") {
                var wrong=new Thread(probe.Schedule);
                wrong.Start();wrong.Join();
            } else {
                probe.Schedule();
                probe.Schedule();
            }
            var callback=elapsed.ElapsedMilliseconds;
            LiveWire.Check(callback<500);
            if(test=="append" || test=="partial" || test=="oversize")LiveWire.Check(snapshot.WaitOne(900));
            else Thread.Sleep(40);
            LiveWire.Check(hits==0);
            string suffix=Event("unload_return",test=="rejected"?1:0)+Event("preclose_settle",new{milliseconds=test=="short"?500:6000})+
               (test=="shutdown"?Event("shutdown_guard",null):"");
            if(test=="partial") {
                var bytes=LiveWire.Utf8.GetBytes(suffix.Substring(0,suffix.Length-3)+",\"extra\":\"");
                using(var f=new FileStream(events,FileMode.Append,FileAccess.Write,FileShare.Read)) {
                    f.Write(bytes,0,bytes.Length);
                    f.WriteByte(0xc3);
                }
            } else File.AppendAllText(events,test=="oversize"?new string('x',262145):test=="malformed"?"{\n":suffix,LiveWire.Utf8);
            appended.Set();
            bool silent=test=="mta" || test=="revoked" || test=="acl";
            if(silent){
                Thread.Sleep(400);
                LiveWire.Check(!Directory.GetFiles(boot,"*-drain.jsonl").Any() && hits==0);
                Console.WriteLine(test+" refused");return 0;
            }
            string[] stages=null;
            while(elapsed.ElapsedMilliseconds<4500) {
                Thread.Sleep(40);
                string[] files=Directory.GetFiles(boot,"*-drain.jsonl");
                if(files.Length==0)continue;
                LiveWire.Check(files.Length==1);
                string raw;
                using(var reader=new StreamReader(new FileStream(files[0],FileMode.Open,FileAccess.Read,FileShare.ReadWrite)))raw=reader.ReadToEnd();
                if(!raw.EndsWith("\n"))continue;
                var rows=raw.TrimEnd().Split('\n').Select(x=>LiveWire.Decode(LiveWire.Utf8.GetBytes(x))).ToArray();
                LiveWire.Check(rows.All(r=>(int)r["managed_tid"]!=(int)r["owner_tid"] && (string)r["apartment"]=="MTA"));
                stages=rows.Select(r=>(string)r["stage"]).ToArray();
                if(stages.Length>0 && new[]{"complete","failed","timeout","guard_lost","unconfirmed"}.Contains(stages.Last()))break;
            }
            hang.Set();
            Console.WriteLine(test+" callback_ms="+callback+" elapsed_ms="+elapsed.ElapsedMilliseconds+" hits="+hits+" "+String.Join(",",stages));
            if(test=="append")LiveWire.Check(collisions==1 && gateReads>=2);
            if(test=="partial")LiveWire.Check(collisions==2 && gateReads>=4);
            if(test=="ok" || test=="append" || test=="partial"){
                LiveWire.Check(hits==1 && stages.SequenceEqual(new[]{"checking","collect","collect_done","finalizers","finalizers_done","collect","collect_done","finalizers","finalizers_done","complete"}));
            } else if(test=="strict_growth") {
                LiveWire.Check(collisions==1 && strictReads==4 && stages.SequenceEqual(new[]{"checking","collect","collect_done","failed"}));
            } else if(test=="owner_growth" || test=="oversize" || test=="malformed") {
                LiveWire.Check(hits==0 && (test=="malformed" || collisions==1) && stages.SequenceEqual(new[]{"checking","failed"}));
            } else if(test=="timeout") {
                LiveWire.Check(hits==1 && stages.SequenceEqual(new[]{"checking","collect","collect_done","finalizers","timeout"}));
            } else LiveWire.Check(hits==0 && !stages.Contains("collect") && stages.Last()!="complete");
            return 0;
        }
    }
}
