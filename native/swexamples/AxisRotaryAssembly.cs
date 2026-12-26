using System;
using System.Linq;
using System.IO;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string SwingAxis="MR_AxisPin", SwingSeat="MR_AxialSeat", SwingLimit="MR_Travel";
        object SwingVertex(IComponent2 c,double[] xyz){
            var body=Body((IModelDoc2)c.GetModelDoc2());
            var points=Items((object)body.GetVertices()).Cast<IVertex>().Where(v=>
                ((double[])v.GetPoint()).Zip(xyz,(a,b)=>Near(a*1000,b,.00001)).All(x=>x)).ToArray();
            Need(points.Length==1,"ambiguous travel reference");
            object entity=c.GetCorrespondingEntity(points[0]);
            var owner=entity is IVertex?((IEntity)entity).GetComponent() as IComponent2:null;
            Need(owner!=null && owner.Name2==c.Name2 && Eq(owner.GetPathName(),c.GetPathName()),"travel vertex owner");
            return entity;
        }
        object SwingEntity(IComponent2 c,string mate,bool frame){
            if(mate==SwingAxis)return AxisFace(c,2,frame?swing.H+swing.T/2:swing.T/2,swing.Pin+(frame?0:.1));
            if(mate==SwingSeat)return AxisFace(c,2,frame?swing.H:0);
            Need(mate==SwingLimit,"unknown rotary connection");
            return SwingVertex(c,frame?swing.Anchor:swing.Corner);
        }
        void SwingConnect(IModelDoc2 d,string file){
            var s=swing;
            var lever=FivePlace(d,file,0,0,s.H,s.Q);
            var frame=Find(d,SwingFrame);
            Mate(d,"AxisPin",Concentric,SwingEntity(frame,SwingAxis,true),SwingEntity(lever,SwingAxis,false));
            Mate(d,"AxialSeat",Coincident,SwingEntity(frame,SwingSeat,true),SwingEntity(lever,SwingSeat,false));
            Active(d,true);d.ClearSelection2(true);
            var limit=(IDistanceMateFeatureData)((IAssemblyDoc)d).CreateMateData(5);
            limit.EntitiesToMate=new[]{new DispatchWrapper(SwingEntity(frame,SwingLimit,true)),
                new DispatchWrapper(SwingEntity(lever,SwingLimit,false))};
            limit.MateAlignment=2;limit.IsAdvancedMate=true;
            limit.Distance=s.Span(s.Q)*.001;limit.MaximumDistance=s.Span(-s.Beta)*.001;
            limit.MinimumDistance=s.Span(s.Beta)*.001;
            AxisNewMate(d,limit,"Travel");Rebuild(d);
        }
        double[][] SwingCylinders(IModelDoc2 d){
            return Items((object)Body(d).GetFaces()).Cast<IFace2>().Select(f=>(ISurface)f.GetSurface())
                .Where(x=>x.IsCylinder()).Select(x=>{
                    var p=(double[])x.CylinderParams;
                    Need(p.All(Job.Finite) && Near(Math.Abs(p[5]),1),"non-axial cylinder");
                    return new[]{p[0]*1000,p[1]*1000,p[6]*1000};
                }).OrderBy(x=>x[1]).ThenBy(x=>x[0]).ToArray();
        }
        void SwingPose(double[] p,bool frame,double angle){
            double a=angle*RadSwing,c=Math.Cos(a),s=Math.Sin(a);
            var expected=new[]{c,s,0,-s,c,0,0,0,1,0,0,frame?0:swing.H*.001,1d,0,0,0};
            Need(p.Length==16 && p.All(Job.Finite) && p.Zip(expected,(a1,b)=>Near(a1,b,1e-6)).All(v=>v),
                "pivot frame, phase or seat changed");
        }
        void SwingInspect(IModelDoc2 d,string file,string phase){
            Active(d);
            Need(Eq(d.GetPathName(),At(SwingTop)) &&
                Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"foreign assembly reference");
            var asm=(IAssemblyDoc)d;
            var members=Items((object)asm.GetComponents(false)).Cast<IComponent2>().ToArray();
            Need(!asm.HasUnloadedComponents() && asm.GetLightWeightComponentCount()==0 &&
                members.Length==2 && asm.GetComponentCount(true)==2,"incomplete rotary assembly");
            var data=members.Select(c=>{
                var model=(IModelDoc2)c.GetModelDoc2();
                var name=Path.GetFileName(c.GetPathName());
                bool fixedPart=name==SwingFrame;
                Need(model!=null && (fixedPart || name==file),"unexpected or unresolved rotary member "+name);
                string role=fixedPart?"fixed_support":file==SwingPrior?"prior_lever":"replacement_lever";
                var row=new{id=c.Name2,occurrence=c.GetID(),file=name,path=c.GetPathName(),model=model.GetPathName(),
                    grounded=c.IsFixed(),status=c.GetConstrainedStatus(),suppression=c.GetSuppression2(),
                    hidden=c.IsHidden(false),suppressed=c.IsSuppressed(),virtual_part=c.IsVirtual,nested=c.GetParent()!=null,
                    config=c.ReferencedConfiguration,pose=Pose(c),role=AxisText(model,"MR_Role"),
                    revision=AxisText(model,"MR_Issue"),cylinders_mm=SwingCylinders(model),
                    volume_mm3=((double[])Body(model).GetMassProperties(1))[3]*1e9};
                trace("rotary_component",new{phase,component=row});
                Need(Eq(row.path,At(name)) && Eq(row.model,At(name)) && !row.virtual_part && !row.suppressed
                    && !row.hidden && !row.nested && (row.suppression==2 || row.suppression==3)
                    && !String.IsNullOrEmpty(row.config),"rotary path, configuration or visibility "+name);
                // GetConstrainedStatus is a static solver report. Mobility is established
                // by the independent read-only drag series on each saved issue.
                Need(row.grounded==fixedPart,"rotary grounding "+name);
                Need(row.status==3 || (!fixedPart && row.status==2),"rotary constraint "+name+" "+row.status);
                Need(row.role==role && row.revision==swing.Revision,"rotary role or revision "+name);
                Need(Near(row.volume_mm3,swing.Volume(name,swing.T),.02),"rotary body volume "+name);
                SwingPose(row.pose,fixedPart,fixedPart?0:swing.Q);
                var targets=fixedPart?new[]{swing.Post(-1),swing.Post(1),new[]{0d,0,swing.Pin}}:
                    new[]{new[]{0d,0,swing.Pin+.1},new[]{swing.R,0,(file==SwingPrior?swing.First:swing.Second)/2}};
                Need(row.cylinders_mm.Length==targets.Length && targets.All(t=>row.cylinders_mm.Count(
                    p=>p.Zip(t,(x,y)=>Near(x,y,.00001)).All(v=>v))==1),"physical stop or bore geometry changed");
                return row;
            }).ToArray();
            Need(data.Select(r=>r.id).Distinct().Count()==2 && data.Select(r=>r.occurrence).Distinct().Count()==2 &&
                data.Count(r=>r.file==SwingFrame)==1,"rotary occurrence identity");
            var links=ReadLinks(d);
            Need(links.Length==3 && links.All(c=>c.Connects(SwingFrame,file) && !c.locked) &&
                links.Single(c=>c.name==SwingAxis).type==Concentric && links.Single(c=>c.name==SwingSeat).type==Coincident &&
                links.Single(c=>c.name==SwingLimit).type==5,"unexpected rotary mate set");
            var refs=Mates(d).Select(f=>{
                var mate=(IMate2)f.GetSpecificFeature2();
                var entries=Enumerable.Range(0,2).Select(i=>{
                    var item=(IMateEntity2)mate.MateEntity(i);
                    var c=(IComponent2)item.ReferenceComponent;
                    object actual=item.Reference;
                    object expected=SwingEntity(c,f.Name,Eq(c.GetPathName(),At(SwingFrame)));
                    bool matched=actual!=null && (ReferenceEquals(actual,expected) || sw.IsSame(actual,expected)==1);
                    trace("rotary_reference",new{phase,name=f.Name,owner=c.Name2,matched,type=item.ReferenceType2});
                    Need(matched,"mate entity changed "+f.Name);
                    return new{owner=c.Name2,matched,type=item.ReferenceType2};
                }).ToArray();
                return new{name=f.Name,entries};
            }).ToArray();
            var stop=(IDistanceMateFeatureData)Mates(d).Single(f=>f.Name==SwingLimit).GetDefinition();
            var bound=new{advanced=stop.IsAdvancedMate,min_mm=stop.MinimumDistance*1000,
                max_mm=stop.MaximumDistance*1000,distance_mm=stop.Distance*1000};
            trace("rotary_bound",new{phase,bound});
            Need(bound.advanced && Near(bound.min_mm,swing.Span(swing.Beta),.0001) &&
                Near(bound.max_mm,swing.Span(-swing.Beta),.0001) &&
                Near(bound.distance_mm,swing.Span(swing.Q),.001),"wrong distance range or saved value");
            SwingRecord("assembly",new{phase,path=d.GetPathName(),read_only=d.IsOpenedReadOnly(),components=data,
                links,refs,bound,pending=((IModelDocExtension)d.Extension).NeedsRebuild2});
        }
        void SwingRemove(IModelDoc2 d){
            // Only the three fully recognized links of this fresh local issue.
            foreach(string name in new[]{SwingLimit,SwingSeat,SwingAxis}){
                Active(d,true);
                var before=ReadLinks(d);
                var link=before.Single(x=>x.name==name && x.Connects(SwingFrame,SwingPrior));
                var f=Mates(d).Single(x=>x.GetID()==link.id && x.Name==name);
                Need(Items((object)f.GetChildren()).Length==0,"external mate dependencies");
                d.ClearSelection2(true);
                var sel=(ISelectionMgr)d.SelectionManager;
                Need(f.Select2(false,0) && sel.GetSelectedObjectCount2(-1)==1,"mate selection");
                object chosen=sel.GetSelectedObject6(1,-1);
                var feature=chosen as IFeature;
                Need(feature!=null?feature.GetID()==link.id && feature.Name==link.name:
                    chosen is IMate2 && (ReferenceEquals(chosen,f.GetSpecificFeature2()) ||
                    sw.IsSame(chosen,f.GetSpecificFeature2())==1),"stale mate selection");
                Need(((IModelDocExtension)d.Extension).DeleteSelection2(0),"remove prior mate");
                Rebuild(d);
                Need(Job.Json(before.Where(i=>i.name!=name).ToArray())==Job.Json(ReadLinks(d)),"collateral mate change");
                SwingRecord("invalidated",link);
            }
            var c=Find(d,SwingPrior);
            var selection=(ISelectionMgr)d.SelectionManager;
            d.ClearSelection2(true);
            Need(!c.IsFixed() && c.Select4(false,null,false) && selection.GetSelectedObjectCount2(-1)==1,"prior lever selection");
            var hit=selection.GetSelectedObject6(1,-1) as IComponent2;
            Need(hit!=null && hit.GetID()==c.GetID() && hit.Name2==c.Name2 && Eq(hit.GetPathName(),At(SwingPrior)),
                "stale lever selection");
            Active(d,true);
            Need(((IModelDocExtension)d.Extension).DeleteSelection2(0),"remove prior lever");
            Rebuild(d);
            Need(((IAssemblyDoc)d).GetComponentCount(false)==1 && Find(d,SwingFrame).IsFixed() && !Mates(d).Any(),
                "unrelated reference changed");
        }
    }
}

