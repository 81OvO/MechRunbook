using System;
using System.IO;
using System.Linq;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        internal void CheckAxisSheetsIfPresent(double lead){
            if(!artifacts.Keys.Any(f=>Eq(Path.GetExtension(f),".SLDDRW")))return;
            Need(artifacts.Keys.Count(f=>Eq(Path.GetExtension(f),".SLDDRW"))==2,"incomplete drawing set");
            AxisDrawings(AX,BS,lead,"verify");
            CloseOwned();VerifyBytes();
            Need(Directory.GetFileSystemEntries(dir).Length==artifacts.Count,"unexpected files after drawing readback");
        }
        internal void RunAxisDrawings(string mode,double lead,string source){
            string action=mode=="draw"?"create":mode=="update"?"update":"verify";
            AxisCopy(source,action=="verify");
            Need(artifacts.Keys.Count(f=>Eq(Path.GetExtension(f),".SLDDRW"))==(action=="create"?0:2),
                "unexpected drawing inventory");
            var assembly=Open(AX);
            Need(Near(AxisLead(assembly,"drawing_source"),lead,1e-7),"drawing source pitch mismatch");
            CloseOwned();VerifyBytes();
            AxisDrawings(AX,BS,lead,action);
            CloseOwned();VerifyBytes();
            Need(Directory.GetFileSystemEntries(dir).Length==artifacts.Count &&
                new[]{"BallScrew.SLDDRW","ServoAxis.SLDDRW","BallScrew.pdf","ServoAxis.pdf"}.All(artifacts.ContainsKey),
                "incomplete drawing set");
            // Exercise the actual assembly again after saving both drawings. A drawing
            // reference alone does not establish retained mechanical behaviour.
            if(action!="verify"){
                AxisVerify(lead);
                VerifyBytes();
            }
            Results.Add("sha256",artifacts);
        }
    }
}
