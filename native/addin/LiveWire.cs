using System;
using System.IO;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Runtime.InteropServices;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // Protocol 1. Bounds apply before parsing or allocating a payload.
    internal static class LiveWire {
        internal const int MaxRequest=2097152, MaxResponse=33554432;
        internal static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);
        [DllImport("kernel32.dll")] internal static extern long GetTickCount64();
        internal static int Remaining(long deadline) {
            long left=deadline-GetTickCount64();
            if(left<=0) throw new TimeoutException("Deadline exceeded");
            return checked((int)left);
        }
        internal static void Check(bool ok) {
            if(!ok) throw new InvalidDataException("Invalid or unapproved request");
        }
        static JavaScriptSerializer Serializer() {
            return new JavaScriptSerializer{MaxJsonLength=MaxResponse,RecursionLimit=64};
        }
        internal static byte[] Encode(object value) {
            byte[] data=Utf8.GetBytes(Serializer().Serialize(value));
            Check(data.Length<=MaxResponse);
            return data;
        }
        internal static D Decode(byte[] bytes) {
            string text=Utf8.GetString(bytes);
            if(text.Length>0 && text[0]=='\ufeff') text=text.Substring(1);
            D data=Serializer().DeserializeObject(text) as D;
            Check(data!=null);
            return data;
        }
        internal static string Hex(byte[] bytes) {
            return BitConverter.ToString(bytes).Replace("-","").ToLowerInvariant();
        }
        internal static D Error(string message) {
            return new D{{"status","ERROR"},{"error",message}};
        }
        // Asynchronous pipe handles allow a non-reading or half-open peer to be
        // dropped by the listener without ever waiting on the CAD main thread.
        static byte[] Exact(Stream pipe, int size, long deadline) {
            byte[] buffer=new byte[size];
            for(int offset=0;offset<size;) {
                IAsyncResult read=pipe.BeginRead(buffer,offset,size-offset,null,null);
                if(!read.AsyncWaitHandle.WaitOne(Remaining(deadline))) throw new TimeoutException();
                int count=pipe.EndRead(read);
                if(count<=0) throw new EndOfStreamException();
                offset+=count;
            }
            return buffer;
        }
        internal static byte[] Read(Stream pipe,long deadline,int limit) {
            int size=BitConverter.ToInt32(Exact(pipe,4,deadline),0);
            Check(size>0 && size<=limit);
            return Exact(pipe,size,deadline);
        }
        internal static void Write(Stream pipe,long deadline,byte[] bytes) {
            foreach(byte[] block in new[]{BitConverter.GetBytes(bytes.Length),bytes}) {
                var job=pipe.BeginWrite(block,0,block.Length,null,null);
                if(!job.AsyncWaitHandle.WaitOne(Remaining(deadline))) throw new TimeoutException();
                pipe.EndWrite(job);
            }
        }
        internal static long Integer(object value) {
            Check(value is int || value is long);
            return Convert.ToInt64(value);
        }
#if !LIVE_FIXTURE
        internal static void Exclusive(int pid) {
            var sessions=Process.GetProcessesByName("SLDWORKS");
            try { Check(sessions.Length==1 && sessions[0].Id==pid && !sessions[0].HasExited); }
            finally { foreach(var p in sessions) p.Dispose(); }
        }
        internal static bool SameProcess(Process p,D session) {
            return p.Id==(int)session["pid"] && !p.HasExited &&
                p.StartTime.ToUniversalTime().Ticks==Integer(session["started_utc_ticks"]);
        }
#endif
    }

    internal sealed class LiveRequest {
        internal readonly string Id, Mode, Digest, Op;
        internal readonly long Deadline;
        internal readonly D Body;
        internal readonly Stopwatch Queue=Stopwatch.StartNew();
        internal bool Expired() { return LiveWire.GetTickCount64()>=Deadline; }
        internal LiveRequest(D packet,D session) {
            D s=(D)packet["session"];
            LiveWire.Check(packet.Count==6 && s.Count==6 && (int)s["protocol"]==1);
            foreach(var item in session) LiveWire.Check(object.Equals(s[item.Key],item.Value));
            Id=(string)packet["id"];
            Deadline=LiveWire.Integer(packet["deadline"]);
            Mode=(string)packet["mode"];
            LiveWire.Check(Regex.IsMatch(Id,@"\A[a-f0-9]{32}\z") && Deadline>0 &&
                LiveWire.Remaining(Deadline)<=600000);
            byte[] bytes=Convert.FromBase64String((string)packet["data"]);
            LiveWire.Check(bytes.Length<=1048576);
            using(var hash=SHA256.Create()) Digest=LiveWire.Hex(hash.ComputeHash(bytes));
            bool fixture=(string)s["mode"]=="fixture";
            LiveWire.Check(fixture ? Mode=="fixture" && packet["approval"]==null :
                (string)s["mode"]=="addin" && (Mode=="addin" || Mode=="external") &&
                (string)packet["approval"]==Digest);
            var doc=LiveWire.Decode(bytes);
            Op=(string)doc["op"];
            Body=doc["body"] as D;
            bool copy=Op=="inspect" || Op=="edit" || Op=="batch";
            LiveWire.Check(doc.Count==2 && Body!=null && (fixture ?
                (Op=="echo" || Op=="stats" || Op=="fail" || Op=="delay" || Op=="reenter") :
                copy || (Mode=="addin" && (Op=="query" || Op=="select"))));
        }
        internal D Reply(D result) {
            return new D{{"mode",Mode},{"id",Id},{"sha256",Digest},{"queue_ms",Queue.Elapsed.TotalMilliseconds},
                         {"result",result}};
        }
    }
}
