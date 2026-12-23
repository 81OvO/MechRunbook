using System;
using System.Diagnostics;
using System.IO;
using System.Threading;

namespace MechRunbook.Native {
    // Cannot accept executable paths, arbitrary child commands or CAD parameters.
    internal static class IsolationTest {
        static string Self {get{return typeof(IsolationTest).Assembly.Location;}}
        internal static int Child(string[] args){
            Job.Need(args.Length==3,"internal isolation test only");
            using(var isolated=new LabIsolation(args[1])){
                if(args[2]=="leaf")return 41;
                if(args[2]=="nest"){
                    using(var leaf=isolated.Spawn(Self,Environment.CurrentDirectory,"--test-child",isolated.Name,"leaf")){
                        Job.Need(leaf.WaitForExit(10000) && leaf.ExitCode==41,"inherited Job test failed");
                    }
                    return 42;
                }
                Job.Need(args[2]=="hold","unknown test");
                SwWorker.NewFile(Path.Combine(Environment.CurrentDirectory,"ready.tmp"),isolated.Name);
                File.Move(Path.Combine(Environment.CurrentDirectory,"ready.tmp"),Path.Combine(Environment.CurrentDirectory,"ready.txt"));
                Thread.Sleep(30000);return 43;
            }
        }
        internal static int Run(string[] args){
            Job.Need(args.Length==3 && args[1]=="--out","expected --isolation-test --out NEW_DIRECTORY");
            string directory=SwWorker.Destination(args[2],Path.GetDirectoryName(Self));
            SwWorker.Fresh(directory);
            Process hold=null;
            try{
                using(var isolated=new LabIsolation(null)){
                    isolated.VerifyOutside();
                    using(var p=isolated.Spawn(Self,directory,"--test-child",isolated.Name,"nest")){
                        Job.Need(p.WaitForExit(16000) && p.ExitCode==42,"private Job or desktop test failed");
                    }
                    isolated.WaitEmpty();
                    hold=isolated.Spawn(Self,directory,"--test-child",isolated.Name,"hold");
                    string ready=Path.Combine(directory,"ready.txt");
                    for(int k=0;k<100 && !hold.HasExited && !File.Exists(ready);k++)Thread.Sleep(50);
                    Job.Need(!hold.HasExited && File.Exists(ready) && File.ReadAllText(ready).Trim()==isolated.Name,
                        "missing isolated child readiness receipt");
                    isolated.VerifyOutside();
                }
                Job.Need(hold.WaitForExit(5000) && hold.ExitCode==995,"private Job cleanup failed");
            }finally{if(hold!=null)hold.Dispose();}
            string report=Job.Json(new {schema=1,tool="sw.isolation-test",status="PASS",private_desktop=true,
                assigned_job=true,inherited_job=true,normal_drain=true,forced_cleanup=true,supervisor_outside=true,
                cad_started=false,cad_verified=false,engineering_release=false});
            SwWorker.NewFile(Path.Combine(directory,"isolation.json"),report);
            Console.WriteLine(report);
            return 0;
        }
    }
}
