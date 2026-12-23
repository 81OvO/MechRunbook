using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using SolidWorks.Interop.sldworks;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // A graph is request-local. Only scalar data and document identities may
    // survive an idle callback. No face or component RCW crosses requests.
    internal sealed class CadModel {
        internal readonly SldWorks App;
        internal readonly IModelDoc2 Doc;
        internal readonly IAssemblyDoc Assembly;
        internal readonly CadRun Run;
        internal readonly Dictionary<string,IModelDoc2> Parts =
            new Dictionary<string,IModelDoc2>(StringComparer.OrdinalIgnoreCase);
        internal readonly Dictionary<string,IComponent2> Components = new Dictionary<string,IComponent2>();
        internal readonly Dictionary<string,D> States = new Dictionary<string,D>();
        readonly Dictionary<string,Dictionary<string,byte[]>> anchors = new Dictionary<string,Dictionary<string,byte[]>>();
        readonly Dictionary<string,D> partData = new Dictionary<string,D>();
        readonly List<D> features = new List<D>();
        readonly List<D> mates = new List<D>();
        readonly string config;
        readonly D digests;
        internal string LiveSalt {get;set;}
        int faceCount;
        internal static object[] Items(object data) {
            return data == null ? new object[0] : (object[])data;
        }
        internal static string Config(IModelDoc2 doc) {
            var configuration=doc.GetActiveConfiguration() as IConfiguration;
            CadInput.Check(configuration!=null && !String.IsNullOrWhiteSpace(configuration.Name),"No active configuration");
            return configuration.Name;
        }
        internal static string FileOf(IModelDoc2 doc) {
            string path=doc.GetPathName();
            CadInput.Check(!String.IsNullOrWhiteSpace(path),"A saved document is required");
            return Path.GetFileName(path);
        }
        internal static string Json(object data) {
            return new JavaScriptSerializer{MaxJsonLength=32*1024*1024}.Serialize(data);
        }
        internal bool Same(object first,object second) {
            return first!=null && second!=null && (ReferenceEquals(first,second) || App.IsSame(first,second)==1);
        }
        internal CadModel(SldWorks app,IModelDoc2 doc,CadRun run,Dictionary<string,IModelDoc2> staged=null,D digests=null) {
            App=app; Doc=doc; Run=run;
            this.digests=digests;
            Active();
            config=Config(doc);
            FileOf(doc);
            if (staged!=null) foreach(var pair in staged) Parts.Add(pair.Key,pair.Value);
            if (doc.GetType()==1) { Parts.Add(FileOf(doc),doc); return; }
            CadInput.Check(doc.GetType()==2,"Expected a part or assembly");
            Assembly=(IAssemblyDoc)doc;
            CadInput.Check(doc.IsEditingSelf() && !Assembly.HasUnloadedComponents() &&
                Assembly.GetLightWeightComponentCount()==0 && Assembly.GetComponentCount(false)==Assembly.GetComponentCount(true),
                "Expected a flat, fully resolved assembly outside component edit mode");
            run.Call("GetComponents");
            var components=Items((object)Assembly.GetComponents(true)).Cast<IComponent2>().ToArray();
            CadInput.Check(components.Length==Assembly.GetComponentCount(true) && components.Length<=512,"Unexpected component count");
            var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var ids=new HashSet<int>();
            foreach(var c in components.OrderBy(x=>x.Name2,StringComparer.Ordinal)) {
                Run.Guard();
                string name=c.Name2, path=c.GetPathName(), file=Path.GetFileName(path);
                int state=c.GetSuppression2(), id=c.GetID();
                var part=c.GetModelDoc2() as IModelDoc2;
                CadInput.Check(!String.IsNullOrWhiteSpace(name) && !name.Any(Char.IsControl) &&
                    names.Add(name) && ids.Add(id) && (state==2 || state==3) && !c.IsVirtual &&
                    !c.IsSuppressed() && !c.IsEnvelope() && part!=null && part.GetType()==1 &&
                    !String.IsNullOrWhiteSpace(path) && String.Equals(path,part.GetPathName(),StringComparison.OrdinalIgnoreCase)
                    && c.ReferencedConfiguration==Config(part),"Unsupported or ambiguous instance: "+name);
                if (!Parts.ContainsKey(file) && staged==null) Parts.Add(file,part);
                CadInput.Check(Parts.ContainsKey(file) && ReferenceEquals(part,Parts[file]),"Wrong part document: "+name);
                var tr=c.Transform2 as IMathTransform;
                var v=tr==null ? null : tr.ArrayData as double[];
                CadInput.Check(v!=null && v.Length>=13 && v.Take(13).All(x=>!Double.IsInfinity(x) && !Double.IsNaN(x))
                    && Math.Abs(v[12]-1)<1e-9, "Invalid transform: "+name);
                Components.Add(name,c);
                States.Add(name,new D{{"instance",name},{"id",id},{"file",FileOf(part)},
                    {"configuration",c.ReferencedConfiguration},{"fixed",c.IsFixed()},
                    {"constrained",c.GetConstrainedStatus()},{"hidden",c.IsHidden(false)},{"transform",v.Take(13).ToArray()}});
            }
        }
        internal void Active() {
            Run.Guard();
            CadInput.Check(Doc!=null && ReferenceEquals((object)App.ActiveDoc,Doc) && !Doc.IsOpenedViewOnly(),
                           "Active model changed or not available");
        }
        internal IModelDoc2[] Documents() {
            return new[]{Doc}.Concat(Parts.OrderBy(p=>p.Key,StringComparer.Ordinal).Select(p=>p.Value))
                .Distinct().ToArray();
        }
        internal string Stamp() {
            var docs=Documents().Select(p=>new object[]{p.GetPathName(),Config(p),p.GetUpdateStamp(),
                p.GetSaveFlag(),p.IsOpenedReadOnly(),((IModelDocExtension)p.Extension).NeedsRebuild2}).ToArray();
            return CadInput.Sha(Json(new object[]{docs,States.Values.ToArray()}));
        }
        internal void Own(string name,IComponent2 c) {
            IComponent2 expected;
            CadInput.Check(Components.TryGetValue(name,out expected) && c!=null &&
                c.GetID()==expected.GetID() && c.Name2==name && c.ReferencedConfiguration==expected.ReferencedConfiguration &&
                c.GetPathName()==expected.GetPathName() && ReferenceEquals((object)c.GetModelDoc2(),(object)expected.GetModelDoc2()),
                "Instance identity lost: "+name);
        }
        static D Geometry(IFace2 face) {
            var surface=face.GetSurface() as ISurface;
            CadInput.Check(surface!=null,"Missing surface");
            bool plane=surface.IsPlane(), cylinder=surface.IsCylinder();
            var d=new D{{"surface",plane?"plane":cylinder?"cylinder":"other"},{"area_mm2",face.GetArea()*1e6}};
            if (plane || cylinder) {
                var p=(plane ? surface.PlaneParams : surface.CylinderParams) as double[];
                CadInput.Check(p!=null && p.Length==(plane?6:7),"Invalid surface");
                d["point_mm"]=p.Skip(plane ? 3 : 0).Take(3).Select(v=>v*1000).ToArray();
                d["direction"]=plane ? (double[])face.Normal : p.Skip(3).Take(3).ToArray();
                if (cylinder) d["radius_mm"]=p[6]*1000;
            }
            return d;
        }
        string Local(string file,string configuration,byte[] bytes,IFace2 face,D row) {
            // Bind copy references to the reviewed input assembly as well as
            // the part. A new output requires a fresh inspection before reuse.
            if(digests==null)return CadInput.Local(file,configuration,LiveSalt,bytes);
            string entry=FileOf(Doc);
            CadInput.Check(bytes!=null && bytes.Length!=0,"Missing native face reference");
            if((string)row["surface"]=="other") {
                // Not selectable for a new native mate. Preserve strict opaque
                // identity for inspection and fail closed on any audit drift.
                return CadInput.Local(file,configuration,"opaque-v1\n"+entry+"\n"+digests[entry]+"\n"+digests[file],bytes);
            }
            Run.Call("GetEdgeCount"); int edges=face.GetEdgeCount();
            Run.Call("GetLoopCount"); int loops=face.GetLoopCount();
            return CadFaceKey.Copy(file,configuration,entry,digests[entry],digests[file],row,edges,loops);
        }
        static string Qualified(string instance,string key) { return CadInput.Qualified(instance,key); }
        internal D RebindCatalog(string file) {
            Catalog(file);
            return partData[file];
        }
        internal void Catalog(string file) {
            if (anchors.ContainsKey(file)) return;
            var doc=Parts[file];
            var ext=(IModelDocExtension)doc.Extension;
            string configuration=Config(doc);
            var table=new Dictionary<string,byte[]>();
            var rows=new List<D>();
            Run.Call("GetBodies2");
            var solids=Items((object)((IPartDoc)doc).GetBodies2(0,false));
            CadInput.Check(solids.Length>0,"No solid bodies: "+file);
            foreach(IBody2 body in solids) {
                Run.Call("GetFaces");
                foreach(IFace2 face in Items((object)body.GetFaces())) {
                    Run.Guard();
                    CadInput.Check(++faceCount<=40000,"Document face limit exceeded");
                    Run.Call("GetPersistReference3");
                    var bytes=ext.GetPersistReference3(face) as byte[];
                    var row=Geometry(face);
                    string key=Local(file,configuration,bytes,face,row);
                    CadFaceKey.Insert(table,key,bytes);
                    row["local"]=key;
                    rows.Add(row);
                    CadInput.Check(rows.Count<=20000,"Part face limit exceeded");
                }
            }
            anchors.Add(file,table);
            partData.Add(file,new D{{"file",file},{"configuration",configuration},{"solids",solids.Length},
                {"faces",rows.OrderBy(f=>(string)f["local"],StringComparer.Ordinal).ToArray()}});
        }
        string FileFor(string instance) {
            if (Assembly==null) {
                CadInput.Check(instance=="$part","Use $part for an active part");
                return FileOf(Doc);
            }
            CadInput.Check(States.ContainsKey(instance),"Unknown instance: "+instance);
            return (string)States[instance]["file"];
        }
        internal string Identify(string instance,object entity) {
            string file=FileFor(instance);
            var part=Parts[file];
            var ext=(IModelDocExtension)part.Extension;
            CadInput.Check(entity is IFace2,"Expected a face");
            object local=entity;
            if (Assembly!=null) {
                Own(instance,((IEntity)entity).GetComponent() as IComponent2);
                local=ext.GetCorrespondingEntity2(entity);
                CadInput.Check(local is IFace2 && Same(entity,(object)Components[instance].GetCorrespondingEntity(local)),
                    "Face does not map back to its part and occurrence");
            }
            Run.Call("GetPersistReference3");
            var bytes=ext.GetPersistReference3(local) as byte[];
            var localFace=(IFace2)local;
            D geometry=digests==null?null:Geometry(localFace);
            string key=Local(file,Config(part),bytes,localFace,geometry);
            Catalog(file);
            var table=anchors[file];
            if (!table.ContainsKey(key)) {
                CadInput.Check(digests==null || (string)geometry["surface"]=="other","Mapped face geometry differs from the part catalog");
                var matches=table.Where(pair=>ext.IsSamePersistentID(pair.Value,bytes)==1).Take(2).ToArray();
                CadInput.Check(matches.Length==1,"Unresolved or ambiguous face");
                key=matches[0].Key;
            }
            int e;
            Run.Call("GetObjectByPersistReference3");
            var restored=ext.GetObjectByPersistReference3(table[key],out e);
            CadInput.Check(e==0 && Same(local,restored),"Persistent face changed");
            return Qualified(instance,key);
        }
        internal string ResolveAlias(string name,string alias,string key) {
            if (name==alias) return key;
            string file=FileFor(name);
            Catalog(file);
            string local=anchors[file].Keys.Single(k=>Qualified(alias,k)==key);
            return Qualified(name,local);
        }
        internal object Pick(string instance,string key,int index) {
            Active();
            string file=FileFor(instance);
            Catalog(file);
            var targets=anchors[file].Where(t=>Qualified(instance,t.Key)==key).Take(2).ToArray();
            if(targets.Length!=1) {
                Run.Result["face_mismatch"]=new D{{"catalog_faces",anchors[file].Count},{"matches",targets.Length},
                    {"identity",digests==null?"live":"copy-face-v2"},{"requested_prefix",key.Substring(0,12)}};
                throw new InvalidDataException("Face missing or ambiguous on "+instance);
            }
            var ext=(IModelDocExtension)Parts[file].Extension;
            int status;
            Run.Call("GetObjectByPersistReference3");
            object face=ext.GetObjectByPersistReference3(targets[0].Value,out status);
            CadInput.Check(status==0 && face is IFace2,"Stale face");
            if (Assembly!=null) face=Components[instance].GetCorrespondingEntity(face);
            CadInput.Check(Identify(instance,face)==key,"Wrong occurrence");
            var sm=(ISelectionMgr)Doc.SelectionManager;
            Run.Call("Select4");
            CadInput.Check(((IEntity)face).Select4(index>1,null) && sm.GetSelectedObjectCount2(-1)==index,"Face selection failed");
            var selected=sm.GetSelectedObject6(index,-1);
            CadInput.Check(Identify(instance,selected)==key,"Selected a different face");
            return selected;
        }
        internal IEnumerable<IFeature> MateGroup() {
            int n=0;
            for (var f=Doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature) {
                Run.Guard();
                CadInput.Check(++n<=50000,"Feature limit");
                if (f.GetTypeName2()!="MateGroup") continue;
                for (var child=f.GetFirstSubFeature() as IFeature;child!=null;child=child.GetNextSubFeature() as IFeature) {
                    Run.Guard();
                    CadInput.Check(++n<=50000,"Feature limit");
                    yield return child;
                }
            }
        }
        internal D ReadMate(IFeature feature,bool strict) {
            bool warning;
            int error=feature.GetErrorCode2(out warning);
            var mate=feature.GetSpecificFeature2() as IMate2;
            var row=new D{{"name",feature.Name},{"id",feature.GetID()},{"error",error},{"warning",warning},
                {"suppressed",feature.IsSuppressed()},{"type",mate==null?-1:mate.Type},{"alignment",null}};
            var sides=new List<D>();
            row["sides"]=sides;
            if (strict) CadInput.Check(mate!=null && error==0 && !warning && !feature.IsSuppressed() &&
                new[]{0,1,3,5}.Contains(mate.Type) && mate.GetMateEntityCount()==2,"Unsupported or unhealthy mate: "+feature.Name);
            if (mate==null) return row;
            if (!strict && (error!=0 || warning || (bool)row["suppressed"])) return row;
            row["alignment"]=mate.Alignment;
            if (mate.Type==1 && !feature.IsSuppressed()) {
                row["locked"]=((IConcentricMateFeatureData)feature.GetDefinition()).LockRotation;
            }
            if (mate.Type==5 && !feature.IsSuppressed()) {
                var d=(IDistanceMateFeatureData)feature.GetDefinition();
                row["distance_mm"]=d.Distance*1000;
                row["flip"]=d.FlipDimension;
                row["advanced"]=d.IsAdvancedMate;
                if (strict) CadInput.Check(!d.IsAdvancedMate,"Limit mate not supported in edit mode");
            }
            for(int i=0;i<mate.GetMateEntityCount();i++) {
                var side=(IMateEntity2)mate.MateEntity(i);
                var c=side==null ? null : (IComponent2)side.ReferenceComponent;
                var binding=new D{{"instance",c==null?null:c.Name2},{"face",null}};
                sides.Add(binding);
                if (c==null || !(side.Reference is IFace2)) {
                    CadInput.Check(!strict,"Unresolved or non-face reference: "+feature.Name);
                    continue;
                }
                Own(c.Name2,c);
                binding["face"]=Identify(c.Name2,(object)side.Reference);
            }
            if (strict) CadInput.Check(!Equals(sides[0]["instance"],sides[1]["instance"]),"Mate binds one occurrence twice");
            return row;
        }
        void Feature(IFeature f,int parent,int depth) {
            Run.Guard();
            CadInput.Check(features.Count<50000 && depth<48,"Feature traversal limit");
            bool warning;
            int code=f.GetErrorCode2(out warning), index=features.Count;
            features.Add(new D{{"parent",parent},{"name",f.Name},{"type",f.GetTypeName2()},
                {"id",f.GetID()},{"suppressed",f.IsSuppressed()},{"error",code},{"warning",warning}});
            for(var c=f.GetFirstSubFeature() as IFeature;c!=null;c=c.GetNextSubFeature() as IFeature)
                Feature(c,index,depth+1);
        }
        internal D Describe(bool strict) {
            Active();
            foreach(string file in Parts.Keys) Catalog(file);
            int occurrences=0;
            foreach(var pair in States) {
                var local=anchors[(string)pair.Value["file"]];
                occurrences+=local.Count;
                CadInput.Check(occurrences<=100000,"Assembly face limit exceeded");
                pair.Value["faces"]=local.Keys.OrderBy(k=>k,StringComparer.Ordinal).Select(k=>Qualified(pair.Key,k)).ToArray();
            }
            if (Assembly==null) {
                var local=anchors[FileOf(Doc)];
                States.Add("$part",new D{{"instance","$part"},{"file",FileOf(Doc)},{"configuration",config},
                    {"faces",local.Keys.OrderBy(k=>k,StringComparer.Ordinal).Select(k=>Qualified("$part",k)).ToArray()}});
            }
            Run.Call("FirstFeature");
            for(var f=Doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature) Feature(f,-1,0);
            if (Assembly!=null) foreach(var f in MateGroup()) mates.Add(ReadMate(f,strict));
            if (strict) {
                CadInput.Check(mates.Select(m=>(string)m["name"]).Distinct(StringComparer.OrdinalIgnoreCase).Count()==mates.Count &&
                    mates.Select(m=>(int)m["id"]).Distinct().Count()==mates.Count,"Ambiguous mate identity");
                foreach(var pair in Components) {
                    int expected=mates.Count(m=>((List<D>)m["sides"]).Any(s=>(string)s["instance"]==pair.Key));
                    CadInput.Check(Items((object)pair.Value.GetMates()).Length==expected,"Unaccounted mates: "+pair.Key);
                }
            }
            Active();
            return new D{{"type",Assembly==null?"part":"assembly"},{"file",FileOf(Doc)},{"configuration",config},
                {"read_only",Doc.IsOpenedReadOnly()},{"needs_rebuild",((IModelDocExtension)Doc.Extension).NeedsRebuild2},
                {"features",features},{"instances",States.Values.ToArray()},{"parts",partData.Values.ToArray()},{"mates",mates}};
        }
    }
}
