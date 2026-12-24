using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Globalization;
using SolidWorks.Interop.sldworks;
using Dimensions=System.Collections.Generic.Dictionary<string,double>;
using Row=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string FormSpec="dimensions.json",FormSheet="Forms.SLDDRW",FormPdf="Forms.pdf";
        static readonly string[] FormParts={"Bend.SLDPRT","Thread.SLDPRT","Loft.SLDPRT","Skin.SLDPRT"};

        static Dimensions FormRead(string folder){
            var path=Path.Combine(folder,FormSpec);
            Job.Regular(path,false);
            Need(new FileInfo(path).Length<=2048,"oversize dimensions");
            var data=StrictJson.Parse(File.ReadAllText(path)) as Row;
            var q=new Dimensions();
            string[] keys={"bend_in","bend_out","bend_radius","bend_diameter","thread_diameter",
                           "thread_pitch","loft_length","loft_offset","skin_length","skin_offset"};
            int[] low={25,20,14,6,16,2,65,5,65,5},high={65,55,32,14,26,4,130,18,130,18};
            Need(data!=null && data.Count==keys.Length,"expected ten dimensions");
            for(int i=0;i<keys.Length;i++){
                var key=keys[i];var raw=data[key];
                Need(raw is int || raw is decimal || raw is double,"numeric value required for "+key);
                var value=Convert.ToDouble(raw,CultureInfo.InvariantCulture);
                Need(Job.Finite(value) && value>=low[i] && value<=high[i] && Math.Round(value,1)==value,
                     "out of range or wrong resolution for "+key);
                q.Add(key,value);
            }
            return q;
        }
        object FormCheck(int i,IModelDoc2 d,Dimensions q,string phase){
            Active(d);
            object detail=new Func<IModelDoc2,Dimensions,object>[]{CheckBend,CheckThread,CheckLoft,CheckSkin}[i](d,q);
            var part=(IPartDoc)d;
            var solid=Items((object)part.GetBodies2(0,false));
            var sheet=Items((object)part.GetBodies2(1,false));
            Need(solid.Length==(i==3?0:1) && sheet.Length==(i==3?1:0),"unexpected bodies");
            var body=(IBody2)(i==3?sheet:solid).Single();
            var spans=Enumerable.Range(0,3).Select(k=>AxisSpan(body,k)).ToArray();
            var faces=Items((object)body.GetFaces()).Cast<IFace2>().ToArray();
            double area=faces.Sum(f=>f.GetArea())*1e6;
            double volume=i==3?0:((double[])body.GetMassProperties(1))[3]*1e9;
            Need(faces.Any() && area>0 && Job.Finite(area) && (i==3 || (volume>0 && Job.Finite(volume))) &&
                 spans.All(x=>Job.Finite(x)&&x>0),"degenerate form");
            var tree=Features(d).Where(f=>f.Name.StartsWith("MR_",StringComparison.Ordinal)).Select(f=>{
                Healthy(f);return new{label=f.Name,kind=f.GetTypeName2()};
            }).ToArray();
            var row=new{file=FormParts[i],phase,solids=solid.Length,sheets=sheet.Length,faces=faces.Length,
                area_mm2=area,volume_mm3=volume,span_mm=spans,tree,detail};
            trace("form_part",row);
            return row;
        }
        internal void RunFormProject(string mode,string source){
            bool build=mode=="form-build",verify=mode=="form-verify";
            Need(build||verify||mode=="form-draw","unknown form mode");
            var spec=new[]{FormSpec};
            var models=spec.Concat(FormParts).ToArray();
            var full=models.Concat(new[]{FormSheet,FormPdf}).ToArray();
            var names=build?spec:(verify?full:models);
            var input=Manifest(source,names);
            AxisDirectory();
            foreach(var item in input)TakeCopy(source,item.Key,item.Value);
            var q=FormRead(dir);
            trace("form_project",new{mode,source,input,dir,q});
            var records=new List<object>();
            var data=new Row{{"dimensions_mm",q},{"parts",records}};
            VerifyBytes();
            if(!build){
                data.Add("sheet",FormDrawing(verify,q));
                CloseOwned();VerifyBytes();
            }
            if(build||verify){
                var makers=new Action<IModelDoc2,Dimensions>[]{MakeBend,MakeThread,MakeLoft,MakeSkin};
                for(int i=0;i<FormParts.Length;i++){
                    var file=FormParts[i];
                    if(build){
                        var d=Create(1);
                        trace("form_start",file);
                        makers[i](d,q);
                        Rebuild(d);
                        records.Add(FormCheck(i,d,q,"created"));
                        d.ShowNamedView2("",7);
                        Save(d,file);Seal(file);
                    }
                    records.Add(FormCheck(i,Open(file),q,"reopened"));
                    CloseOwned();VerifyBytes();
                }
            }
            var output=Manifest(dir,build?models:full);
            Need(output.Count==artifacts.Count && output.All(p=>artifacts[p.Key]==p.Value)
                 && input.All(p=>output[p.Key]==p.Value) && Job.Json(Manifest(source,names))==Job.Json(input),
                 "forms project changed");
            trace("form_end",new{mode,output});
            Results.Add("forms",data);
            Results.Add("sha256",artifacts);
        }
    }
}
