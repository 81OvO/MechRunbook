// Generated feature recipe. Compile as a library with a local release interop.
// Only a separately authorised supervisor may supply its own new unsaved part.
// Coordinates and targets are in millimetres. SOLIDWORKS uses SI at the boundary.
using System;
using System.Collections.Generic;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    public static class FeatureTree {
        internal sealed class Op {
            internal readonly string Id, Kind;
            internal readonly int Axis;
            internal readonly double Offset, Forward, Reverse, Size, Volume;
            internal readonly double[] Points, Center, Bounds;
            // Axis = omitted world coordinate, -1 for edge treatment. Points
            // are uv pairs or xyz triples. Size is zero for polygon profiles.
            internal Op(string id, string kind, int axis, double offset, double forward,
                        double reverse, double[] points, double size, double volume,
                        double[] center, double[] bounds) {
                Id=id; Kind=kind; Axis=axis; Offset=offset; Forward=forward; Reverse=reverse;
                Points=points; Size=size; Volume=volume; Center=center; Bounds=bounds;
            }
            internal string Name { get { return "MRF_"+Id; } }
            internal string Profile { get { return "MRS_"+Id; } }
            internal string Datum { get { return "MRP_"+Id; } }
        }

        internal static Op[] Recipe() {
            return new Op[] {
                // __MECHRUNBOOK_OPERATIONS__
            };
        }

        // These are measurements after the corresponding step, before any
        // later feature changes the solid. A failed build returns no receipt.
        public sealed class Reading {
            public string Id, Kind, Feature, Type, Profile, Plane;
            public int FeatureId, FaceCount, Segments, Relations;
            public int? SketchStatus, DefineResult;
            public string[] DimensionNames;
            public double VolumeMm3, ChangeMm3;
            public double[] CenterMm, BoundsMm;
        }

        static void Need(bool condition, string why) {
            if (!condition) throw new InvalidOperationException(why);
        }
        static bool Near(double x, double y, double tolerance) {
            return Math.Abs(x-y)<=tolerance;
        }
        static object[] Items(object value) {
            return value==null ? new object[0] : (object[])value;
        }

        // Rotation rows are local basis vectors in model coordinates. Translation
        // is in metres. Use sketch->model (the inverse of ModelToSketchTransform).
        internal sealed class Frame {
            readonly double[] t;
            internal readonly int Axis, Sign;
            internal Frame(double[] localToModel) {
                t=localToModel;
                Need(t!=null && t.Length==16 && Near(t[12],1,1e-10) &&
                    t.Take(12).All(v=>!Double.IsNaN(v) && !Double.IsInfinity(v)), "bad transform");
                for (int i=0;i<3;i++) for (int j=0;j<=i;j++) {
                    double dot=0;
                    for (int k=0;k<3;k++) dot+=t[3*i+k]*t[3*j+k];
                    Need(Near(dot,i==j ? 1 : 0,1e-9), "non-rigid transform");
                }
                for (int i=0;i<3;i++) {
                    int j=(i+1)%3,k=(i+2)%3;
                    Need(Near(t[j]*t[3+k]-t[k]*t[3+j],t[6+i],1e-9), "mirrored frame");
                }
                Axis=Array.FindIndex(t,6,3,v=>Math.Abs(v)>0.5)-6;
                Need(Axis>=0 && Near(Math.Abs(t[6+Axis]),1,1e-10) &&
                    Near(t[Axis],0,1e-9) && Near(t[3+Axis],0,1e-9), "oblique datum");
                Sign=Math.Sign(t[6+Axis]);
            }
            internal void CheckPlane(int axis, double offsetMm) {
                Need(axis==Axis && Near(t[9+Axis]*1000,offsetMm,1e-6), "wrong sketch support");
            }
            internal int OffsetConstraint(double offsetMm) {
                // swRefPlaneReferenceConstraint_Distance | OptionFlip as needed.
                return 8 | (offsetMm*Sign<0 ? 256 : 0);
            }
            internal double[] Project(int axis, double offsetMm, double uMm, double vMm) {
                CheckPlane(axis,offsetMm);
                var q=new double[3];
                q[axis]=offsetMm*.001;
                q[axis==0 ? 1 : 0]=uMm*.001;
                q[axis==2 ? 1 : 2]=vMm*.001;
                var result=new double[2];
                for (int i=0;i<3;i++) {
                    result[0]+=(q[i]-t[9+i])*t[i];
                    result[1]+=(q[i]-t[9+i])*t[3+i];
                }
                return result;
            }
        }

        internal sealed class Extent {
            internal readonly bool Single, Flip;
            internal readonly double D1, D2;
            internal Extent(Op op, Frame frame) {
                frame.CheckPlane(op.Axis,op.Offset);
                bool negative=op.Forward==0;
                Single=negative || op.Reverse==0;
                // Default boss points along sketch +Z. A cut defaults to -Z.
                int defaultSign=op.Kind=="cut" ? -frame.Sign : frame.Sign;
                Flip=(negative ? -1 : 1)!=defaultSign;
                D1=(negative ? op.Reverse : op.Forward)*.001;
                D2=Single ? 0 : op.Reverse*.001;
            }
        }

        internal static bool AtEdge(double[] points, int i, double[] closestM) {
            Need(closestM!=null && closestM.Length>=3, "edge projection unavailable");
            double squared=0;
            for (int j=0;j<3;j++) {
                double delta=points[i+j]-closestM[j]*1000;
                squared+=delta*delta;
            }
            Need(!Double.IsNaN(squared) && !Double.IsInfinity(squared), "invalid edge projection");
            return squared<=1e-10; // 0.00001 mm radial tolerance
        }

        internal static Reading Measure(Op op, double[] massSI, double[] boundsM, int faceCount) {
            Need(faceCount>0 && massSI!=null && massSI.Length>=4 && boundsM!=null &&
                boundsM.Length==6, "incomplete solid measurements");
            var row=new Reading {
                Id=op.Id, Kind=op.Kind, Feature=op.Name, FaceCount=faceCount,
                VolumeMm3=massSI[3]*1e9, CenterMm=massSI.Take(3).Select(x=>1000*x).ToArray(),
                BoundsMm=boundsM.Select(x=>1000*x).ToArray()
            };
            Need(row.VolumeMm3>0 && Near(row.VolumeMm3,op.Volume,Math.Max(1e-5,op.Volume*1e-7)),
                "volume mismatch");
            for (int i=0;i<3;i++) {
                Need(Near(row.CenterMm[i],op.Center[i],1e-5), "centroid mismatch");
                Need(row.BoundsMm[i]<row.BoundsMm[i+3] && Near(row.BoundsMm[i],op.Bounds[i],1e-5)
                    && Near(row.BoundsMm[i+3],op.Bounds[i+3],1e-5), "extremum mismatch");
            }
            return row;
        }

        static void Healthy(IFeature feature) {
            bool warning;
            Need(feature!=null && !feature.IsSuppressed() &&
                feature.GetErrorCode2(out warning)==0 && !warning, "missing or unhealthy feature");
        }
        static void Name(IFeature feature, string name) {
            Healthy(feature);
            feature.Name=name;
            Need(feature.Name==name, "cannot assign "+name);
        }
        static Frame PlaneFrame(IFeature plane) {
            Need(plane!=null && plane.GetTypeName2()=="RefPlane", "missing reference plane");
            var reference=plane.GetSpecificFeature2() as IRefPlane;
            Need(reference!=null, "invalid reference plane");
            return new Frame(reference.Transform.ArrayData as double[]);
        }
        static void SketchShape(ISketchManager manager, Op op, Frame frame) {
            var uv=new List<double[]>();
            for (int i=0;i<op.Points.Length;i+=2)
                uv.Add(frame.Project(op.Axis,op.Offset,op.Points[i],op.Points[i+1]));
            if (op.Size>0) {
                Need(manager.CreateCircleByRadius(uv[0][0],uv[0][1],0,op.Size*.001)!=null,
                     "circle creation failed");
            } else {
                for (int i=0;i<uv.Count;i++) {
                    var a=uv[i];
                    var b=uv[(i+1)%uv.Count];
                    Need(manager.CreateLine(a[0],a[1],0,b[0],b[1],0)!=null, "line creation failed");
                }
            }
        }
        static IBody2 Body(IPartDoc part) {
            var solids=Items((object)part.GetBodies2(0,false));
            Need(solids.Length==1 && Items((object)part.GetBodies2(1,false)).Length==0,
                 "expected one solid and no sheets");
            return (IBody2)solids[0];
        }
        static Reading ReadBody(Op op, IBody2 body) {
            var bounds=new double[6];
            for (int i=0;i<6;i++) {
                int axis=i%3, sign=i<3 ? -1 : 1;
                double x,y,z;
                Need(body.GetExtremePoint(axis==0 ? sign : 0,axis==1 ? sign : 0,axis==2 ? sign : 0,
                     out x,out y,out z), "extremum unavailable");
                bounds[i]=axis==0 ? x : (axis==1 ? y : z);
            }
            return Measure(op,body.GetMassProperties(1) as double[],bounds,body.GetFaceCount());
        }
        static IEnumerable<string> Dimensions(IFeature feature) {
            int count=0;
            for (var view=feature.GetFirstDisplayDimension() as IDisplayDimension;view!=null;
                 view=feature.GetNextDisplayDimension(view) as IDisplayDimension) {
                var dimension=(IDimension)view.GetDimension2(0);
                Need(++count<=512 && dimension!=null && !String.IsNullOrEmpty(dimension.FullName) &&
                     !Double.IsNaN(dimension.SystemValue) && !Double.IsInfinity(dimension.SystemValue),
                     "bad dimension inventory");
                yield return dimension.FullName;
            }
        }

        sealed class Worker {
            readonly ISldWorks app;
            readonly IModelDoc2 doc;
            readonly Action guard;
            readonly bool define;
            readonly IFeature[] planes=new IFeature[3];
            IFeature origin;
            IPartDoc Part { get { return (IPartDoc)doc; } }
            IFeatureManager Features { get { return (IFeatureManager)doc.FeatureManager; } }
            ISketchManager Sketches { get { return (ISketchManager)doc.SketchManager; } }
            IModelDocExtension Extension { get { return (IModelDocExtension)doc.Extension; } }
            ISelectionMgr Selection { get { return doc.SelectionManager as ISelectionMgr; } }

            internal Worker(ISldWorks app, IModelDoc2 blank, Action guard, bool define) {
                Need(app!=null && blank!=null && guard!=null, "owned application, part and guard required");
                this.app=app; doc=blank; this.guard=guard; this.define=define;
            }
            void Active() {
                guard();
                Need(!app.CommandInProgress && app.GetDocumentCount()==1 &&
                    Object.ReferenceEquals((object)app.ActiveDoc,doc) && doc.GetType()==1 &&
                    String.IsNullOrEmpty(doc.GetPathName()) && !doc.IsOpenedViewOnly() &&
                    !doc.IsOpenedReadOnly() && doc.GetConfigurationCount()==1,
                    "expected the supervisor's sole active new writable part");
            }
            void Blank() {
                Active();
                var equations=(IEquationMgr)doc.GetEquationMgr();
                Need(Sketches.ActiveSketch==null && Selection.GetSelectedObjectCount2(-1)==0 &&
                    equations.GetCount()==0 && !equations.LinkToFile &&
                    Items((object)Part.GetBodies2(0,false)).Length==0 &&
                    Items((object)Part.GetBodies2(1,false)).Length==0, "part is not empty");
                // A standard new part has system folders, three default planes
                // and its origin. Do not rely on the order or language of planes.
                int count=0;
                for (var f=doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature) {
                    Need(++count<=256 && origin==null, "unexpected template feature");
                    string kind=f.GetTypeName2();
                    if (kind=="OriginProfileFeature") origin=f;
                    else if (kind=="RefPlane") {
                        var frame=PlaneFrame(f);
                        frame.CheckPlane(frame.Axis,0);
                        Need(planes[frame.Axis]==null, "duplicate principal plane");
                        planes[frame.Axis]=f;
                    } else Need(kind!="ProfileFeature" && kind!="3DProfileFeature" &&
                                planes.All(p=>p==null), "unexpected sketch or reference geometry");
                }
                Need(origin!=null && planes.All(p=>p!=null), "standard empty part template required");
            }
            IFeature Named(string name) {
                var f=Part.FeatureByName(name) as IFeature;
                Healthy(f);
                Need(f.Name==name, "feature identity changed");
                return f;
            }
            IFeature Support(Op op) {
                var reference=planes[op.Axis];
                if (op.Offset==0) return reference;
                var frame=PlaneFrame(reference);
                doc.ClearSelection2(true);
                Need(reference.Select2(false,0), "cannot select base plane");
                Need((object)Features.InsertRefPlane(frame.OffsetConstraint(op.Offset),Math.Abs(op.Offset)*.001,
                     0,0,0,0)!=null, "offset plane failed");
                var plane=(IFeature)Extension.GetLastFeatureAdded();
                PlaneFrame(plane).CheckPlane(op.Axis,op.Offset);
                Name(plane,op.Datum);
                doc.ClearSelection2(true);
                Need(plane.Select2(false,0), "cannot select new plane");
                doc.BlankRefGeom();
                doc.ClearSelection2(true);
                return plane;
            }
            int DefineProfile(ISketchManager manager) {
                // Local sketch dimensions only. Do not change global prompts,
                // inference options or user preferences to force a solution.
                doc.ClearSelection2(true);
                var sketch=origin.GetSpecificFeature2() as ISketch;
                Need(sketch!=null, "missing origin sketch");
                var points=Items((object)sketch.GetSketchPoints2()).OfType<ISketchPoint>().ToArray();
                var data=Selection.CreateSelectData();
                data.Mark=2|4;
                Need(points.Length==1 && points[0].Select4(false,data), "missing dimension datum");
                int result=manager.FullyDefineSketch(true,true,2|4|512,true,1,null,1,null,1,1);
                doc.ClearSelection2(true);
                Need(result==0, "native auto-dimension failed, code "+result);
                return result;
            }
            IFeature Extrude(Op op, out string support, out int? defineResult) {
                var plane=Support(op);
                support=plane.Name;
                defineResult=null;
                Active();
                doc.ClearSelection2(true);
                Need(plane.Select2(false,0), "cannot select sketch plane");
                var manager=Sketches;
                manager.InsertSketch(true);
                var sketch=(ISketch)manager.ActiveSketch;
                Need(sketch!=null && !sketch.Is3D(), "expected planar sketch");
                var section=(IFeature)sketch;
                var frame=new Frame(sketch.ModelToSketchTransform.IInverse().ArrayData as double[]);
                var ext=new Extent(op,frame);
                bool db=manager.AddToDB, display=manager.DisplayWhenAdded;
                try {
                    manager.AddToDB=true;
                    manager.DisplayWhenAdded=false;
                    SketchShape(manager,op,frame);
                    if (define) {
                        manager.DisplayWhenAdded=true;
                        manager.AddToDB=false;
                        defineResult=DefineProfile(manager);
                    }
                } finally {
                    manager.DisplayWhenAdded=display;
                    manager.AddToDB=db;
                }
                section.Name=op.Profile;
                manager.InsertSketch(true);
                Need(manager.ActiveSketch==null && section.Name==op.Profile, "cannot close named profile");
                Active();
                doc.ClearSelection2(true);
                Need(section.Select2(false,0), "cannot select profile");
                // Blind extents start at the actual datum. D1 and D2 are in metres.
                if (op.Kind=="cut")
                    return (IFeature)Features.FeatureCut4(ext.Single,false,ext.Flip,0,0,ext.D1,ext.D2,
                        false,false,false,false,0,0,false,false,false,false,false,true,true,
                        false,false,false,0,0,false,false);
                return (IFeature)Features.FeatureExtrusion2(ext.Single,false,ext.Flip,0,0,ext.D1,ext.D2,
                    false,false,false,false,0,0,false,false,false,false,true,true,true,0,0,false);
            }
            IFeature Finish(Op op) {
                var edges=Items((object)Body(Part).GetEdges()).Cast<IEdge>().ToArray();
                var chosen=new HashSet<int>();
                doc.ClearSelection2(true);
                for (int i=0;i<op.Points.Length;i+=3) {
                    int match=-1;
                    var p=op.Points;
                    for (int j=0;j<edges.Length;j++) {
                        var q=edges[j].GetClosestPointOn(p[i]*.001,p[i+1]*.001,p[i+2]*.001) as double[];
                        if (!AtEdge(p,i,q)) continue;
                        Need(match<0, "ambiguous edge");
                        match=j;
                    }
                    Need(match>=0 && chosen.Add(match), "missing or repeated edge");
                    Need(((IEntity)edges[match]).Select4(i>0,null), "cannot select edge");
                }
                Need(Selection.GetSelectedObjectCount2(-1)==chosen.Count, "edge selection mismatch");
                Active();
                double size=op.Size*.001;
                // Follow tangent contours as in OCCT. Keep other features.
                if (op.Kind=="fillet")
                    return Features.FeatureFillet3(1|2|64|128,size,0,0,0,0,0,
                        null,null,null,null,null,null,null) as IFeature;
                return (IFeature)Features.InsertFeatureChamfer(2|4,2,size,Math.PI/4,size,0,0,0);
            }

            void Rebuild() {
                Active();
                doc.ClearSelection2(true);
                Need(doc.ForceRebuild3(false) && Extension.NeedsRebuild2==0 &&
                    Sketches.ActiveSketch==null, "full rebuild did not complete");
                Active();
            }
            void InspectProfile(Op op, IFeature feature, Reading row, List<string> dimensions) {
                var section=Named(op.Profile);
                var sketch=section.GetSpecificFeature2() as ISketch;
                Need(sketch!=null, "invalid sketch reference");
                var frame=new Frame(sketch.ModelToSketchTransform.IInverse().ArrayData as double[]);
                var ext=new Extent(op,frame);
                var def=feature.GetDefinition() as IExtrudeFeatureData2;
                Need(def!=null && def.BothDirections==!ext.Single && def.GetEndCondition(true)==0 &&
                    Near(def.GetDepth(true),ext.D1,1e-9) && (ext.Single ||
                    (def.GetEndCondition(false)==0 && Near(def.GetDepth(false),ext.D2,1e-9))),
                    "extrusion depth mismatch");
                if (op.Offset!=0) {
                    var datum=Named(op.Datum);
                    PlaneFrame(datum).CheckPlane(op.Axis,op.Offset);
                    dimensions.AddRange(Dimensions(datum));
                }
                var relations=(ISketchRelationManager)sketch.RelationManager;
                row.Profile=op.Profile;
                row.SketchStatus=sketch.GetConstrainedStatus();
                row.Relations=relations.GetRelationsCount(0);
                row.Segments=Items((object)sketch.GetSketchSegments()).Length;
                var profileDimensions=Dimensions(section).ToArray();
                dimensions.AddRange(profileDimensions);
                Need(row.Segments==op.Points.Length/2 &&
                    (row.SketchStatus==3 || (!define && row.SketchStatus==2)) &&
                    (!define || profileDimensions.Length>0) && row.Relations>=0 &&
                    relations.GetRelationsCount(1)==0 && relations.GetRelationsCount(2)==0 &&
                    relations.GetRelationsCount(6)==0, "sketch or constraint mismatch");
            }
            Reading Inspect(Op op, int featureId, string support, int? definition) {
                var feature=Named(op.Name);
                Need(feature.GetID()==featureId, "rebuilt feature identity mismatch");
                var row=ReadBody(op,Body(Part));
                row.Type=feature.GetTypeName2();
                row.FeatureId=featureId;
                row.Plane=support;
                row.DefineResult=definition;
                var dimensions=Dimensions(feature).ToList();
                if (op.Axis>=0) InspectProfile(op,feature,row,dimensions);
                else if (op.Kind=="fillet") {
                    var def=feature.GetDefinition() as ISimpleFilletFeatureData2;
                    Need(def!=null && Near(def.DefaultRadius*1000,op.Size,1e-6), "fillet radius mismatch");
                } else {
                    var def=feature.GetDefinition() as IChamferFeatureData2;
                    Need(def!=null && Near(def.GetEdgeChamferDistance(1)*1000,op.Size,1e-6),
                         "chamfer size mismatch");
                }
                row.DimensionNames=dimensions.ToArray();
                return row;
            }
            internal Reading[] Run(Op[] steps) {
                Need(steps.Length>0 && steps[0].Kind=="add", "empty or invalid recipe");
                Blank();
                var rows=new List<Reading>();
                foreach (var op in steps) {
                    try {
                        Active();
                        string support=null;
                        int? definition=null;
                        var feature=op.Axis>=0 ? Extrude(op,out support,out definition) : Finish(op);
                        Name(feature,op.Name);
                        int id=feature.GetID();
                        Rebuild();
                        var row=Inspect(op,id,support,definition);
                        int previous=rows.Count-1;
                        double target=op.Volume-(previous<0 ? 0 : steps[previous].Volume);
                        row.ChangeMm3=row.VolumeMm3-(previous<0 ? 0 : rows[previous].VolumeMm3);
                        // A small missed cut can lie inside whole-body volume tolerance.
                        Need(target*row.ChangeMm3>0 &&
                            Near(row.ChangeMm3,target,Math.Max(1e-5,Math.Abs(target)*1e-6)),
                            "material change mismatch");
                        rows.Add(row);
                    } catch (Exception ex) {
                        throw new InvalidOperationException(op.Id+" ("+op.Kind+"): "+ex.Message,ex);
                    }
                }
                // Catch regressions in older features after the last rebuild.
                for (int i=0;i<steps.Length;i++) {
                    var op=steps[i];
                    Need(Named(op.Name).GetID()==rows[i].FeatureId, "lost feature "+op.Name);
                    if (op.Axis>=0) {
                        Named(op.Profile);
                        if (op.Offset!=0) Named(op.Datum);
                    }
                }
                Active();
                return rows.ToArray();
            }
        }

        /// <summary>
        /// The external guard must throw on loss of session ownership. The caller
        /// owns recovery of a partially constructed document on any exception.
        /// </summary>
        public static Reading[] Build(ISldWorks app, IModelDoc2 blank, Action guard, bool defineSketches=false) {
            return new Worker(app,blank,guard,defineSketches).Run(Recipe());
        }
    }
}
