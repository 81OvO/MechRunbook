using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // Keys are local to the issuing assembly, mate and occurrence, even
        // when four fasteners refer to one shared part document.
        Dictionary<string,byte[]> bridgeAnchors=new Dictionary<string,byte[]>();
        static readonly string[] BridgeSides={"LN","LP","RN","RP"};

        object BridgeExpectedFace(IComponent2 c,string name){
            var b=bridge;
            string file=Path.GetFileName(c.GetPathName());
            bool plate=file==BridgePlate;
            switch(name){
                case "MR_Slide":
                    Need(file==BridgeGuide || file==BridgeRam,"slider owner");
                    return file==BridgeRam?AxisFace(c,2,b.Ram/2,b.Diameter/2):AxisFace(c,2,-b.Length/2,b.Core/2);
                case "MR_Travel":
                case "MR_RingSeat":
                    Need(plate || file==(name=="MR_Travel"?BridgeRam:BridgeRing),"travel or ring seat owner");
                    return AxisFace(c,2,plate?b.T:0);
                case "MR_RingAxis":
                    Need(plate || file==BridgeRing,"ring axis owner");
                    return plate?AxisFace(c,2,b.T/2,b.Hole/2):AxisFace(c,2,b.Ring/2,b.Inner/2);
                case "MR_GuideSeat":
                case "MR_GuideEnd":
                case "MR_GuideEdge":
                    Need(plate || file==BridgeGuide,"guide owner");
                    if(name=="MR_GuideEdge")return AxisFace(c,1,-b.W/2);
                    bool seat=name=="MR_GuideSeat";
                    return plate?(seat?AxisFace(c,2,b.T):AxisFace(c,0,-b.L/2)):BridgeGuideFace(c,seat);
            }
            foreach(var side in BridgeSides){
                string key="MR_Bolt"+side;
                if(name!=key+"Axis" && name!=key+"Seat")continue;
                double x=side[0]=='L'?-b.X:b.X,y=side[1]=='N'?-b.Y:b.Y;
                bool seat=name==key+"Seat";
                if(plate)return BridgeBoltFace(c,x,y,seat);
                Need(file==BridgeBolt && BridgePose(Pose(c),x,b.Seat,y),"wrong fastener occurrence");
                return seat?AxisFace(c,2,0):AxisFace(c,2,-12,3);
            }
            foreach(int sign in new[]{-1,1}){
                string prefix=sign<0?"MR_Left":"MR_Right";
                if(!name.StartsWith(prefix,StringComparison.Ordinal))continue;
                Need(plate || (file==BridgeFoot && BridgePose(Pose(c),sign*b.X,0)),"wrong support side");
                if(name==prefix+"Seat")return AxisFace(c,2,plate?0:b.H);
                if(name==prefix+"End")return AxisFace(c,0,sign*(plate?b.L:b.F)/2);
                if(name==prefix+"Edge")return AxisFace(c,1,-b.W/2);
            }
            throw new InvalidDataException("unexpected bridge mate "+name);
        }
        bool BridgeSame(object a,object b){
            return a!=null && b!=null && (ReferenceEquals(a,b) || sw.IsSame(a,b)==1);
        }
        void BridgeVerifyFaces(IModelDoc2 d,string phase,string step){
            Active(d);
            string file=Path.GetFileName(d.GetPathName());
            int pending=((IModelDocExtension)d.Extension).NeedsRebuild2;
            Need(d.IsOpenedReadOnly() && pending==0 && Eq(d.GetPathName(),At(file)),"dirty or foreign root");
            var links=ReadLinks(d);
            string doc=Job.Sha(At(file));
            Need(artifacts[file]==doc,"changed on-disk assembly");
            var faces=Mates(d).OrderBy(f=>f.Name,StringComparer.Ordinal).SelectMany(f=>{
                Healthy(f);
                var mate=(IMate2)f.GetSpecificFeature2();
                return Enumerable.Range(0,2).Select(i=>{
                    var e=(IMateEntity2)mate.MateEntity(i);
                    var c=(IComponent2)e.ReferenceComponent;
                    var model=(IModelDoc2)c.GetModelDoc2();
                    string part=Path.GetFileName(c.GetPathName());
                    Need(Owned(model) && Eq(c.GetPathName(),At(part)) && Eq(model.GetPathName(),At(part)) &&
                        !c.IsSuppressed() && !c.IsVirtual && e.ReferenceType2==2,"unresolved mate component");
                    object actual=e.Reference;
                    object expected=BridgeExpectedFace(c,f.Name);
                    bool matches=BridgeSame(actual,expected);
                    var ext=(IModelDocExtension)model.Extension;
                    object local=ext.GetCorrespondingEntity2(actual);
                    bool maps=local is IFace2 && BridgeSame(actual,c.GetCorrespondingEntity(local));
                    string key=file+"|"+f.Name+"|"+c.Name2;
                    byte[] bytes=ext.GetPersistReference3(local) as byte[];
                    Need(bytes!=null && bytes.Length>0,"missing persistent mate reference "+key);
                    bool first=!bridgeAnchors.ContainsKey(key);
                    if(first){
                        Need(phase.StartsWith("saved",StringComparison.Ordinal) && step=="open",
                            "new mate after initial readback "+key);
                        bridgeAnchors.Add(key,bytes);
                    }
                    var original=bridgeAnchors[key];
                    int status;
                    object restored=ext.GetObjectByPersistReference3(original,out status);
                    bool same=status==0 && restored is IFace2 && BridgeSame(local,restored);
                    string pin;
                    using(var stream=new MemoryStream(original,false))pin=Job.Sha(stream);
                    var result=new{mate=f.Name,id=f.GetID(),instance=c.Name2,occurrence=c.GetID(),
                        configuration=c.ReferencedConfiguration,part,path=c.GetPathName(),anchor=pin,
                        matches,maps,status,same,first};
                    trace("bridge_face",new{phase,step,file,result});
                    Need(matches && maps && same,"mate face changed or no longer resolves "+key);
                    return result;
                });
            }).ToArray();
            BridgeRecord("references",new{phase,step,file,doc,path=d.GetPathName(),pending,links,faces});
        }
    }
}
