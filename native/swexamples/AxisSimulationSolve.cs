#if SIMULATION
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.cosworks;
using SolidWorks.Interop.sldworks;
using Map = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    // Fixed benchmark, executed only on the isolated worker's own active part.
    internal static class SimulationSolve {
        const int Static=(int)swsAnalysisStudyType_e.swsAnalysisStudyTypeStatic,
            Frequency=(int)swsAnalysisStudyType_e.swsAnalysisStudyTypeFrequency,
            Buckling=(int)swsAnalysisStudyType_e.swsAnalysisStudyTypeBuckling;
        const int Mm=(int)swsLinearUnit_e.swsLinearUnitMillimeters,
            Newton=(int)swsForceUnit_e.swsForceUnitNOrNm,
            MPa=(int)swsStrengthUnit_e.swsStrengthUnitNewtonPerSquareMillimeter,
            SI=(int)swsUnitSystem_e.swsUnitSystemSI;
        const int Modes=3;
        const double ElementSize=4, Tolerance=.2;
        static bool Close(double a,double b) { return Math.Abs(a-b)<=1e-7*Math.Max(Math.Abs(b),1); }
        static string F(double n) { return n.ToString("R",CultureInfo.InvariantCulture); }
        static object[] Entity(IFace2 face) { return new object[]{new DispatchWrapper(face)}; }

        static bool OnFace(IFace2 face,int axis,double normal,double atMm,double areaMm2) {
            if(face==null || !((ISurface)face.GetSurface()).IsPlane()) return false;
            var plane=(double[])((ISurface)face.GetSurface()).PlaneParams;
            return Close(((double[])face.Normal)[axis],normal) && Close(plane[3+axis]*1000,atMm)
                && Close(face.GetArea()*1e6,areaMm2);
        }

        static IFace2[] Ends(IModelDoc2 model) {
            var solids=(object[])((IPartDoc)model).GetBodies2(0,false);
            Job.Need(solids!=null && solids.Length==1,"expected one cantilever solid");
            var body=(IBody2)solids[0];
            var faces=((object[])body.GetFaces()).Cast<IFace2>().ToArray();
            Job.Need(faces.Length==6 && Close(((double[])body.GetMassProperties(1))[3]*1e9,60000),"unexpected cantilever geometry");
            double[] low={-10,-5,0}, high={10,5,300}, area={3000,6000,200};
            for(int axis=0;axis<3;++axis) {
                Job.Need(faces.Count(f=>OnFace(f,axis,-1,low[axis],area[axis]))==1
                    && faces.Count(f=>OnFace(f,axis,1,high[axis],area[axis]))==1,"cantilever datum "+axis);
            }
            return new[]{faces.Single(f=>OnFace(f,2,-1,0,200)), faces.Single(f=>OnFace(f,2,1,300,200)),
                faces.Single(f=>OnFace(f,1,1,5,6000))};
        }

        internal static void Run(ICosmosWorks cw,IModelDoc2 model,string output,Action<string,object> trace) {
            Job.Regular(output,true);
            Job.Need(cw!=null && model!=null && File.Exists(model.GetPathName()),"expected saved simulation part");
            Ends(model);
            var doc=cw.ActiveDoc;
            Job.Need(doc!=null && doc.StudyManager!=null,"Simulation document unavailable");
            var manager=doc.StudyManager;
            Job.Need(manager.StudyCount==0,"expected new simulation document");
            var failures=new List<string>();
            Action<string,object> checkedTrace=delegate(string stage,object data) {
                try { trace(stage,data); }
                catch(InvalidDataException e) { throw new InvalidOperationException("worker guard or trace failed",e); }
            };
            foreach(int kind in new[]{Static,Frequency,Buckling}) {
                var run=new StudyRun(kind,output,checkedTrace);
                try {
                    run.Solve(manager,model);
                } catch(Exception e) {
                    run.Finish(e);
                    // Only a diagnosed study failure allows the next independent job.
                    // In particular, do not continue driving COM after a transport error.
                    if(!(e is InvalidDataException)) throw;
                    failures.Add(run.Name+" "+e.Message);
                    continue;
                }
                run.Finish(null);
            }
            Job.Need(failures.Count==0,"incomplete Simulation studies: "+String.Join(", ",failures));
            Job.Need(manager.StudyCount==3,"unexpected final study count");
        }

        sealed class StudyRun {
            readonly int kind;
            readonly string folder;
            readonly Action<string,object> trace;
            readonly Map record=new Map();
            readonly Map codes=new Map();
            internal readonly string Name;
            internal StudyRun(int type,string output,Action<string,object> report) {
                kind=type; folder=output; trace=report;
                Name=type==Static?"static":type==Frequency?"frequency":"buckling";
                record["study"]=Name;
                record["analysis_type"]=kind;
                record["api_codes"]=codes;
            }
            void Log(string step,object data) {
                record[step]=data;
                trace("simulation_"+step,new {study=Name,data});
            }
            void Check(string api,int code,Type errors) {
                codes[api]=code;
                if(code!=0) {
                    Log("api_error",new {api,code,meaning=Enum.GetName(errors,code)});
                    throw new InvalidDataException(api+" "+code+" "+Enum.GetName(errors,code));
                }
            }
            internal void Finish(Exception error) {
                record["status"]=error==null?"PASS":"ERROR";
                if(error!=null) record["error"]=error.GetType().Name+" "+error.Message;
                using(var f=new FileStream(Path.Combine(folder,Name+".json"),FileMode.CreateNew,FileAccess.Write))
                using(var writer=new StreamWriter(f,Job.Utf8)) writer.WriteLine(Job.Json(record));
                trace("simulation_study_end",new {study=Name,status=record["status"]});
            }
            internal void Solve(ICWStudyManager manager,IModelDoc2 model) {
                int err;
                string label="MR_"+Name;
                string db=Path.Combine(folder,Name+"-db");
                Job.Need(!Directory.Exists(db),"database folder already exists");
                Directory.CreateDirectory(db);
                Job.Regular(db,true);
                int index=manager.StudyCount;
                Log("begin",new {label,index});
                var study=manager.CreateNewStudy3(label,kind,0,out err);
                Check("CreateNewStudy3",err,typeof(swsStudyError_e));
                Job.Need(study!=null && manager.StudyCount==index+1,"study creation failed");
                if(manager.ActiveStudy!=index) manager.ActiveStudy=index;
                Job.Need(manager.ActiveStudy==index && manager.GetStudy(index).Name==label &&
                    study.Name==label && study.AnalysisType==kind,"study identity mismatch");
                Configure(study,db);
                Material(study);
                IFace2[] faces=Ends(model);
                Loads(study.LoadsAndRestraintsManager,faces);
                Mesh(study);
                Log("run",new {name=study.Name,active=manager.ActiveStudy});
                err=study.RunAnalysis();
                Log("solver",new {code=err,meaning=Enum.GetName(typeof(swsRunAnalysisError_e),err)});
                Check("RunAnalysis",err,typeof(swsRunAnalysisError_e));
                var result=study.Results;
                Job.Need(result!=null && manager.ActiveStudy==index,"no results for active study");
                var mesh=study.Mesh;
                if(kind==Static) StaticResults(result,faces[0],mesh.NodeCount);
                else Spectrum(result);
                var nodes=Coordinates(mesh);
                for(int i=1;i<=(kind==Static?1:Modes);++i) Shape(result,nodes,i);
            }

            void Configure(ICWStudy s,string db) {
                string path;
                int solver;
                bool email,soft;
                if(kind==Static) {
                    var opt=s.StaticStudyOptions;
                    Job.Need(opt!=null,"no static options");
                    opt.ResultFolder=db;
                    opt.EMail2=false;
                    opt.LargeDisplacement2=false;
                    opt.UseInertialRelief2=false;
                    opt.UseSoftSpring2=false;
                    opt.AdaptiveMethodType=(int)swsSimAdaptiveMethodType_e.swsNoneMethod;
                    path=opt.ResultFolder; solver=opt.SolverType; email=opt.EMail2; soft=opt.UseSoftSpring2;
                    Job.Need(!opt.LargeDisplacement2 && !opt.UseInertialRelief2 && opt.AdaptiveMethodType==0,
                        "expected linear static study");
                } else if(kind==Frequency) {
                    var opt=s.FrequencyStudyOptions;
                    Job.Need(opt!=null,"no frequency options");
                    opt.ResultFolder=db;
                    opt.EMail2=false;
                    opt.UseSoftSpring2=false;
                    opt.Options=(int)swsFrequencyStudyOption_e.swsFrequencyStudyOptionNumberFrequencies;
                    opt.UseLowerBoundFrequency2=false;
                    opt.NoOfFrequencies=Modes;
                    path=opt.ResultFolder; solver=opt.SolverType; email=opt.EMail2; soft=opt.UseSoftSpring2;
                    Job.Need(opt.Options==0 && !opt.UseLowerBoundFrequency2 && opt.NoOfFrequencies==Modes,
                        "frequency options mismatch");
                } else {
                    var opt=s.BucklingStudyOptions;
                    Job.Need(opt!=null,"no buckling options");
                    opt.ResultFolder=db;
                    opt.EMail2=false;
                    opt.UseSoftSpring2=false;
                    opt.BucklingModes=Modes;
                    path=opt.ResultFolder; solver=opt.SolverType; email=opt.EMail2; soft=opt.UseSoftSpring2;
                    Job.Need(opt.BucklingModes==Modes,"buckling options mismatch");
                }
                Log("options",new {solver,email,soft,db=Path.GetFileName(db),modes=kind==Static?0:Modes});
                Job.Need(!s.IsSimulationDistributable || !s.OffLoad,"network offload is not permitted");
                Job.Need(!email && !soft && !String.IsNullOrEmpty(path) &&
                    String.Equals(Path.GetFullPath(path).TrimEnd('\\'),Path.GetFullPath(db),StringComparison.OrdinalIgnoreCase),
                    "study output path or options mismatch");
            }

            void Material(ICWStudy study) {
                int err;
                var solids=study.SolidManager;
                Job.Need(solids!=null && solids.ComponentCount==1,"expected one study component");
                var component=solids.GetComponentAt(0,out err);
                Job.Need(err==0 && component!=null && component.SolidBodyCount==1,"study component "+err);
                var body=component.GetSolidBodyAt(0,out err);
                Job.Need(err==0 && body!=null,"study solid "+err);
                var mat=body.GetDefaultMaterial();
                Job.Need(mat!=null,"default solid material unavailable");
                mat.MaterialUnits=SI;
                mat.ModelType=(int)swsMaterialModelType_e.swsMaterialModelTypeLinearElasticIsotropic;
                mat.MaterialName="MR isotropic steel";
                mat.SetPropertyByName2("EX",210e9,false);
                mat.SetPropertyByName2("NUXY",.3,false);
                mat.SetPropertyByName2("GXY",210e9/2.6,false);
                mat.SetPropertyByName2("DENS",7800,false);
                Check("SetSolidBodyMaterial",body.SetSolidBodyMaterial(mat),typeof(swsMaterialErrorWarning_e));
                var applied=body.GetSolidBodyMaterial();
                Job.Need(applied!=null && applied.ModelType==0,"missing isotropic material");
                bool t1,t2,t3,t4;
                double E=applied.GetPropertyByName2(SI,"EX",out t1);
                double nu=applied.GetPropertyByName2(SI,"NUXY",out t2);
                double density=applied.GetPropertyByName2(SI,"DENS",out t3);
                double G=applied.GetPropertyByName2(SI,"GXY",out t4);
                Log("material",new {E_Pa=E,nu,density_kg_m3=density,G_Pa=G});
                Job.Need(!t1 && !t2 && !t3 && !t4 && Close(E,210e9) && Close(nu,.3) && Close(density,7800)
                    && Close(G,210e9/2.6),"material readback mismatch");
            }

            void Loads(ICWLoadsAndRestraintsManager loads,IFace2[] faces) {
                int err;
                Job.Need(loads!=null && loads.Count==0,"expected no preset loads");
                var fix=loads.AddRestraint((int)swsRestraintType_e.swsRestraintTypeFixed,Entity(faces[0]),null,out err);
                Check("AddRestraint",err,typeof(swsRestraintError_e));
                Job.Need(fix!=null && fix.RestraintType==0,"expected fixed end");
                if(kind==Static) {
                    // Positive normal load acts inward on the +Y reference. The bit mask
                    // selects only this component. AddForce3 requires nonzero placeholders.
                    // RefGeom takes the face itself, unlike the DispArray entity wrappers.
                    var force=loads.AddForce3((int)swsForceType_e.swsForceTypeForceOrMoment,
                        (int)swsSelectionType_e.swsSelectionFaceEdgeVertexPoint,2,0,0,0,null,null,
                        false,false,0,0,4,0,new[]{1.0,1.0,100.0},false,false,Entity(faces[1]),
                        faces[2],false,out err);
                    Check("AddForce3",err,typeof(swsForceError_e));
                    Job.Need(force!=null,"no transverse force");
                    force.ForceBeginEdit();
                    force.Unit=Newton;
                    force.SetForceComponentValues2(false,false,true,0,0,100);
                    Check("ForceEndEdit",force.ForceEndEdit(),typeof(swsForceEndEditError_e));
                    bool a,b,c;
                    double u,v,w;
                    force.GetForceComponentValues2(out a,out b,out c,out u,out v,out w);
                    Log("force",new {unit=force.Unit,selected=new[]{a,b,c},components=new[]{u,v,w},
                        type=force.ForceType,nonuniform=force.IncludeNonUniformDistribution2,reference_normal="+Y",expected_global_y_N=-100});
                    Job.Need(force.Unit==Newton && force.ForceType==0 && !force.IncludeNonUniformDistribution2
                        && !a && !b && c && Close(w,100),"transverse force readback mismatch");
                } else if(kind==Buckling) {
                    // Use SI throughout. Some builds return the original display unit
                    // even after accepting Unit=3. Integrate the readback over the end.
                    var p=loads.AddPressure((int)swsPressureType_e.swsPressureTypeNormal,Entity(faces[1]),null,out err);
                    Check("AddPressure",err,typeof(swsPressureError_e));
                    Job.Need(p!=null,"no axial pressure");
                    p.PressureBeginEdit();
                    p.Unit=(int)swsStrengthUnit_e.swsStrengthUnitPascal;
                    p.ReverseDirection2=false;
                    p.Value=5e6;
                    Check("PressureEndEdit",p.PressureEndEdit(),typeof(swsPressureEndEditError_e));
                    double area=faces[1].GetArea();
                    Log("pressure",new {unit=p.Unit,value=p.Value,reversed=p.ReverseDirection2,type=p.PressureType,
                        nonuniform=p.IncludeNonUniformDistribution2,area_mm2=area*1e6,compression_N=area*p.Value});
                    Job.Need(p.Unit==(int)swsStrengthUnit_e.swsStrengthUnitPascal
                        && p.PressureType==0 && !p.IncludeNonUniformDistribution2 && !p.ReverseDirection2
                        && Close(p.Value,5e6) && Close(area*p.Value,1000),"axial pressure readback mismatch");
                }
                int count=loads.Count;
                Job.Need(count==(kind==Frequency?1:2),"unexpected number of boundary conditions");
                int fixedEnds=0;
                for(int i=0;i<count;++i) {
                    var bc=loads.GetLoadsAndRestraints(i,out err);
                    Check("GetLoadsAndRestraints"+i,err,typeof(swsLoadsAndRestraintsError_e));
                    if(bc!=null) Log("condition_"+i,new {type=bc.Type,state=bc.State,entities=bc.EntityCount});
                    // The 2023 interop enum reverses the numeric values in the
                    // shipped API Help (swsSuppressionState_e: 0 = unsuppressed).
                    // Also check restraint location, nodal fixity and static reactions.
                    // A directional force carries a second selection for the direction.
                    bool directional=kind==Static && bc!=null && bc.Type==(int)swsLoadsAndRestraintsType_e.swsLoadsAndRestraintsTypeForce;
                    Job.Need(bc!=null && bc.EntityCount==(directional?2:1) && bc.State==0,
                        "inactive boundary condition or incorrect face count");
                    int selection;
                    var face=bc.GetEntityAt(0,out selection) as IFace2;
                    Log("entity_"+i,new {selection,is_face=face!=null,
                        normal=face==null?null:(double[])face.Normal,area_mm2=face==null?0:face.GetArea()*1e6});
                    if(directional) {
                        int otherType;
                        var second=bc.GetReferenceGeometry(out otherType) as IFace2;
                        Log("direction_selection",new {otherType,is_face=second!=null,
                            normal=second==null?null:(double[])second.Normal,area_mm2=second==null?0:second.GetArea()*1e6});
                        if(OnFace(face,1,1,5,6000)){var swap=face;face=second;second=swap;}
                        Job.Need(otherType==2 && OnFace(second,1,1,5,6000),"unexpected reference face");
                    }
                    if(bc.Type==(int)swsLoadsAndRestraintsType_e.swsLoadsAndRestraintsTypeRestraint) {
                        Job.Need(OnFace(face,2,-1,0,200),"wrong fixed face");
                        ++fixedEnds;
                    } else {
                        Job.Need(OnFace(face,2,1,300,200) && bc.Type==(kind==Static?
                            (int)swsLoadsAndRestraintsType_e.swsLoadsAndRestraintsTypeForce:
                            (int)swsLoadsAndRestraintsType_e.swsLoadsAndRestraintsTypePressure),"wrong loaded face");
                    }
                }
                Job.Need(fixedEnds==1,"missing or duplicate fixture");
                Log("boundary",new {count,fixed_z_mm=0,load_N=new[]{0,kind==Static?-100:0,kind==Buckling?-1000:0}});
            }

            void Mesh(ICWStudy study) {
                var mesh=study.Mesh;
                Job.Need(mesh!=null,"no mesh manager");
                mesh.MesherType=(int)swsMesherType_e.swsMesherTypeStandard;
                mesh.Quality=(int)swsMeshQuality_e.swsMeshQualityHigh;
                mesh.AutomaticLooping2=false;
                mesh.Unit=Mm;
                Check("CreateMesh",study.CreateMesh(Mm,ElementSize,Tolerance),typeof(swsStudyMeshError_e));
                mesh=study.Mesh;
                Log("mesh",new {nodes=mesh.NodeCount,elements=mesh.ElementCount,state=mesh.MeshState,
                    quality=mesh.Quality,mesher=mesh.MesherType,unit=mesh.Unit,size=mesh.ElementSize,
                    failed=mesh.IsMeshFailed2,tolerance=mesh.Tolerance,requested_size_mm=ElementSize,
                    requested_tolerance_mm=Tolerance});
                Job.Need(!mesh.IsMeshFailed2 && mesh.NodeCount>0 && mesh.ElementCount>0 &&
                    mesh.MeshState==(int)swsMeshState_e.swsMeshStateExistsAndCurrent &&
                    mesh.Quality==(int)swsMeshQuality_e.swsMeshQualityHigh,"invalid mesh");
            }

            static double[] Values(object raw,string api) {
                var array=raw as Array;
                Job.Need(array!=null && array.Length>0 && array.Rank==1,"no valid array from "+api);
                var values=new double[array.Length];
                int i=0;
                foreach(object item in array) {
                    double value;
                    if(item is string) {
                        Job.Need(Double.TryParse((string)item,NumberStyles.Float,CultureInfo.InvariantCulture,out value)
                            && Job.Finite(value),"invalid numeric string from "+api);
                        values[i++]=value;
                        continue;
                    }
                    Job.Need(item is double || item is float || item is int || item is short ||
                        item is long || item is decimal,"invalid result type from "+api+" at "+i);
                    value=Convert.ToDouble(item,CultureInfo.InvariantCulture);
                    Job.Need(Job.Finite(value),"non-finite result from "+api);
                    values[i++]=value;
                }
                return values;
            }
            double[] Result(string api,object raw,int error) {
                Check(api,error,typeof(swsResultsError_e));
                var data=Values(raw,api);
                trace("simulation_array",new {study=Name,api,count=data.Length,head=data.Take(12).ToArray()});
                return data;
            }

            void StaticResults(ICWResults result,IFace2 root,int nodeCount) {
                int err;
                var vm=Result("von",result.GetMinMaxStress((int)swsStressComponent_e.swsStressComponentVON,
                    0,1,null,MPa,out err),err);
                var uy=Result("uy",result.GetMinMaxDisplacement((int)swsDisplacementComponent_e.swsDisplacementComponentUY,
                    1,null,Mm,out err),err);
                var ur=Result("ures",result.GetMinMaxDisplacement((int)swsDisplacementComponent_e.swsDisplacementComponentURES,
                    1,null,Mm,out err),err);
                Job.Need(vm.Length==4 && uy.Length==4 && ur.Length==4,"invalid min/max result arrays");
                Log("extrema",new {von_MPa=vm,uy_mm=uy,ures_mm=ur});
                var tensor=Result("stress_field",result.GetStress(0,1,null,MPa,out err),err);
                Job.Need(tensor.Length==12*nodeCount,"unexpected stress layout");
                double maxVon=0;
                var ids=new HashSet<int>();
                for(int k=0;k<tensor.Length;k+=12) {
                    Job.Need(ids.Add(Node(tensor[k])) && tensor[k+10]>=0,"unexpected stress node or invariant");
                    maxVon=Math.Max(maxVon,tensor[k+10]);
                }
                Job.Need(Math.Abs(maxVon-vm[3])<.001,"stress field maximum disagrees with API");
                Log("nodal_stress",new{nodes=nodeCount,stride=12,sigma_z_offset=3,von_offset=10,units="MPa",maxVon});
                using(var f=new FileStream(Path.Combine(folder,"stress-field.json"),FileMode.CreateNew,FileAccess.Write))
                using(var writer=new StreamWriter(f,Job.Utf8))writer.WriteLine(Job.Json(tensor));
                object all,each;
                result.GetReactionForcesAndMomentsWithSelections(1,null,Newton,Entity(root),out all,out each,out err);
                var reactions=Result("reaction",all,err);
                Log("reaction_N_Nm",reactions);
                Job.Need(reactions.Length==16 && Math.Abs(reactions[8])<.2 && Math.Abs(reactions[9]-100)<.2 &&
                    Math.Abs(reactions[10])<.2 && Math.Abs(reactions[1]-100)<.2,"static load or reaction direction");
                Job.Need(vm[1]>=0 && vm[3]>vm[1] && uy[1]<0 && Math.Abs(uy[3])<.01 && ur[3]>0 &&
                    Math.Abs(ur[3]+uy[1])<.01*ur[3],"invalid stress or displacement direction");
            }

            void Spectrum(ICWResults result) {
                int err;
                bool freq=kind==Frequency;
                double[] raw=freq?Result("GetResonantFrequencies",result.GetResonantFrequencies(out err),err):
                    Result("GetBucklingLoadFactors",result.GetBucklingLoadFactors(out err),err);
                Log("spectrum_raw",raw);
                int stride=raw.Length/Modes;
                Job.Need(raw.Length==Modes*stride && (freq ? stride==4 : stride==1 || stride==2),
                    "unrecognized spectrum layout");
                var values=new double[Modes];
                for(int i=0;i<Modes;++i) {
                    int p=stride*i;
                    if(stride!=1) Job.Need(raw[p]==i+1,"mode index mismatch");
                    double v=raw[p+(freq?2:stride-1)];
                    if(freq) Job.Need(Math.Abs(raw[p+1]-2*Math.PI*v)<.001*v && Math.Abs(raw[p+3]*v-1)<.001,
                        "frequency and period mismatch");
                    Job.Need(v>0 && (i==0 || v>=values[i-1]),"invalid mode order or sign");
                    values[i]=v;
                }
                Log(freq?"frequency_Hz":"buckling_factor",values);
                if(!freq) Log("critical_load_N",values.Select(v=>v*1000).ToArray());
            }

            static int Node(double id) {
                Job.Need(id>0 && id<=Int32.MaxValue && id==Math.Truncate(id),"invalid node identifier");
                return (int)id;
            }
            // The API does not specify GetNodes coordinate units. Determine the scale
            // from all six known sldprt limits, rejecting a mismatch on any axis.
            Dictionary<int,double[]> Coordinates(ICWMesh mesh) {
                int count=mesh.NodeCount;
                var data=Values(mesh.GetNodes(),"GetNodes");
                trace("simulation_nodes",new {study=Name,count,length=data.Length,head=data.Take(12).ToArray()});
                Job.Need(count>0 && data.Length==count*4,"unexpected mesh node layout");
                var nodes=new Dictionary<int,double[]>();
                for(int i=0;i<data.Length;i+=4) {
                    int id=Node(data[i]);
                    Job.Need(!nodes.ContainsKey(id),"duplicate mesh node");
                    nodes.Add(id,new[]{data[i+1],data[i+2],data[i+3]});
                }
                double scale=0;
                double[] lo={-10,-5,0},hi={10,5,300};
                foreach(double candidate in new[]{1.0,1000.0}) {
                    bool match=true;
                    for(int a=0;a<3;++a)
                        match &= Math.Abs(nodes.Values.Min(x=>x[a])*candidate-lo[a])<.001 &&
                            Math.Abs(nodes.Values.Max(x=>x[a])*candidate-hi[a])<.001;
                    if(match) scale=candidate;
                }
                Job.Need(scale>0,"mesh bounds mismatch");
                foreach(var x in nodes.Values) for(int a=0;a<3;++a) x[a]*=scale;
                Log("coordinate_scale_to_mm",scale);
                return nodes;
            }

            void Shape(ICWResults result,Dictionary<int,double[]> nodes,int step) {
                int err;
                var data=Result("GetTranslationalDisplacement"+step,
                    result.GetTranslationalDisplacement(step,null,Mm,out err),err);
                int stride=data.Length/nodes.Count;
                Job.Need((stride==4 || stride==5) && nodes.Count*stride==data.Length,"unexpected displacement layout");
                string file=Name+"-"+step+".csv";
                var seen=new HashSet<int>();
                double peak=0,rootPeak=0,tipY=0;
                int tips=0,roots=0;
                using(var f=new FileStream(Path.Combine(folder,file),FileMode.CreateNew,FileAccess.Write))
                using(var writer=new StreamWriter(f,Job.Utf8)) {
                    writer.WriteLine("node,x_mm,y_mm,z_mm,"+(kind==Static?"ux_mm,uy_mm,uz_mm":"ux_relative,uy_relative,uz_relative"));
                    for(int i=0;i<data.Length;i+=stride) {
                        int id=Node(data[i]);
                        Job.Need(nodes.ContainsKey(id) && seen.Add(id),"inconsistent nodal field");
                        var x=nodes[id];
                        double u=data[i+1],v=data[i+2],w=data[i+3];
                        double magnitude=Math.Sqrt(u*u+v*v+w*w);
                        Job.Need(Job.Finite(magnitude),"invalid displacement");
                        if(stride==5) Job.Need(Math.Abs(magnitude-data[i+4])<=1e-5*Math.Max(magnitude,1e-10),
                            "inconsistent resultant displacement");
                        peak=Math.Max(peak,magnitude);
                        if(Math.Abs(x[2])<.0001) { rootPeak=Math.Max(rootPeak,magnitude); ++roots; }
                        if(Math.Abs(x[2]-300)<.0001) { tipY+=v; ++tips; }
                        writer.WriteLine(String.Join(",",new[]{F(id),F(x[0]),F(x[1]),F(x[2]),F(u),F(v),F(w)}));
                    }
                }
                Log("clamp_"+step,new {roots,tips,peak,rootPeak});
                Job.Need(roots>=4 && tips>=4 && peak>0 && rootPeak<=peak*1e-5,"invalid clamped shape");
                if(kind==Static) Job.Need(tipY/tips<0,"tip displacement sign mismatch");
                Log("field_"+step,new {file,peak,rootPeak,tip_mean_y=tipY/tips,tip_nodes=tips,
                    unit=kind==Static?"mm":"relative",nodes=seen.Count});
            }
        }
    }
}
#endif
