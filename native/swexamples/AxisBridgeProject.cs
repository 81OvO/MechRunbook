using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        Dictionary<string,string> BridgeRevise(string prior){
            BridgePart(BridgePlate);
            BridgeMeasure(Open(BridgePlate),BridgePlate,"initial",bridge.Initial);
            CloseOwned();VerifyBytes();
            BridgeNewSheet(false);
            BridgeInspectDrawing(BridgeSheet,"initial",bridge.Initial,true);
            guard();
            Need(sw.GetDocumentCount()==0 && !Directory.Exists(prior) && !File.Exists(prior),"fresh history required");
            var original=Manifest(dir,BridgeOriginal);
            Directory.CreateDirectory(prior);Job.Regular(prior,true);
            foreach(var f in BridgeOriginal){
                string archive=Path.Combine(prior,f);
                if(f=="Bridge.pdf"){
                    File.Move(At(f),archive);artifacts.Remove(f);
                }else File.Copy(At(f),archive,false);
                Job.Regular(archive,false);
                Need(Job.Sha(archive)==original[f],"initial issue changed "+f);
            }
            VerifyBytes();
            BridgeEdit();
            BridgeUpdateSheet();
            BridgeInspectDrawing(BridgeSheet,"saved",bridge.T,true);
            Need(BridgeOriginal.All(k=>original[k]!=artifacts[k]),"unchanged plate, drawing or PDF");
            return original;
        }
        void BridgeExercise(string phase){
            VerifyBytes();
            foreach(var file in BridgeParts){
                BridgeMeasure(Open(file),file,phase,bridge.T);
                CloseOwned();VerifyBytes();
            }
            foreach(bool dry in bridge.Bolted?new[]{false,true}:new[]{false}){
                string label=phase+(dry?"-empty":"");
                var local=BridgeLocalSnapshot(label);
                var d=Open(dry?BridgeDry:BridgeTop);
                BridgeSnapshot(d,label,local,dry);
                BridgeInterference(d,label,"start");
                BridgeDrag(d,label,-1,dry);
                BridgeDrag(d,label,1,dry);
                CloseOwned();VerifyBytes();
            }
        }
        internal bool BridgeChecksPassed {get{return bridgeIssues.Count==0;}}
        internal void RunBridge(string source){
            var input=Manifest(source,new[]{BridgeSpec});
            string spec=Path.Combine(source,BridgeSpec);
            Need(new FileInfo(spec).Length<=8192,"bridge parameter file too large");
            bridge=new BridgeDesign(File.ReadAllText(spec,Job.Utf8));
            Need(Job.Sha(spec)==input[BridgeSpec],"bridge specification changed");
            AxisDirectory();
            string root=Path.GetDirectoryName(dir),prior=Path.Combine(root,"prior"),copy=Path.Combine(root,"relocated");
            var previous=BridgeRevise(prior);
            foreach(var file in BridgeParts.Skip(1))BridgePart(file);
            BridgeAssembly();
            BridgeNewSheet(true);
            BridgeInspectDrawing(BridgeDrawing,"saved",bridge.T,true);
            BridgeExercise("saved");
            var original=Manifest(dir,BridgeOutput);
            var other=new ExampleModels(sw,guard,cleanup,trace,copy,templates);
            other.bridge=bridge;
            other.bridgeAnchors=bridgeAnchors;
            try{
                other.AxisDirectory();
                foreach(var file in BridgeOutput)other.TakeCopy(dir,file,original[file]);
                // Empty the document scope between both drawings and all models.
                // An already open component could mask a stale path.
                other.BridgeInspectDrawing(BridgeSheet,"relocated",bridge.T,false);
                other.BridgeInspectDrawing(BridgeDrawing,"relocated",bridge.T,false);
                other.BridgeExercise("relocated");
                bridgeEvents.AddRange(other.bridgeEvents);
                bridgeIssues.AddRange(other.bridgeIssues);
            }finally{other.CloseOwned();}
            VerifyBytes();other.VerifyBytes();
            var relocated=Manifest(copy,BridgeOutput);
            Need(original.All(p=>p.Value==artifacts[p.Key] && p.Value==relocated[p.Key]) &&
                Manifest(prior,BridgeOriginal).All(p=>p.Value==previous[p.Key]) &&
                Manifest(source,new[]{BridgeSpec})[BridgeSpec]==input[BridgeSpec],"input or sealed fixture changed");
            Results.Add("bridge",new{input,previous,revision=bridge.Revision,records=bridgeEvents,
                relocated,issues=bridgeIssues});
            Results.Add("sha256",artifacts);
        }
    }
}
