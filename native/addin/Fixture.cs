using System;
using System.Threading;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // This executable has no vendor assemblies, activation, document I/O or
    // production dispatcher. It exercises the actual listener and STA queue.
    internal static class Fixture {
        static LiveServer server;
        static int count;
        static volatile bool done;
        static D Dispatch(string op,D body,Func<bool> expired) {
            var answer=new D{{"status","OK"},{"sequence",++count},
                {"thread",Thread.CurrentThread.ManagedThreadId},{"cad_started",false}};
            switch(op) {
            case "echo": answer["echo"]=body; break;
            case "stats": break;
            case "reenter":
                answer["nested"]=server.Pump();
                bool other=true;
                var thread=new Thread(()=>{other=server.Pump();});
                thread.Start(); thread.Join();
                answer["other_thread"]=other;
                break;
            case "delay":
                int duration=(int)body["ms"];
                LiveWire.Check(duration>=0 && duration<=10000);
                long end=LiveWire.GetTickCount64()+duration;
                while(LiveWire.GetTickCount64()<end && !expired()) Thread.Sleep(5);
                break;
            case "fail": throw new InvalidOperationException("Fixture error");
            default: throw new InvalidOperationException("Offline only");
            }
            return answer;
        }
        [STAThread] static int Main(string[] args) {
            if(args.Length!=1) return 2;
            try {
                using(server=new LiveServer(args[0],true,Dispatch,new BootLog())) {
                    Console.WriteLine("ready");
                    new Thread(()=>{Console.ReadLine(); done=true;}){IsBackground=true}.Start();
                    while(!done) {
                        System.Windows.Forms.Application.DoEvents();
                        server.Pump();
                        Thread.Sleep(2);
                    }
                }
                return 0;
            } catch(Exception ex) {Console.Error.WriteLine(ex.Message);return 2;}
        }
    }
}
