using System;
using System.Globalization;
using System.Threading;

namespace MechRunbook.Native {
    internal static class Check {
        static int Main(string[] args){
            Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
            Console.OutputEncoding=Job.Utf8;
            try{
                Job.Need((args.Length==2 || (args.Length==4 && args[2]=="--expect-dof")) && (args[0]=="--validate" || args[0]=="--simulate"),
                    "MateCheck.exe (--validate | --simulate) PATH_TO_JOB.JSON [--expect-dof N]");
                var r=Recipe.Load(args[1]);
                Job.Need(args.Length==2 || args[3]==r.Mobility.ToString(CultureInfo.InvariantCulture),
                    "design mobility mismatch, computed "+r.Mobility);
                var checks=args[0]=="--simulate"?Simulation.Test(r):null;
                Console.WriteLine(Job.Json(new{schema=1,tool="sw.mate-check",status="VALIDATED",operation=r.Operation,
                    job_sha256=r.Hash,instances=r.Parts.Count,mates=r.Steps.Count,generated=r.Editing?0:r.Plates.Count,imports=r.Editing?r.Plates.Count+r.Imports.Count:r.Imports.Count,
                    edit_copy=r.Editing,
                    instantaneous_dof=r.Operation=="discover"?(int?)null:r.Mobility,offline_checks=checks,
                    cad_started=false,cad_verified=false,client_drag_verified=false,engineering_release=false}));
                return 0;
            }catch(Exception e){
                Console.WriteLine(Job.Json(new{schema=1,tool="sw.mate-check",status="ERROR",error=e.Message,cad_started=false}));
                return 2;
            }
        }
    }
}
