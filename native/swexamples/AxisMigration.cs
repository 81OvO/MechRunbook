using System;
using System.Linq;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        sealed class Connection {
            public string assembly,name;
            public int id,type;
            public string[] refs,files;
            public int[] entity_types;
            public bool locked;
            internal bool Connects(string a,string b){return files.Contains(a) && files.Contains(b);}
        }
        Connection[] ReadLinks(IModelDoc2 d){
            return Mates(d).Select(f=>{
                Healthy(f);
                var m=(IMate2)f.GetSpecificFeature2();
                Need(m.GetMateEntityCount()==2,"two references required "+f.Name);
                var entities=Enumerable.Range(0,2).Select(i=>(IMateEntity2)m.MateEntity(i)).ToArray();
                var refs=entities.Select(e=>(IComponent2)e.ReferenceComponent).ToArray();
                Need(refs.All(c=>c!=null && Eq(c.GetPathName(),At(Path.GetFileName(c.GetPathName())))),"foreign mate reference");
                var row=new Connection{assembly=Path.GetFileName(d.GetPathName()),name=f.Name,id=f.GetID(),type=m.Type,
                    refs=refs.Select(c=>c.Name2).ToArray(),files=refs.Select(c=>Path.GetFileName(c.GetPathName())).ToArray(),
                    entity_types=entities.Select(e=>e.ReferenceType2).ToArray(),
                    locked=m.Type==Concentric && ((IConcentricMateFeatureData)f.GetDefinition()).LockRotation};
                trace("retrofit_link",row);
                return row;
            }).OrderBy(x=>x.name,StringComparer.Ordinal).ToArray();
        }
        static IModelDoc2 FrameDoc(IModelDoc2 d){return (IModelDoc2)Find(d,AF).GetModelDoc2();}
        Connection[] Links(IModelDoc2 d){return ReadLinks(d).Concat(ReadLinks(FrameDoc(d))).ToArray();}
        readonly List<object> constraints=new List<object>();
        void ReadConstraints(IModelDoc2 top,string phase){
            foreach(var d in new[]{top,FrameDoc(top)}){
                bool sub=Eq(d.GetPathName(),At(AF));
                foreach(var c in Items((object)((IAssemblyDoc)d).GetComponents(true)).Cast<IComponent2>()){
                    int status=c.GetConstrainedStatus();
                    string file=Path.GetFileName(c.GetPathName());
                    bool stationary=sub || file==AF;
                    var row=new{phase,assembly=Path.GetFileName(d.GetPathName()),id=c.Name2,file,
                        status,grounded=c.IsFixed(),expected=stationary?"fixed":"one_coupled_coordinate"};
                    trace("retrofit_constraint",row);constraints.Add(row);
                    // A lock-mated follower can report "fully constrained" relative
                    // to its parent chain while that chain still moves. Preserve the
                    // raw distinction and independently measure every driven pose.
                    Need((status==3 || (!stationary && status==2)) && c.IsFixed()==(file==AF || file==BP),
                        "constraint status "+file+" "+status);
                }
            }
        }
        void CheckOriginal(IModelDoc2 d,double lead){
            var all=AxisInventory(d,"source");
            foreach(var c in all.Where(c=>!Eq(c.GetPathName(),At(AF))))AxisReadPart(c);
            AxisMates(d,false);AxisMates(FrameDoc(d),true);
            Need(Near(AxisLead(d,"retrofit_source"),lead) && Near(AxisNumber(d,"MR_Lead_mm"),lead),"source pitch");
            AxisLimits(d);ReadConstraints(d,"source");
            // Follow the two-link rotor train from the actual screw mate. The
            // component names only authorize the files after geometric resolution.
            var chain=ReadLinks(d);
            var spindle=chain.Single(x=>x.type==LeadScrew).files
                .Single(f=>AxisText((IModelDoc2)Find(d,f).GetModelDoc2(),"MR_Role")=="rotary");
            var output=chain.Single(x=>x.type==Lock && x.files.Contains(spindle));
            var coupling=output.files.Single(a=>a!=spindle);
            var input=chain.Single(x=>x.type==Lock && x.files.Contains(coupling) && !x.files.Contains(spindle));
            var rotor=input.files.Single(a=>a!=coupling);
            var shaft=Find(d,rotor);
            var baseDoc=FrameDoc(d);
            var frame=Items((object)((IAssemblyDoc)baseDoc).GetComponents(true)).Cast<IComponent2>().ToArray();
            var bed=frame.Single(c=>c.IsFixed());
            var motor=frame.Single(c=>!c.IsFixed() && Near(Pose(c)[11],Pose(shaft)[11]) &&
                Near(Pose(c)[9],Pose(shaft)[9]) && Near(Pose(c)[10],Pose(shaft)[10]) &&
                Near(AxisSpan(Body((IModelDoc2)c.GetModelDoc2()),2),60));
            var mount=ReadLinks(baseDoc).Single(x=>x.type==Lock && x.refs.Contains(motor.Name2));
            trace("retrofit_source_resolved",new{spindle,coupling,rotor,mount,input,output,
                housing=motor.Name2,bed=bed.Name2,shaft=Pose(shaft),hub=Pose(Find(d,coupling)),stator=Pose(motor)});
            Need(spindle==BS && coupling==CP && rotor==MS && Eq(motor.GetPathName(),At(SM)) &&
                Eq(bed.GetPathName(),At(BP)) && mount.refs.Contains(bed.Name2) && mount.name=="MR_MotorMount" &&
                input.name=="MR_InputHub" && output.name=="MR_OutputHub" &&
                Near(Pose(shaft)[11],-.086) && Near(Pose(Find(d,coupling))[11],-.024) &&
                Near(Pose(bed)[11],-.086) && Near(Pose(Find(d,BS))[11],.012),"unexpected original drive geometry or dependencies");
            // Face ownership is resolved in the active assembly. A component
            // from the hidden subassembly has no active occurrence context.
            var motorInTop=Find(d,Path.GetFileName(motor.GetPathName()));
            var bedInTop=Find(d,Path.GetFileName(bed.GetPathName()));
            AxisFace(shaft,2,64,8);AxisFace(motorInTop,2,30,8);AxisFace(motorInTop,2,60);
            AxisFace(Find(d,coupling),2,5,8);AxisFace(bedInTop,1,-33);
        }

        // Never ask the CAD system to guess which dangling mates to drop.
        // Remove the sole identified mate first, verify the unaffected graph,
        // then delete only that now-free occurrence in the isolated copy.
        void Unmate(IModelDoc2 d,Connection link){
            Active(d,true);
            var before=ReadLinks(d);
            Need(Path.GetFileName(d.GetPathName())==link.assembly && link.type==Lock &&
                before.Count(x=>Job.Json(x)==Job.Json(link))==1,"stale migration plan");
            var f=Mates(d).Single(x=>x.GetID()==link.id && x.Name==link.name);
            Need(Items((object)f.GetChildren()).Length==0,"mate has dependents");
            d.ClearSelection2(true);
            var sel=(ISelectionMgr)d.SelectionManager;
            Need(f.Select2(false,0) && sel.GetSelectedObjectCount2(-1)==1,"select existing mate");
            var pick=sel.GetSelectedObject6(1,-1);
            var feature=pick as IFeature;
            Need(feature!=null?feature.Name==f.Name && feature.GetID()==f.GetID():
                pick is IMate2 && (ReferenceEquals(pick,(object)f.GetSpecificFeature2()) ||
                    sw.IsSame(pick,f.GetSpecificFeature2())==1),"mate identity changed");
            trace("retrofit_remove_mate",link);
            Need(((IModelDocExtension)d.Extension).DeleteSelection2(0),"mate deletion failed");
            Rebuild(d);
            Need(Job.Json(before.Where(x=>x.name!=link.name).ToArray())==Job.Json(ReadLinks(d)),"unexpected mate loss");
        }
        void RemoveDrive(IModelDoc2 d,string file,Connection link){
            Need((file==SM || file==MS) && link.files.Contains(file) &&
                ReadLinks(d).Count(x=>x.files.Contains(file))==1,"ambiguous drive dependency");
            Unmate(d,link);
            var remaining=ReadLinks(d);
            var a=(IAssemblyDoc)d;
            int count=a.GetComponentCount(true);
            var c=Find(d,file);
            Need(!c.IsFixed() && c.GetParent()==null && Eq(c.GetPathName(),At(file)),"wrong occurrence to remove");
            d.ClearSelection2(true);
            var sel=(ISelectionMgr)d.SelectionManager;
            Need(c.Select4(false,null,false) && sel.GetSelectedObjectCount2(-1)==1,"single occurrence selection required");
            var chosen=sel.GetSelectedObject6(1,-1) as IComponent2;
            Need(chosen!=null && chosen.GetID()==c.GetID() && chosen.Name2==c.Name2 && Eq(chosen.GetPathName(),At(file)),
                "selected occurrence changed");
            trace("retrofit_remove_occurrence",new{file,name=c.Name2,id=c.GetID()});
            Active(d,true);
            Need(((IModelDocExtension)d.Extension).DeleteSelection2(0),"occurrence deletion failed");
            Rebuild(d);
            Need(a.GetComponentCount(true)==count-1 && Items((object)a.GetComponents(true)).Cast<IComponent2>()
                .All(x=>!Eq(x.GetPathName(),At(file))) && Job.Json(remaining)==Job.Json(ReadLinks(d)),"unexpected dependency removal");
        }
        void ChangeFrame(Connection link){
            var d=AxisEditableCopy(AF);
            RemoveDrive(d,SM,link);
            var housing=Insert(d,DriveHousing,0,0,retrofit.FaceZ,false);
            var bed=Find(d,BP);
            var bore=AxisFace(bed,2,retrofit.FaceZ+86+MotorFit.Wall/2,retrofit.Register);
            var pilot=AxisFace(housing,2,retrofit.BossHeight/2,retrofit.Boss);
            var data=(IConcentricMateFeatureData)((IAssemblyDoc)d).CreateMateData(Concentric);
            data.EntitiesToMate=new[]{new DispatchWrapper(bore),new DispatchWrapper(pilot)};
            data.MateAlignment=2;data.LockRotation=true;
            AxisNewMate(d,data,"MotorRegister");
            Mate(d,"MotorSeat",Coincident,AxisFace(bed,2,retrofit.FaceZ+86),AxisFace(housing,2,0));
            Rebuild(d);AxisMates(d,true,true);
            AxisReseal(d,AF);
        }
        void ChangeRotor(Connection link){
            var d=AxisEditableCopy(AX);
            RemoveDrive(d,MS,link);
            var shaft=Insert(d,DriveRotor,0,0,retrofit.FaceZ,false);
            var hub=Find(d,CP);
            AxisFace(shaft,2,retrofit.End-5,retrofit.Shaft);AxisFace(hub,2,5,retrofit.Bore);
            Mate(d,"InputHub",Lock,hub,shaft);
            Rebuild(d);AxisInventory(d,"edited",true);AxisMates(d,false);
            AxisReseal(d,AX);
        }
        static void Aligned(IComponent2 c,double z){
            var pose=Pose(c);
            Need(new[]{1d,0,0,0,1,0,0,0,1,0,0,z*.001,1}.Zip(pose,(a,b)=>Near(a,b,1e-7)).All(x=>x),
                "incorrect drive clocking, axis or offset "+c.Name2);
        }
        object MountHoles(IComponent2 c,double z,double radius,double depth){
            var faces=Items((object)Body((IModelDoc2)c.GetModelDoc2()).GetFaces()).Cast<IFace2>()
                .Where(f=>((ISurface)f.GetSurface()).IsCylinder()).Select(f=>new{
                    p=(double[])((ISurface)f.GetSurface()).CylinderParams,b=(double[])f.GetBox()})
                .Where(x=>Near(x.p[6]*1000,radius) && Near(Math.Abs(x.p[5]),1) &&
                    x.b[2]*1000<z+depth/2 && z+depth/2<x.b[5]*1000).ToArray();
            var holes=faces.Select(x=>new{x=x.p[0]*1000,y=x.p[1]*1000,r=x.p[6]*1000,z0=x.b[2]*1000,z1=x.b[5]*1000}).ToArray();
            trace("retrofit_native_holes",new{instance=c.Name2,z,depth,radius,holes});
            Need(holes.Length==4 && retrofit.Holes.All(p=>holes.Count(h=>Near(p[0],h.x) && Near(p[1],h.y))==1),
                "native mounting pattern mismatch");
            return holes;
        }
        void CheckRetrofit(IModelDoc2 d){
            var graph=Links(d);
            Need(graph.Length==16 && graph.Single(x=>x.name=="MR_MotorRegister" && x.Connects(BP,DriveHousing)).locked &&
                graph.Single(x=>x.name=="MR_MotorSeat" && x.Connects(BP,DriveHousing)).type==Coincident &&
                graph.Single(x=>x.name=="MR_InputHub" && x.Connects(CP,DriveRotor)).type==Lock &&
                graph.Single(x=>x.name=="MR_OutputHub" && x.Connects(BS,CP)).type==Lock,"drive mate graph mismatch");
            var m=retrofit;
            var bed=Find(d,BP);var housing=Find(d,DriveHousing);var hub=Find(d,CP);var shaft=Find(d,DriveRotor);
            Aligned(bed,-86);Aligned(housing,m.FaceZ);Aligned(hub,-24);Aligned(shaft,m.FaceZ);
            AxisFace(housing,2,0);AxisFace(bed,2,m.FaceZ+86);
            AxisFace(housing,2,m.BossHeight/2,m.Boss);AxisFace(bed,2,m.FaceZ+86+MotorFit.Wall/2,m.Register);
            AxisFace(shaft,2,m.End-5,m.Shaft);AxisFace(shaft,0,m.Flat);AxisFace(shaft,2,m.End);
            AxisFace(hub,2,5,m.Bore);AxisFace(hub,0,m.Key);AxisFace(hub,2,15,8);
            var housingHoles=MountHoles(housing,-m.HoleDepth,m.Hole,m.HoleDepth);
            var plateHoles=MountHoles(bed,m.FaceZ+86,m.ClearanceHole,MotorFit.Wall);
            ReadConstraints(d,"reopened");
            Results.Add("drive_fit",new{graph,housingHoles,plateHoles,m.FaceZ,m.Shaft,m.End,m.Bore,m.Flat,m.Key,
                m.Boss,m.Register,m.Pitch,m.Hole,m.ClearanceHole,wall_mm=MotorFit.Wall,engagement_mm=MotorFit.InsertDepth,
                tip_gap_mm=-14-(m.FaceZ+m.End),step_origin_sha256=m.SourceHash});
        }
    }
}
