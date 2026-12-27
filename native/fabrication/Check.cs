using System;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;

namespace MechRunbook.Fabrication {
    // Offline only. This executable has no interop reference or host entry point.
    internal static class Check {
        public static int Main(string[] args){
            var json=new JavaScriptSerializer();
            try{
                Plan.Need((args.Length==3 || (args.Length==6 && args[3]=="--width-edit")) &&
                    args[1]=="--expect-sha256","Check.exe native.json --expect-sha256 FILE_HASH [--width-edit AFTER FILE_HASH]");
                Plan.Need(new FileInfo(args[0]).Length<=1048576,"plan too large");
                var plan=Plan.Read(File.ReadAllBytes(args[0]),args[2]);
                double? width=null;
                if(args.Length==6){
                    Plan.Need(new FileInfo(args[4]).Length<=1048576,"revision too large");
                    width=Plan.WidthEdit(plan,Plan.Read(File.ReadAllBytes(args[4]),args[5]));
                }
                Console.WriteLine(json.Serialize(new{status="CHECKED",native_status="NOT_RUN",parts=plan.parts.Length,
                    edited_width_mm=width,
                    input_sha256=plan.input_sha256,arcs=plan.parts.Sum(p=>p.outline.Count(q=>q.Length==4)),
                    slots=plan.parts.Count(p=>p.slot!=null),volume_mm3=plan.parts.Sum(p=>p.volume_mm3)}));
                return 0;
            } catch(Exception e){
                Console.WriteLine(json.Serialize(new{status="ERROR",native_status="NOT_RUN",message=e.Message}));
                return 2;
            }
        }
    }
}
