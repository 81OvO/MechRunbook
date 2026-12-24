#if SIMULATION
using System;
using System.Diagnostics;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.cosworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string SampleBeam="Cantilever.SLDPRT";
        static Dictionary<string,string> AnalysisFiles(string folder) {
            var files=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            Job.Regular(folder,true);
            foreach(string p in Directory.GetFiles(folder)) {
                Job.Regular(p,false);
                files.Add(Path.GetFileName(p),Job.Sha(p));
            }
            foreach(string sub in Directory.GetDirectories(folder))
                foreach(var item in AnalysisFiles(sub))files.Add(Path.GetFileName(sub)+"/"+item.Key,item.Value);
            return files;
        }
        void BeamGeometry(IModelDoc2 d) {
            Active(d);
            var body=Body(d);
            var extents=Enumerable.Range(0,3).Select(i=>AxisSpan(body,i)).ToArray();
            var v=((double[])body.GetMassProperties(1))[3]*1e9;
            trace("beam_check",new{dimensions_mm=extents,volume_mm3=v,faces=body.GetFaceCount()});
            Need(body.GetFaceCount()==6 && Near(v,60000,.001) && Near(extents[0],20) &&
                 Near(extents[1],10) && Near(extents[2],300),"unexpected cantilever");
        }
        ICosmosWorks SimulationApi(Process child,string app) {
            guard();
            string path=Path.Combine(Path.GetDirectoryName(app),@"Simulation\cosworks.dll");
            Job.Regular(path,false);
            string hash=Job.Sha(path);
            Func<string> loaded=delegate{
                child.Refresh();
                return child.Modules.Cast<ProcessModule>().Where(x=>Eq(x.ModuleName,"cosworks.dll"))
                    .Select(x=>x.FileName).SingleOrDefault();
            };
            bool prior=loaded()!=null;
            trace("simulation_load_request",new{path,hash,prior});
            int code=prior?2:sw.LoadAddIn(path);
            guard();
            var module=loaded();
            trace("simulation_load",new{code,module});
            Need((code==0||code==2) && Eq(module,path) && Job.Sha(path)==hash,
                "Simulation LoadAddIn returned "+code+" or unexpected module");
            var com=sw.GetAddInObject("SldWorks.Simulation") as ICwAddincallback;
            Need(com!=null,"Simulation callback unavailable");
            ICosmosWorks cw=com.CosmosWorks;
            Need(cw!=null && !String.IsNullOrWhiteSpace(cw.VersionNumber),"Simulation API unavailable");
            trace("simulation_api",new{version=cw.VersionNumber});
            return cw;
        }
        internal void RunSimulation(string mode,Process child,string app) {
            bool solve=mode=="simulation-solve";
            Need(solve || mode=="simulation-probe","unknown Simulation operation");
            AxisDirectory();
            var cw=SimulationApi(child,app);
            var d=Create(1);
            Sketch(d,"MR_Cantilever",s=>Polygon(s,-10,-5,10,-5,10,5,-10,5),300);
            Rebuild(d);BeamGeometry(d);d.ShowNamedView2("",7);
            Save(d,SampleBeam);
            Active(d,true);
            Need(cw.ActiveDoc!=null && cw.ActiveDoc.StudyManager!=null &&
                 cw.ActiveDoc.StudyManager.StudyCount==0,"Simulation expected new part without studies");
            trace("simulation_ready",new{count=0,solve});
            var outDir=Path.Combine(Path.GetDirectoryName(dir),"analysis");
            if(solve) {
                Need(!Directory.Exists(outDir),"fresh analysis directory required");
                Directory.CreateDirectory(outDir);Job.Regular(outDir,true);
                SimulationSolve.Run(cw,d,outDir,delegate(string stage,object value){guard();trace(stage,value);});
                Active(d,true);
                Need(cw.ActiveDoc.StudyManager.StudyCount==3,"expected three studies");
                d.ClearSelection2(true);
                int e=0,w=0;
                bool ok=d.Save3(1,ref e,ref w);
                trace("save_studies",new{ok,e,w});
                Need(ok && e==0 && w==0 && !d.GetSaveFlag(),"study save failed");
            }
            Seal(SampleBeam);
            d=Open(SampleBeam);BeamGeometry(d);
            int count=cw.ActiveDoc.StudyManager.StudyCount;
            Need(count==(solve?3:0),"study count changed on reopen");
            var result=new{api=cw.VersionNumber,studies=count,solved=solve};
            CloseOwned();VerifyBytes();
            Results.Add("simulation",result);
            Results.Add("sha256",artifacts);
            if(solve)Results.Add("analysis_sha256",AnalysisFiles(outDir));
            trace("simulation_end",result);
        }
    }
}
#endif
