using System;
using System.Linq;
using System.IO;
using System.Collections.Generic;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string FiveDrawing="FiveBar.SLDDRW",FivePdf="FiveBar.pdf";
        internal void RunFiveProject(string mode,string source){
            bool build=mode=="five-build",verify=mode=="five-verify";
            Need((build||verify||mode=="five-draw") && build==(source==null),"invalid five-bar operation");
            var full=FiveFiles.Concat(new[]{FiveDrawing,FivePdf}).ToArray();
            var names=verify?full:FiveFiles;
            AxisDirectory();
            var input=build?new Dictionary<string,string>():Manifest(source,names);
            trace("five_project",new{mode,source,input,dir});
            foreach(var f in input)TakeCopy(source,f.Key,f.Value);
            VerifyBytes();
            if(!build){
                FiveSheet(verify);
                CloseOwned();VerifyBytes();
            }
            if(build||verify)FiveRun(mode,source);
            CloseOwned();VerifyBytes();
            var output=Manifest(dir,build?FiveFiles:full);
            Need(output.Count==artifacts.Count && output.All(p=>artifacts[p.Key]==p.Value) &&
                 input.All(p=>output[p.Key]==p.Value) &&
                 (build || Job.Json(Manifest(source,names))==Job.Json(input)),"five-bar project changed");
            trace("five_end",new{mode,output});
            Results.Add("five",fiveData);
            Results.Add("sha256",artifacts);
        }
    }
}
