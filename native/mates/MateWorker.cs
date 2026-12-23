using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {

    internal static class MateWorker {
        static void CheckFile(string path,string digest){
            Job.Regular(path,false);
            Job.Need(new FileInfo(path).Length>0 && Job.Sha(path)==digest,"file changed: "+Path.GetFileName(path));
        }
        static void Copy(string path,string dest,string digest){
            CheckFile(path,digest);
            File.Copy(path,dest,false);
            CheckFile(dest,digest);
        }
        static void VerifySet(string folder,Dictionary<string,string> set){
            Job.Regular(folder,true);
            Job.Need(new HashSet<string>(Directory.GetFileSystemEntries(folder).Select(Path.GetFileName)).SetEquals(set.Keys),
                "model directory contains missing or unexpected files");
            foreach(var row in set)CheckFile(Path.Combine(folder,row.Key),row.Value);
        }
        static string Plate(ISldWorks app,Process owner,Action guard,string blank,string folder,Job plate){
            string def=Job.Json(new{schema=1,operation="part",part=new{name=plate.Name,width_mm=plate.Width,height_mm=plate.Height,
                thickness_mm=plate.Depth,holes=plate.Holes.Select(h=>new{x_mm=h[0],y_mm=h[1],diameter_mm=h[2]*2}).ToArray()}});
            if(plate.Disk || plate.Cam!=null){
                var data=(Dictionary<string,object>)StrictJson.Parse(def);
                var profile=(Dictionary<string,object>)data["part"];
                profile.Add("profile",plate.Disk?"disk":"radial_cam");
                if(plate.Cam!=null){
                    profile.Add("pitch_mm",plate.Cam.Pitch);
                    profile.Add("roller_radius_mm",plate.Cam.Roller);
                }
                def=Job.Json(data);
            }
            string input=Path.Combine(folder,"spec-"+plate.Name),output=Path.Combine(folder,"part-"+plate.Name);
            SwWorker.Fresh(input);
            string path=Path.Combine(input,"job.json");
            SwWorker.NewFile(path,def);
            SwWorker.Execute(app,owner,guard,path,Job.Sha(path),blank,output);
            return Path.Combine(output,plate.Name+".SLDPRT");
        }
        internal static string Execute(ISldWorks app,Process owner,Action guard,string jobPath,string approved,
            string template,string partTemplate,string output){
            var r=Recipe.Load(jobPath);
            Job.Need(r.Hash==approved,"mate job changed");
            string dest=SwWorker.Destination(output,r.Source);
            SwWorker.Fresh(dest);
            string source=Path.Combine(dest,"model"),relocated=Path.Combine(dest,"relocated");
            var records=new List<string>();
            Action<string,object> record=(id,value)=>{
                SwWorker.NewFile(Path.Combine(dest,id+".json"),Job.Json(value));records.Add(id+".json");
            };
            string stage="stage files";
            SwAssembly port=null;
            AssemblyRun run=null;
            try{
                guard();
                SwWorker.Fresh(source);
                string entry=r.Name+".SLDASM";
                var files=new Dictionary<string,string>();
                foreach(string file in r.Files){
                    string sha,path;
                    if(r.Editing){sha=r.EditFiles[file];path=Path.Combine(r.Source,"model",file);}
                    else if(r.Imports.TryGetValue(file,out sha))path=Path.Combine(r.Source,"model",file);
                    else{
                        stage="generate "+file;
                        path=Plate(app,owner,guard,partTemplate,dest,r.Plates[file]);sha=Job.Sha(path);
                    }
                    Copy(path,Path.Combine(source,file),sha);files.Add(file,sha);
                }
                if(r.Editing){
                    Copy(Path.Combine(r.Source,"model",entry),Path.Combine(source,entry),r.EditFiles[entry]);
                    VerifySet(source,r.EditFiles);
                }else VerifySet(source,files);
                stage="assembly";
                port=new SwAssembly(app,guard,template,r);
                run=new AssemblyRun(r,port,record);
                int hits=run.Execute(source,relocated,delegate {
                    string saved=Path.Combine(source,entry);
                    Job.Regular(saved,false);
                    files.Add(entry,Job.Sha(saved));
                    Job.Need(!r.Editing||files[entry]!=r.EditFiles[entry],"assembly file did not change");
                    VerifySet(source,files);
                    SwWorker.Fresh(relocated);
                    foreach(var row in files)Copy(Path.Combine(source,row.Key),Path.Combine(relocated,row.Key),row.Value);
                    VerifySet(relocated,files);
                    // Retire the just-created save location before reopening. Otherwise
                    // SW may silently load parts via absolute paths in the first assembly.
                    string archive=Path.Combine(dest,"package");
                    Job.Need(Job.Local(source)==Path.Combine(Job.Local(dest),"model") &&
                        Job.Local(archive)==Path.Combine(Job.Local(dest),"package") &&
                        !Directory.Exists(archive) && !File.Exists(archive),"invalid package destination");
                    Job.Regular(source,true);
                    Directory.Move(source,archive);
                    source=archive;
                    VerifySet(source,files);
                });
                stage="verify closed files";run=null;guard();
                Job.Need(app.GetDocumentCount()==0 && app.ActiveDoc==null && !app.CommandInProgress,"session not empty");
                VerifySet(source,files);
                if(r.Operation=="assemble")VerifySet(relocated,files);
                Job.Need(Recipe.Load(jobPath).Hash==approved,"source changed during execution");
                string result=Job.Json(new{schema=1,operation=r.Operation,status=hits==0?"COMPONENT_FINISHED":"INTERFERENCE",
                    job_sha256=approved,records,files,open_warnings=port.OpenWarnings,instantaneous_dof=r.Mobility,documents_remaining=0,assembly=r.Operation=="assemble"?entry:null,
                    initial_interferences=r.Operation=="assemble"?(int?)hits:null,relocated_reopen=r.Operation=="assemble",
                    client_drag_verified=false,engineering_release=false,exit="UNVERIFIED"});
                SwWorker.NewFile(Path.Combine(dest,"result.json"),result);
                return result;
            }catch(Exception ex){
                record("failure",new{schema=1,status="ERROR",job_sha256=approved,stage=run==null?stage:run.Stage,
                    open_warnings=port==null?null:port.OpenWarnings,error=ex.Message,trace=ex.StackTrace,hresult=ex.HResult,exception_type=ex.GetType().Name,completed=records.ToArray(),
                    client_drag_verified=false,engineering_release=false});
                throw;
            }
        }
    }
}
