using System;
using System.Linq;
using SolidWorks.Interop.sldworks;
using Dimensions=System.Collections.Generic.Dictionary<string,double>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // The two parts start from the same three asymmetric sections. Each
        // has its own length and offset. No reference to the other part is saved.
        static readonly string[] LoftSections={"MR_Inlet","MR_Waist","MR_Outlet"};
        const string LoftMiddle="MR_MiddlePlane",LoftEnd="MR_OutletPlane";

        static double[][] LoftProfiles(double e){
            double[][] p={
                new double[]{-32,-18,20,-18,32,-6,32,10,15,22,-19,22,-32,8},
                new double[]{-24,-13,16,-13,23,-7,27,8,16,16,-14,18,-24,6},
                new double[]{-16,-10,10,-10,17,-3,17,6,8,12,-10,12,-16,5}
            };
            for(int j=0;j<14;j+=2){
                p[1][j]+=e/4;p[1][j+1]+=2;
                p[2][j]+=e;p[2][j+1]+=5;
            }
            return p;
        }
        static IFeature LoftFeature(IModelDoc2 d,string name,string type){
            var f=((IPartDoc)d).FeatureByName(name) as IFeature;
            Healthy(f);
            Need(f.GetTypeName2()==type,"unexpected "+name+" type "+f.GetTypeName2());
            return f;
        }
        static IDimension LoftDimension(IModelDoc2 d,string name){
            var plane=LoftFeature(d,name,"RefPlane");
            var display=plane.GetFirstDisplayDimension() as IDisplayDimension;
            Need(display!=null && plane.GetNextDisplayDimension(display)==null,"ambiguous plane offset "+name);
            return (IDimension)display.GetDimension2(0);
        }
        IFeature LoftPlane(IModelDoc2 d,IFeature front,string name,double z){
            Active(d,true);
            d.ClearSelection2(true);
            Need(front.Select2(false,0),"loft plane reference");
            var fm=(IFeatureManager)d.FeatureManager;
            Need(fm.InsertRefPlane(8,z*.001,0,0,0,0)!=null,"offset plane "+name);
            var f=(IFeature)((IModelDocExtension)d.Extension).GetLastFeatureAdded();
            Healthy(f);
            Need(f.GetTypeName2()=="RefPlane","expected offset reference plane");
            f.Name=name;
            d.ClearSelection2(true);
            Need(f.Select2(false,0),"select offset plane");
            d.BlankRefGeom();
            d.ClearSelection2(true);
            var dim=LoftDimension(d,name);
            trace("form_loft_plane",new{name,z,dim.FullName,dim.SystemValue});
            Need(Near(dim.SystemValue*1000,z),"wrong plane offset");
            return f;
        }
        void LoftSketch(IModelDoc2 d,IFeature plane,string name,double[] p){
            Active(d,true);
            d.ClearSelection2(true);
            Need(plane.Select2(false,0),"loft sketch support");
            var s=(ISketchManager)d.SketchManager;
            s.InsertSketch(true);
            Need(s.ActiveSketch!=null,"loft sketch "+name);
            var f=(IFeature)s.ActiveSketch;
            bool db=s.AddToDB,show=s.DisplayWhenAdded;
            try{s.AddToDB=true;s.DisplayWhenAdded=false;Polygon(s,p);}
            finally{s.DisplayWhenAdded=show;s.AddToDB=db;}
            f.Name=name;
            s.InsertSketch(true);
            d.ClearSelection2(true);
            Need(f.Name==name,"loft sketch name");
        }
        void MakeLoft(IModelDoc2 d,Dimensions q){LoftBuild(d,false,q["loft_length"],q["loft_offset"]);}
        void MakeSkin(IModelDoc2 d,Dimensions q){LoftBuild(d,true,q["skin_length"],q["skin_offset"]);}
        void LoftBuild(IModelDoc2 d,bool sheet,double length,double e){
            Need(length>=65 && length<=130 && e>=5 && e<=18,"invalid loft dimensions");
            var p=LoftProfiles(e);
            var z=new[]{0,length/2,length};
            var front=Features(d).First(f=>f.GetTypeName2()=="RefPlane");
            var planes=new[]{front,LoftPlane(d,front,LoftMiddle,z[1]),LoftPlane(d,front,LoftEnd,z[2])};
            for(int i=0;i<3;i++)LoftSketch(d,planes[i],LoftSections[i],p[i]);
            Active(d,true);
            var ext=(IModelDocExtension)d.Extension;
            // Mark 1 collects ordered sections. Pick the homologous corner in
            // model space to keep the loft seam from jumping to the next edge.
            for(int i=0;i<3;i++){
                Need(ext.SelectByID2(LoftSections[i],"SKETCH",p[i][0]*.001,p[i][1]*.001,z[i]*.001,
                    i>0,1,null,0),"loft section "+LoftSections[i]);
            }
            Need(((ISelectionMgr)d.SelectionManager).GetSelectedObjectCount2(1)==3,"loft selections");
            trace("form_loft_request",new{sheet,length,e});
            IFeature loft;
            if(sheet){
                d.InsertLoftRefSurface2(false,true,false,1,0,0);
                loft=(IFeature)ext.GetLastFeatureAdded();
            }else{
                loft=(IFeature)((IFeatureManager)d.FeatureManager).InsertProtrusionBlend2(
                    false,true,false,1,0,0,1,1,true,true,false,0,0,0,true,true,true,0);
            }
            d.ClearSelection2(true);
            Healthy(loft);
            trace("form_loft_feature",new{sheet,loft.Name,kind=loft.GetTypeName2()});
            Need(loft.GetTypeName2()==(sheet?"BlendRefSurface":"Blend"),"loft not created");
            loft.Name=sheet?"MR_OpenSkin":"MR_Transition";
            d.MaterialPropertyValues=sheet?new[]{.03,.57,.60,.35,.72,.45,.35,0,0}:
                new[]{.86,.39,.12,.35,.72,.45,.35,0,0};
            Rebuild(d);

            // Move only the outlet, then return to the requested nominal
            // geometry. An exception leaves this new document unsaved.
            double initial,edited,restored;
            LoftMeasure(d,sheet,length/2,length,e,out initial);
            LoftMoveEnd(d,length,length*1.1);
            LoftMeasure(d,sheet,length/2,length*1.1,e,out edited);
            LoftMoveEnd(d,length*1.1,length);
            LoftMeasure(d,sheet,length/2,length,e,out restored);
            trace("form_loft_edit",new{sheet,metric=sheet?"area_mm2":"volume_mm3",initial,edited,restored});
            Need(edited>initial*1.02 && Near(initial,restored,initial*1e-5),"loft edit or restoration failed");
        }
        void LoftMoveEnd(IModelDoc2 d,double from,double to){
            Active(d,true);
            var dim=LoftDimension(d,LoftEnd);
            Need(Near(dim.SystemValue*1000,from),"unexpected outlet position");
            int status=dim.SetSystemValue3(to*.001,1,null);
            trace("form_loft_dimension",new{from,to,status,dim.FullName,dim.SystemValue});
            Need(status==0,"native outlet dimension refused");
            Rebuild(d);
        }
        object CheckLoft(IModelDoc2 d,Dimensions q){
            double volume,length=q["loft_length"];
            return LoftMeasure(d,false,length/2,length,q["loft_offset"],out volume);
        }
        object CheckSkin(IModelDoc2 d,Dimensions q){
            double area,length=q["skin_length"];
            return LoftMeasure(d,true,length/2,length,q["skin_offset"],out area);
        }
        static double[] LoftPoint(object xyz){
            return ((double[])xyz).Take(3).Select(x=>1000*x).ToArray();
        }
        // Inspect the actual body edges. Each of the seven longitudinal
        // edges must connect the specified end corners and meet the matching
        // middle corner. Matching just the end polygons can hide a twisted loft.
        object LoftMeasure(IModelDoc2 d,bool sheet,double middle,double length,double e,out double metric){
            var loft=LoftFeature(d,sheet?"MR_OpenSkin":"MR_Transition",sheet?"BlendRefSurface":"Blend");
            foreach(var name in LoftSections){
                var sk=(ISketch)LoftFeature(d,name,"ProfileFeature").GetSpecificFeature2();
                Need(Items((object)sk.GetSketchSegments()).Length==7,"wrong profile edge count "+name);
            }
            double waist=LoftDimension(d,LoftMiddle).SystemValue*1000,end=LoftDimension(d,LoftEnd).SystemValue*1000;
            Need(Near(waist,middle) && Near(end,length),"wrong loft station");
            var part=(IPartDoc)d;
            Need(Items((object)part.GetBodies2(sheet?0:1,false)).Length==0,"mixed loft bodies");
            var b=(IBody2)Items((object)part.GetBodies2(sheet?1:0,false)).Single();
            var faults=(IFaultEntity)b.Check3;
            int count=faults==null?b.Check2():faults.Count;
            var faces=Items((object)b.GetFaces()).Cast<IFace2>().ToArray();
            var edges=Items((object)b.GetEdges()).Cast<IEdge>().ToArray();
            trace("form_loft_body",new{sheet,waist,end,faults=count,faces=faces.Length,edges=edges.Length});
            Need(count==0 && faces.Length==(sheet?7:9) && edges.Length==21,"invalid loft topology");
            var p=LoftProfiles(e);
            var corners=new double[7][][];
            int free=0;
            foreach(var edge in edges){
                var a=LoftPoint((object)((IVertex)edge.GetStartVertex()).GetPoint());
                var c=LoftPoint((object)((IVertex)edge.GetEndVertex()).GetPoint());
                if(a[2]>c[2]){var swap=a;a=c;c=swap;}
                bool rim=Near(a[2],c[2]);
                int adjacent=Items((object)edge.GetTwoAdjacentFaces2()).Count(f=>f!=null);
                Need(adjacent==(sheet && rim?1:2),"unexpected open edge");
                if(adjacent==1)free++;
                if(rim)continue;
                int j=Enumerable.Range(0,7).Single(i=>Near(a[0],p[0][2*i],.001) && Near(a[1],p[0][2*i+1],.001));
                var m=LoftPoint((object)edge.GetClosestPointOn(p[1][2*j]*.001,p[1][2*j+1]*.001,waist*.001));
                trace("form_loft_corner",new{j,a,m,c});
                Need(corners[j]==null && Near(a[2],0,.001) && Near(c[2],end,.001) &&
                     Near(c[0],p[2][2*j],.001) && Near(c[1],p[2][2*j+1],.001) &&
                     Near(m[0],p[1][2*j],.02) && Near(m[1],p[1][2*j+1],.02) && Near(m[2],waist,.02),
                     "misaligned loft connector "+j);
                corners[j]=new[]{a,m,c};
            }
            Need(corners.All(c=>c!=null) && free==(sheet?14:0),"incomplete loft boundaries");
            var caps=faces.Where(f=>((ISurface)f.GetSurface()).IsPlane() &&
                Near(Math.Abs(((double[])f.Normal)[2]),1)).Select(f=>f.GetArea()*1e6).OrderByDescending(x=>x).ToArray();
            Need(sheet?caps.Length==0:caps.Length==2 && Near(caps[0],2295,.1) && Near(caps[1],653.5,.1),
                 "unexpected loft end faces");
            double side=faces.Sum(f=>f.GetArea()*1e6)-caps.Sum();
            double volume=sheet?0:((double[])b.GetMassProperties(1))[3]*1e9;
            double span=AxisSpan(b,2);
            // Broad sanity limits on bulk measures, separate from the point
            // and topology checks. The true side panels are curved.
            Need(Near(span,length,.001) && side>100*length && side<200*length &&
                (sheet || (volume>1100*length && volume<1650*length)),"unexpected loft size");
            metric=sheet?side:volume;
            var row=new{sheet,feature=loft.GetTypeName2(),faults=count,middle_mm=waist,outlet_mm=end,
                length_mm=span,offset_mm=corners[0][2][0]+16,free_edges=free,caps_mm2=caps,
                side_area_mm2=side,volume_mm3=volume,corners_mm=corners};
            trace("form_loft_check",row);
            return row;
        }
    }
}
