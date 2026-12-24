using System;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        internal void RunPosition(string source,double lead,bool edit,double mm){
            AxisCopy(source,false);
            Need(artifacts.Count==AxisParts.Length+2,"model-only axis required");
            if(edit){
                AxisVariant(lead);
                var copy=AxisEditableCopy(AX);
                AxisInventory(copy,"position_edit");
                mm=AxisViewport(copy,lead);
                AxisReseal(copy,AX);
            }
            Need(Job.Finite(mm) && Math.Abs(mm)>.1 && Math.Abs(mm)<HalfStroke,"nonzero in-range travel required");
            var d=Open(AX);
            var all=AxisInventory(d,"position_read");
            var parts=all.Where(c=>!Eq(c.GetPathName(),At(AF))).Select(c=>AxisReadPart(c)).ToArray();
            AxisViewportCheck(d,lead,mm,"position_read");
            Need(Near(AxisNumber(d,"MR_Lead_mm"),lead) &&
                 Near(AxisNumber((IModelDoc2)Find(d,BS).GetModelDoc2(),"MR_Lead_mm"),lead),"lead property mismatch");
            var mates=AxisMates(d,false);
            var frame=AxisMates((IModelDoc2)Find(d,AF).GetModelDoc2(),true);
            var limits=AxisLimits(d);
            AxisInterference(d,"position_read");
            Results.Add("position",new{parts,edited=edit,travel_mm=mm,lead_mm_rev=lead,mates,frame,limits,interference=axisInterference});
            CloseOwned();VerifyBytes();
            Need(Directory.GetFileSystemEntries(dir).Length==artifacts.Count,"unexpected model files");
            Results.Add("sha256",artifacts);
        }
    }
}
