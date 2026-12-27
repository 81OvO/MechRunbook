using System;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Fabrication {
    // Library only. A separately authorised isolated runner must own the blank
    // part and enforce process, active-document and work-directory boundaries.
    // No application lookup, activation, document creation, save or shutdown.
    public static class Builder {
        static IFeature Plane(IModelDoc2 doc){
            for(var f=doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature)
                if(f.GetTypeName2()=="RefPlane")return f;
            throw new InvalidOperationException("missing first (XY) datum");
        }
        static void Draw(ISketchManager sketch,double[][] path){
            var a=path.Last();
            foreach(var b in path){
                double x=a[0]*.001,y=a[1]*.001,u=b[0]*.001,v=b[1]*.001;
                if(b.Length==4)
                    Plan.Need(sketch.Create3PointArc(x,y,0,u,v,0,b[2]*.001,b[3]*.001,0)!=null,"missing arc");
                else
                    Plan.Need(sketch.CreateLine(x,y,0,u,v,0)!=null,"missing line");
                a=b;
            }
        }
        static void Feature(IModelDoc2 doc,Action guard,Profile profile,string name){
            guard();
            doc.ClearSelection2(true);
            Plan.Need(Plane(doc).Select2(false,0),"cannot select XY datum");
            var sk=(ISketchManager)doc.SketchManager;
            sk.InsertSketch(true);
            Plan.Need(sk.ActiveSketch!=null,"cannot start profile");
            bool db=sk.AddToDB, show=sk.DisplayWhenAdded;
            try{
                sk.AddToDB=true;
                sk.DisplayWhenAdded=false;
                Draw(sk,profile.outline);
            } finally {
                sk.DisplayWhenAdded=show;
                sk.AddToDB=db;
            }
            var section=(IFeature)sk.ActiveSketch;
            section.Name=name+"_Section";
            sk.InsertSketch(true);
            guard();
            doc.ClearSelection2(true);
            Plan.Need(section.Select2(false,0),"cannot select section");
            var fm=(IFeatureManager)doc.FeatureManager;
            double depth=profile.depth_mm*.001;
            var slot=profile as Slot;
            IFeature feature=slot==null
                ? (IFeature)fm.FeatureExtrusion2(true,false,false,0,0,depth,0,false,false,false,false,0,0,
                    false,false,false,false,true,true,true,0,0,false)
                : (IFeature)fm.FeatureCut4(true,false,true,0,0,depth,0,false,false,false,false,0,0,
                    false,false,false,false,false,true,true,false,false,false,3,slot.offset_mm*.001,false,false);
            bool warning;
            Plan.Need(feature!=null && !feature.IsSuppressed() && feature.GetErrorCode2(out warning)==0 &&
                      !warning,"invalid native feature "+name);
            feature.Name=name;
            Plan.Need(feature.Name==name,"feature rename failed");
            doc.ClearSelection2(true);
        }
        static IDimension Width(IModelDoc2 doc,Piece p){
            IFeature boss=null;
            for(var f=doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature){
                if(f.Name!="MRF_"+p.id)continue;
                Plan.Need(boss==null,"ambiguous sheet feature");
                boss=f;
            }
            bool warning;
            Plan.Need(boss!=null && !boss.IsSuppressed() && boss.GetErrorCode2(out warning)==0 &&
                      !warning,"missing or invalid sheet feature");
            var display=boss.GetFirstDisplayDimension() as IDisplayDimension;
            Plan.Need(display!=null && boss.GetNextDisplayDimension(display)==null,"no unique depth dimension");
            var dim=display.GetDimension2(0) as IDimension;
            Plan.Need(dim!=null && Math.Abs(dim.SystemValue*1000-p.depth_mm)<1e-6,"stale sheet width");
            return dim;
        }
        static double Volume(IModelDoc2 d,Piece p){
            var body=(IBody2)((object[])((IPartDoc)d).GetBodies2(0,false)).Single();
            double actual=((double[])body.GetMassProperties(1))[3]*1e9;
            Plan.Need(Math.Abs(actual-p.volume_mm3)<=1e-6*p.volume_mm3,"native volume mismatch");
            return actual;
        }
        public static double EditSheetWidth(IModelDoc2 ownedBlank,Action guard,
            byte[] original,string originalPin,byte[] revision,string revisionPin){
            var before=Plan.Read(original,originalPin);
            var after=Plan.Read(revision,revisionPin);
            double width=Plan.WidthEdit(before,after);
            guard();
            var d=ownedBlank;
            Plan.Need(d!=null && d.GetType()==1 && String.IsNullOrEmpty(d.GetPathName()) &&
                      !d.IsOpenedReadOnly() && !d.IsOpenedViewOnly() && d.GetConfigurationCount()==1 &&
                      ((ISketchManager)d.SketchManager).ActiveSketch==null,"require the owned unsaved sheet");
            Volume(d,before.parts[0]);
            var dim=Width(d,before.parts[0]);
            guard();
            Plan.Need(dim.SetSystemValue3(width*.001,1,null)==0,"native dimension edit refused");
            guard();
            Plan.Need(d.ForceRebuild3(false) && ((IModelDocExtension)d.Extension).NeedsRebuild2==0,"edit rebuild failed");
            Width(d,after.parts[0]);
            return Volume(d,after.parts[0]);
        }
        public static double BuildPart(IModelDoc2 ownedBlank,Action guard,byte[] nativeJson,
                                       string expectedFileSha256,string pieceId){
            var p=Plan.Read(nativeJson,expectedFileSha256).parts.Single(row=>row.id==pieceId);
            guard();
            var d=ownedBlank;
            Plan.Need(d!=null && d.GetType()==1 && String.IsNullOrEmpty(d.GetPathName()) &&
                !d.IsOpenedReadOnly() && !d.IsOpenedViewOnly() && d.GetConfigurationCount()==1 &&
                ((ISketchManager)d.SketchManager).ActiveSketch==null,"require owned blank part");
            var part=(IPartDoc)d;
            var bodies=(object[])part.GetBodies2(0,false);
            Plan.Need(bodies==null || bodies.Length==0,"template contains solids");
            Feature(d,guard,p,"MRF_"+p.id);
            if(p.slot!=null)Feature(d,guard,p.slot,"MRF_"+p.id+"_Void");
            guard();
            Plan.Need(d.ForceRebuild3(false) && ((IModelDocExtension)d.Extension).NeedsRebuild2==0,"rebuild failed");
            if(p.role=="sheet")Width(d,p);
            return Volume(d,p);
        }
    }
}
