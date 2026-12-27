using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using SolidWorks.Interop.sldworks;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string BridgePlate="Bridge.SLDPRT",BridgeFoot="Foot.SLDPRT",BridgeGuide="Guide.SLDPRT",
            BridgeRing="Ring.SLDPRT",BridgeRam="Ram.SLDPRT",BridgeBed="Bed.SLDASM",BridgeTop="Press.SLDASM",
            BridgeBolt="M6x25.SLDPRT",BridgeDry="PressDry.SLDASM",BridgeSheet="Bridge.SLDDRW",BridgeDrawing="Press.SLDDRW",BridgeSpec="bridge.json";
        string[] BridgeParts {get{
            var parts=new[]{BridgePlate,BridgeFoot,BridgeGuide,BridgeRing,BridgeRam};
            return bridge.Bolted?parts.Concat(new[]{BridgeBolt}).ToArray():parts;
        }}
        static readonly string[] BridgeOriginal={BridgePlate,BridgeSheet,"Bridge.pdf"};
        string[] BridgeOutput {get{return BridgeParts.Concat(bridge.Bolted?new[]{BridgeDry}:new string[0]).Concat(new[]{
            BridgeBed,BridgeTop,BridgeSheet,BridgeDrawing,"Bridge.pdf","Press.pdf"}).ToArray();}}
        sealed class BridgeDesign {
            internal readonly string Revision;
            internal readonly bool Bolted;
            internal readonly double Y,Upper;
            internal readonly double L,W,Initial,T,Hole,F,H,Outer,Inner,Ring,Diameter,Ram,Stroke,
                Cap,Post,Sleeve,Clearance,Length;
            internal double X {get{return (L-F)/2;}}
            internal double Bottom {get{return H+T+Ring;}}
            internal double Home {get{return Bolted?Upper:Bottom+Stroke;}}
            internal double Lower(bool dry){return dry?Home-Stroke:Bottom;}
            internal double Seat {get{return H+T-6.5;}}
            internal int LocalCount {get{return Bolted?8:4;}}
            internal int MateCount {get{return Bolted?17:9;}}
            internal double BoltsVolume(double t){return Math.PI*(6.6*6.6*(t-6.5)+11*11*6.5);}
            internal double Rise {get{return Home+Ram-H-T;}}
            internal double Core {get{return Diameter+Clearance;}}
            internal double Volume(string file,double t){
                switch(file){
                    case BridgePlate:return (L*W-Math.PI*Hole*Hole/4)*t-(Bolted?BoltsVolume(t):0);
                    case BridgeBolt:return Math.PI*(9*25+25*6);
                    case BridgeFoot:return F*W*H-(Bolted?Math.PI/2*(36*16+25*4):0);
                    case BridgeRing:return Math.PI*(Outer*Outer-Inner*Inner)*Ring/4;
                    case BridgeRam:return Math.PI*Diameter*Diameter*Ram/4;
                    case BridgeGuide:return L*W*Cap+2*F*Post*Rise+
                        Math.PI*(Sleeve*Sleeve-Core*Core)*Length/4;
                    default:throw new InvalidDataException("bridge part "+file);
                }
            }
            internal BridgeDesign(string text){
                var d=(D)StrictJson.Parse(text);
                Func<string,double,double,double> mm=(key,lo,hi)=>{
                    object value=d[key+"_mm"];
                    Need(value is int || value is double,"number required "+key);
                    double v=Convert.ToDouble(value,CultureInfo.InvariantCulture);
                    Need(Job.Finite(v) && lo<=v && v<=hi,"bridge dimension "+key);
                    return v;
                };
                Revision=d["revision"] as string;
                Bolted=d["schema"] is int && (int)d["schema"]==2;
                Need(d.Count==(Bolted?22:20) && d["schema"] is int && ((int)d["schema"]==1 || Bolted) && Revision!=null &&
                    Regex.IsMatch(Revision,@"\A[A-Za-z][A-Za-z0-9_-]{0,23}\z"),"bridge schema or revision");
                L=mm("length",120,180);W=mm("width",60,90);Initial=mm("initial",4,25);
                T=mm("gauge",4,25);Hole=mm("hole",8,30);F=mm("foot_width",12,30);
                H=mm("foot_height",20,55);Outer=mm("ring_od",34,80);Inner=mm("ring_id",16,62);
                Ring=mm("ring_height",15,40);Diameter=mm("ram_od",20,72);Ram=mm("ram_height",40,70);
                Stroke=mm("stroke",15,40);Cap=mm("cap",6,18);Post=mm("post_depth",12,45);
                Sleeve=mm("sleeve_od",30,84);Clearance=mm("sleeve_clearance",.05,.8);Length=mm("sleeve_length",25,65);
                if(Bolted){
                    Upper=mm("home",80,145);Y=mm("bolt_y",13,37);
                    Need(Upper+Ram+Cap<=210 && Upper>H+Math.Max(T,Initial)+Ring &&
                        Upper-Stroke>H+Math.Max(T,Initial) && Upper-Stroke<H+Math.Min(T,Initial)+Ring &&
                        F>=15 && H>=23 && Y>=Post/2+6.5 && Y+7.5<=W/2 &&
                        Math.Min(T,Initial)>=17.5 && Math.Max(T,Initial)<=23.5,
                        "empty range, pilot floor, tapped engagement or post clearance");
                }
                Need(Math.Abs(Initial-T)>=.5 && Hole+4<=Inner && Inner+4<=Diameter && Diameter<=Outer-4 &&
                    Diameter+4<=Sleeve && Math.Max(Outer,Sleeve)+6<=Math.Min(W,L-2*F) && Post+6<=W &&
                    Stroke+5<=Length && Length<=Ram-5 && H+T+Rise+Cap<=210,"incompatible bridge dimensions");
            }
        }
        BridgeDesign bridge;
        readonly List<object> bridgeEvents=new List<object>();
        readonly List<string> bridgeIssues=new List<string>();
        void BridgeRecord(string kind,object data){
            var row=new{kind,data};trace("bridge",row);bridgeEvents.Add(row);
        }
        // A measurable discrepancy is retained separately from host exceptions.
        // Ownership, file integrity, unknown API errors and rebuild faults still abort.
        void BridgeCheck(bool ok,string detail){
            if(ok)return;
            trace("bridge_finding",detail);bridgeIssues.Add(detail);
        }
        void BridgeProfile(IModelDoc2 d,string name,Action<ISketchManager> profile,double depth,
                           bool back=false,bool cut=false,IFace2 cutFrom=null){
            // The generic Sketch routine creates the geometry without inference.
            // Run the native relation solver in edit mode, then inspect the absorbed
            // sketch itself on each reopened document. No global dimension prompt
            // preference is disabled to make this work.
            Sketch(d,name,s=>{
                profile(s);
                s.DisplayWhenAdded=true;s.AddToDB=false;d.ClearSelection2(true);
                var sketch=(ISketch)s.ActiveSketch;
                int before=sketch.GetConstrainedStatus();
                // Resolve the localised Origin feature by type. One reference
                // point serves as both (mark 2 | 4) dimension datums.
                var origin=Features(d).FirstOrDefault(f=>f.GetTypeName2()=="OriginProfileFeature");
                var originSketch=origin==null?null:origin.GetSpecificFeature2() as ISketch;
                var point=originSketch==null?null:Items((object)originSketch.GetSketchPoints2()).OfType<ISketchPoint>().FirstOrDefault();
                var selection=(ISelectionMgr)d.SelectionManager;
                var data=selection.CreateSelectData();data.Mark=6;
                bool selected=point!=null && point.Select4(false,data);
                if(!selected)selected=((IModelDocExtension)d.Extension).SelectByID2(
                    "","EXTSKETCHPOINT",0,0,0,false,6,null,0);
                trace("bridge_sketch_origin",new{name,selected,count=selection.GetSelectedObjectCount2(6)});
                // Horizontal, vertical, concentric and coincident relations. Exclude
                // equal length/radius to avoid silently equating unrelated sizes.
                int result=s.FullyDefineSketch(true,true,2|4|64|512,true,1,null,1,null,1,1);
                var mgr=(ISketchRelationManager)sketch.RelationManager;
                trace("bridge_define",new{name,before,result,after=sketch.GetConstrainedStatus(),
                    relations=mgr.GetRelationsCount(0),segments=Items((object)sketch.GetSketchSegments()).Length});
                d.ClearSelection2(true);
            },depth,back,cut,0,cutFrom);
        }
        static void BridgeBlock(ISketchManager s,double x,double w,double y){
            Need(Items((object)s.CreateCornerRectangle((x-w/2)*.001,y*.0005,0,
                (x+w/2)*.001,-y*.0005,0)).Length>=4,"bridge rectangular contour");
        }
        void BridgeSupportBlock(ISketchManager s,string role,double x,double w,double y){
            // Use the same individual, checked line segments as the frame
            // fixtures. A rectangle helper's return array can be incomplete.
            double left=x-w/2,right=x+w/2,bottom=-y/2,top=y/2;
            var sketch=(ISketch)s.ActiveSketch;
            int before=Items((object)sketch.GetSketchSegments()).Length;
            trace("bridge_support_start",new{role,left,right,bottom,top,before});
            Polygon(s,left,bottom,right,bottom,right,top,left,top);
            trace("bridge_support_created",new{role,before,after=Items((object)sketch.GetSketchSegments()).Length});
        }
        static IFace2 BridgeTopFace(IModelDoc2 d,double z){
            // Select the actual top skin. A blind cut from this face follows MR_Gauge.
            return Items((object)Body(d).GetFaces()).Cast<IFace2>().Single(f=>{
                var surface=(ISurface)f.GetSurface();
                return surface.IsPlane() && Near(((double[])f.Normal)[2],1) &&
                    Near(1000*((double[])surface.PlaneParams)[5],z);
            });
        }
        void BridgePattern(ISketchManager s,bool plate,double diameter){
            foreach(var x in plate?new[]{-bridge.X,bridge.X}:new[]{0d})
                foreach(var y in new[]{-bridge.Y,bridge.Y})Circle(s,x,y,diameter/2);
        }
        void BridgePart(string file){
            var d=Create(1);
            var b=bridge;
            AxisProperty(d,ShopMaterial,"Steel");
            AxisProperty(d,"MR_Issue",b.Revision);
            AxisProperty(d,"MR_Role",Path.GetFileNameWithoutExtension(file));
            // swMaterialPropertyDensity is a document property of this new part.
            var ext=(IModelDocExtension)d.Extension;
            bool set=ext.SetUserPreferenceDouble(7,0,7850);
            trace("bridge_density",new{file,set,density_kg_m3=ext.GetUserPreferenceDouble(7,0)});
            var color=file==BridgeRam?new[]{.91,.38,.08}:file==BridgeRing?new[]{.96,.69,.14}:
                file==BridgePlate?new[]{.05,.54,.55}:file==BridgeGuide?new[]{.33,.44,.53}:new[]{.20,.27,.33};
            d.MaterialPropertyValues=color.Concat(new[]{.35,.72,.45,.35,0,0}).ToArray();
            if(file==BridgePlate){
                BridgeProfile(d,"MR_Plate",s=>BridgeBlock(s,0,b.L,b.W),b.Initial);
                BridgeProfile(d,"MR_Bore",s=>Circle(s,0,0,b.Hole/2),0,false,true);
                Rebuild(d);
                string[] dimension=SwingDepth(d,b.Initial).FullName.Split('@');
                Need(dimension.Length>=2 && dimension[1]=="MR_Plate" && !dimension[0].Contains("\""),
                    "plate dimension identity");
                var eq=(IEquationMgr)d.GetEquationMgr();
                string rhs="\""+dimension[0]+"@MR_Plate\" = \"MR_Gauge\"";
                Need(eq.Add2(-1,SwingGlobal(b.Initial),true)==0 && eq.Add2(-1,rhs,true)==1,
                    "cannot link bridge thickness");
                eq.EvaluateAll();
                if(b.Bolted){
                    BridgeProfile(d,"MR_Clearance",s=>BridgePattern(s,true,6.6),0,false,true);
                    BridgeProfile(d,"MR_Counterbore",s=>BridgePattern(s,true,11),6.5,false,true,BridgeTopFace(d,b.Initial));
                }
            }else if(file==BridgeFoot){
                BridgeProfile(d,"MR_Foot",s=>BridgeSupportBlock(s,"foot",0,b.F,b.W),b.H);
                if(b.Bolted){
                    // Nominal thread envelope over the first 16 mm of the 20 mm pilot.
                    BridgeProfile(d,"MR_Pilot",s=>BridgePattern(s,false,5),20,false,true,BridgeTopFace(d,b.H));
                    BridgeProfile(d,"MR_M6Envelope",s=>BridgePattern(s,false,6),16,false,true,BridgeTopFace(d,b.H));
                    AxisProperty(d,"MR_Thread","2x M6 depth 16 / pilot 5 depth 20");
                }
            }else if(file==BridgeBolt){
                BridgeProfile(d,"MR_Head",s=>Circle(s,0,0,5),6);
                BridgeProfile(d,"MR_Shank",s=>Circle(s,0,0,3),25,true);
                AxisProperty(d,"MR_Thread","M6x25 / simplified");
            }else if(file==BridgeGuide){
                // Local z=0 is the underside of the cap. Both posts touch the
                // plate, and the sleeve has positive overlap at full travel.
                BridgeProfile(d,"MR_Cap",s=>BridgeSupportBlock(s,"cap",0,b.L,b.W),b.Cap);
                BridgeProfile(d,"MR_Posts",s=>{
                    BridgeSupportBlock(s,"left_post",-b.X,b.F,b.Post);
                    BridgeSupportBlock(s,"right_post",b.X,b.F,b.Post);
                },b.Rise,true);
                BridgeProfile(d,"MR_Sleeve",s=>{
                    Circle(s,0,0,b.Sleeve/2);Circle(s,0,0,b.Core/2);
                },b.Length,true);
            }else if(file==BridgeRing){
                BridgeProfile(d,"MR_Ring",s=>{
                    Circle(s,0,0,b.Outer/2);Circle(s,0,0,b.Inner/2);
                },b.Ring);
            }else{
                Need(file==BridgeRam,"unexpected fixture part");
                BridgeProfile(d,"MR_Ram",s=>Circle(s,0,0,b.Diameter/2),b.Ram);
            }
            Rebuild(d);
            double t=file==BridgePlate?b.Initial:b.T;
            Need(Near(PathVolume(Body(d)),b.Volume(file,t),.02),"built volume mismatch "+file);
            Save(d,file);Seal(file);
        }
        object BridgeSketch(IModelDoc2 d,string name){
            var f=PathFeature(d,name);
            var s=(ISketch)f.GetSpecificFeature2();
            var r=(ISketchRelationManager)s.RelationManager;
            var relations=Items((object)r.GetRelations(0)).OfType<ISketchRelation>().Select(x=>
                new{type=x.GetRelationType(),suppressed=x.Suppressed}).ToArray();
            var dims=new List<object>();
            for(var dd=f.GetFirstDisplayDimension() as IDisplayDimension;dd!=null;
                dd=f.GetNextDisplayDimension(dd) as IDisplayDimension){
                var dim=(IDimension)dd.GetDimension2(0);
                Need(dim!=null && dims.Count<64,"unexpected sketch dimension inventory");
                dims.Add(new{name=dim.FullName,mm=dim.SystemValue*1000,driven=dim.DrivenState,type=dd.Type2});
            }
            var row=new{name,status=s.GetConstrainedStatus(),segments=Items((object)s.GetSketchSegments()).Length,
                relations=relations.Length,relation_types=relations,dimensions=dims,dangling=r.GetRelationsCount(1),
                over_defined=r.GetRelationsCount(2)};
            trace("bridge_sketch",row);
            BridgeCheck(row.dangling==0 && row.over_defined==0 && row.status!=4 && row.status!=5 && row.status!=6,
                "invalid sketch constraints "+name);
            return row;
        }
        void BridgeMeasure(IModelDoc2 d,string file,string phase,double t){
            Active(d);
            Need(Eq(d.GetPathName(),At(file)),"wrong part path");
            var body=Body(d);
            var mass=(double[])body.GetMassProperties(1);
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(body,i)).ToArray();
            var features=Features(d).Where(f=>f.Name.StartsWith("MR_",StringComparison.Ordinal) &&
                !f.Name.EndsWith("_Profile",StringComparison.Ordinal)).Select(f=>{
                    Healthy(f);return new{name=f.Name,type=f.GetTypeName2(),id=f.GetID()};
                }).ToArray();
            var sketches=features.Select(f=>BridgeSketch(d,f.name+"_Profile")).ToArray();
            var q=(IEquationMgr)d.GetEquationMgr();
            bool plate=file==BridgePlate;
            Need(!q.LinkToFile && q.GetDisabledEquationCount()==0 && q.GetCount()==(plate?2:0),"equation inventory");
            var equations=Enumerable.Range(0,q.GetCount()).Select(i=>{
                double value=q.Value[i];int status=q.Status;
                Need(status==i && Job.Finite(value),"unsolved thickness equation");
                return new{index=i,expression=q.Equation[i],value,status,global=q.GlobalVariable[i]};
            }).ToArray();
            var dim=plate?SwingDepth(d,t):null;
            var axial=Items((object)body.GetFaces()).Cast<IFace2>()
                .Where(f=>((ISurface)f.GetSurface()).IsCylinder()).Select(f=>{
                    var p=(double[])((ISurface)f.GetSurface()).CylinderParams;
                    var heights=Items((object)f.GetEdges()).Cast<IEdge>().Select(e=>(ICurve)e.GetCurve())
                        .Where(c=>c.IsCircle()).Select(c=>1000*((double[])c.CircleParams)[2]).ToArray();
                    Need(heights.Length>=2 && Near(Math.Abs(p[5]),1),"incomplete cylinder edges");
                    return new[]{1000*p[0],1000*p[1],2000*p[6],heights.Min(),heights.Max()};
                }).ToArray();
            var row=new{phase,file,path=d.GetPathName(),features,sketches,equations,spans_mm=spans,axial_mm=axial,
                centroid_mm=mass.Take(3).Select(x=>1000*x).ToArray(),volume_mm3=mass[3]*1e9,
                cylinders_mm=SwingCylinders(d),material=AxisText(d,ShopMaterial),revision=AxisText(d,"MR_Issue"),
                density_kg_m3=((IModelDocExtension)d.Extension).GetUserPreferenceDouble(7,0),
                depth_mm=dim==null?(double?)null:1000*dim.SystemValue,dimension=dim==null?null:dim.FullName};
            BridgeRecord("part",row);
            Need(row.material=="Steel" && row.revision==bridge.Revision &&
                Near(row.volume_mm3,bridge.Volume(file,t),.02) && features.Length==(plate?(bridge.Bolted?4:2):file==BridgeGuide?3:
                    file==BridgeBolt?2:file==BridgeFoot && bridge.Bolted?3:1) &&
                (!plate || (equations[0].global && !equations[1].global &&
                    equations[1].expression.Contains("MR_Gauge") && equations.All(e=>Near(e.value,t,.00001)))),
                "bridge part, thickness or stock mismatch "+file);
            BridgeCheck(Near(row.density_kg_m3,7850,.01),"document density "+file+" "+phase);
        }
        void BridgeEdit(){
            guard();VerifyBytes();
            Need(sw.GetDocumentCount()==0 && artifacts.ContainsKey(BridgePlate),"idle session and sealed plate required");
            int e=0,w=0;
            var d=(IModelDoc2)sw.OpenDoc6(At(BridgePlate),1,1|64,"",ref e,ref w);
            trace("bridge_edit",new{file=BridgePlate,e,w});
            Need(d!=null && d.GetType()==1 && Eq(d.GetPathName(),At(BridgePlate)) && e==0 &&
                (w&~(2|32|8192))==0 && !d.IsOpenedReadOnly() && sw.GetDocumentCount()==1,"editable local bridge");
            created.Add(d);Active(d,true);Rebuild(d);
            var eq=(IEquationMgr)d.GetEquationMgr();
            Need(eq.GetCount()==2 && !eq.LinkToFile && eq.GlobalVariable[0] &&
                eq.Equation[0].Contains("MR_Gauge") && Near(eq.Value[0],bridge.Initial),"original gauge changed");
            eq.Equation[0]=SwingGlobal(bridge.T);
            eq.EvaluateAll();Rebuild(d);
            BridgeMeasure(d,BridgePlate,"edited",bridge.T);
            AxisReseal(d,BridgePlate);
        }
    }
}
