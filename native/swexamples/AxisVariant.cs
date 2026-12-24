using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        IModelDoc2 AxisEditableCopy(string file){
            guard();VerifyBytes();
            Need(sw.GetDocumentCount()==0 && (file==AX || file==BS || file==BP || file==AF || file==CP) && artifacts.ContainsKey(file),
                "expected idle session and copied axis model");
            int e=0,w=0;
            var d=(IModelDoc2)sw.OpenDoc6(At(file),Kind(file),1|64,"",ref e,ref w);
            trace("axis_open_edit",new{file,e,w});
            Need(d!=null && d.GetType()==Kind(file) && Eq(d.GetPathName(),At(file)) &&
                e==0 && (w&~(2|32|8192))==0 && !d.IsOpenedReadOnly(),"cannot edit copied "+file);
            created.Add(d);
            Active(d,true);
            Need(Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"unowned reference in axis copy");
            Rebuild(d);
            return d;
        }
        void AxisReseal(IModelDoc2 d,string file){
            Rebuild(d);Active(d,true);
            // AxisEditableCopy verified the source before the host acquired its write lock.
            Need(Eq(d.GetPathName(),At(file)) && artifacts.ContainsKey(file) && !d.IsOpenedReadOnly(),"unexpected edit target");
            int e=0,w=0;d.SetSaveFlag();
            string original=artifacts[file];
            bool ok=d.Save3(1,ref e,ref w);
            trace("axis_save_edit",new{file,original,ok,e,w});
            Need(ok && e==0 && w==0 && !d.GetSaveFlag(),"save edited "+file);
            artifacts.Remove(file);
            Seal(file);
            Need(original!=artifacts[file],"no file change after editing "+file);
        }
        void AxisVariant(double lead){
            var before=new Dictionary<string,string>(artifacts);
            var d=Open(AX);
            AxisInventory(d,"variant_before");
            string mates=Job.Json(AxisMates(d,false));
            double previous=AxisLead(d,"before_variant");
            Need(!Near(previous,lead) && Near(previous,AxisNumber(d,"MR_Lead_mm")) &&
                Near(previous,AxisNumber((IModelDoc2)Find(d,BS).GetModelDoc2(),"MR_Lead_mm")),"invalid source lead");
            CloseOwned();VerifyBytes();
            d=AxisEditableCopy(BS);
            SetLeadText(d,lead);
            AxisReseal(d,BS);
            d=AxisEditableCopy(AX);
            AxisInventory(d,"variant_edit");
            Need(Near(AxisLead(d,"pre_edit"),previous) && Near(AxisNumber((IModelDoc2)Find(d,BS).GetModelDoc2(),
                "MR_Lead_mm"),lead),"new screw property not resolved");
            AxisEditLead(d,lead,"variant");
            SetLeadText(d,lead);
            AxisReseal(d,AX);
            d=Open(AX);
            Need(Near(AxisLead(d,"after_variant"),lead) && Job.Json(AxisMates(d,false))==mates,"mate changed in variant");
            CloseOwned();VerifyBytes();
            var changed=before.Keys.Where(x=>before[x]!=artifacts[x]).OrderBy(x=>x).ToArray();
            Need(changed.SequenceEqual(new[]{BS,AX}),"unexpected changes in copied models");
            Results.Add("incremental_edit",new{previous_lead_mm_rev=previous,lead_mm_rev=lead,changed,before});
        }
    }
}
