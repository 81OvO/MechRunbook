using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;
using Hashes=System.Collections.Generic.Dictionary<string,string>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        static readonly string[] RetrofitSheets={"BallScrew.SLDDRW","ServoAxis.SLDDRW"};
        static readonly string[] RetrofitPdf={"BallScrew.pdf","ServoAxis.pdf"};
        static Hashes Manifest(string folder,IEnumerable<string> names){
            Need(Job.Local(folder)==folder,"absolute project folder required");
            Job.Regular(folder,true);
            var paths=Directory.GetFileSystemEntries(folder).OrderBy(f=>Path.GetFileName(f),StringComparer.Ordinal).ToArray();
            Need(paths.Select(Path.GetFileName).SequenceEqual(names.OrderBy(f=>f,StringComparer.Ordinal)),"wrong input inventory");
            foreach(var p in paths)Job.Regular(p,false);
            return paths.ToDictionary(p=>Path.GetFileName(p),p=>Job.Sha(p));
        }
        void TakeCopy(string source,string name,string hash){
            var path=Path.Combine(source,name);
            Job.Regular(path,false);Job.Regular(dir,true);
            File.Copy(path,At(name),false);
            Job.Regular(At(name),false);
            Need(Job.Sha(path)==hash && Job.Sha(At(name))==hash,"staging mismatch "+name);
            artifacts.Add(name,hash);
        }
        void Retire(string name,string separate){
            guard();VerifyBytes();
            Need(sw.GetDocumentCount()==0 && (name==AF || name==SM || name==MS),"invalid removal");
            Job.Regular(separate,true);
            string target=Path.Combine(separate,name);
            File.Move(At(name),target);
            Need(Job.Sha(target)==artifacts[name],"quarantine mismatch");
            artifacts.Remove(name);
        }
        // Persist a deliberately incomplete mount in the working copy. A
        // reopened mate-inventory rejection is the only expected failure.
        // Quarantine those rejected bytes; restore from the sealed input.
        void RollbackTest(string source,string quarantine,Connection mount,Connection[] graph){
            var before=new Hashes(artifacts);
            var d=AxisEditableCopy(AF);
            Unmate(d,mount);
            AxisReseal(d,AF);
            string bad=artifacts[AF];
            d=Open(AF);
            bool rejected=false;
            try{AxisMates(d,true);}
            catch(InvalidDataException ex){
                if(ex.Message!="unexpected mate types")throw;
                rejected=true;
                trace("retrofit_rejected",new{file=AF,bad,reason=ex.Message,removed=mount});
            }
            Need(rejected && ReadLinks(d).Length==4,"expected persisted missing-mount rejection");
            CloseOwned();VerifyBytes();
            Retire(AF,quarantine);TakeCopy(source,AF,before[AF]);VerifyBytes();
            Need(before.Count==artifacts.Count && before.All(p=>artifacts[p.Key]==p.Value),"rollback bytes differ");
            d=Open(AX);AxisInventory(d,"restored");
            Need(Job.Json(Links(d))==Job.Json(graph),"rollback mate graph changed");
            ReadConstraints(d,"restored");
            CloseOwned();VerifyBytes();
            var row=new{file=AF,before=before[AF],rejected=bad,restored=artifacts[AF],mates=graph.Length,
                reason="missing_mount",restored_hashes=before};
            trace("retrofit_rollback",row);Results.Add("rollback",row);
        }
        void Migrate(string source,Hashes input,double lead){
            string parent=Path.GetDirectoryName(dir),quarantine=Path.Combine(parent,"removed");
            Need(!Directory.Exists(quarantine),"new quarantine required");
            Directory.CreateDirectory(quarantine);Job.Regular(quarantine,true);
            var imports=new ExampleModels(sw,guard,cleanup,trace,Path.Combine(parent,"neutral"),templates);
            imports.AxisDirectory();
            foreach(var f in new[]{"housing.step","rotor.step"})imports.TakeCopy(source,f,input[f]);
            var before=new Hashes(artifacts);
            var d=Open(AX);
            CheckOriginal(d,lead);
            var graph=Links(d);
            var mount=graph.Single(x=>x.name=="MR_MotorMount");
            var drive=graph.Single(x=>x.name=="MR_InputHub");
            CloseOwned();VerifyBytes();
            RollbackTest(source,quarantine,mount,graph);
            try{
                ConvertMotorPart(imports,DriveHousing,"housing.step",retrofit.HousingVolume,4100,"fixed",new[]{.19,.27,.34});
                ConvertMotorPart(imports,DriveRotor,"rotor.step",retrofit.RotorVolume,7850,"rotary",new[]{.72,.78,.85});
            } finally {
                // The import documents, if any, belong to the neutral input directory.
                if(!created.Any() && sw.GetDocumentCount()>0)imports.CloseOwned();
            }
            imports.VerifyBytes();
            AdaptPlate();AdaptHub();
            ChangeFrame(mount);ChangeRotor(drive);
            Retire(SM,quarantine);Retire(MS,quarantine);
            d=Open(AX);
            AxisInventory(d,"after_migration",true);
            var after=Links(d);
            var kept=graph.Where(x=>x!=mount && x!=drive).ToArray();
            Need(kept.Length==13 && kept.All(link=>after.Count(x=>Job.Json(x)==Job.Json(link))==1) &&
                after.Length==16,"unintended mate edit");
            CloseOwned();VerifyBytes();
            var changed=before.Keys.Where(f=>artifacts.ContainsKey(f) && before[f]!=artifacts[f]).OrderBy(f=>f,StringComparer.Ordinal).ToArray();
            Need(changed.SequenceEqual(new[]{AF,BP,CP,AX}.OrderBy(f=>f,StringComparer.Ordinal)),"unintended model changes");
            var row=new{before,changed,removed=new[]{SM,MS},added=new[]{DriveHousing,DriveRotor},original=graph,
                current=after,preserved=kept.Select(x=>x.name).ToArray(),
                rebuilt=new[]{"MR_MotorRegister","MR_MotorSeat","MR_InputHub"}};
            trace("retrofit_migration",row);Results.Add("migration",row);
        }
        internal void RunRetrofit(string mode,double lead,string source){
            bool edit=mode=="retrofit",verify=mode=="retrofit-verify";
            Need(edit || verify || mode=="retrofit-draw","unsupported retrofit command");
            var models=(edit?AxisParts:ChangedParts).Concat(new[]{AX,AF}).Concat(RetrofitSheets).ToArray();
            var names=models.Concat(new[]{"fit.json"}).Concat(edit || verify?RetrofitPdf:new string[0])
                .Concat(edit?new[]{"housing.step","rotor.step"}:new string[0]).ToArray();
            var input=Manifest(source,names);
            string fitPath=Path.Combine(source,"fit.json");
            Need(new FileInfo(fitPath).Length<=65536,"oversized motor data");
            retrofit=new MotorFit(File.ReadAllText(fitPath,Job.Utf8));
            Need(input["fit.json"]==Job.Sha(fitPath) && (!edit || (retrofit.HousingHash==input["housing.step"] &&
                retrofit.RotorHash==input["rotor.step"])),"unverified motor inputs");
            Results.Add("fit_sha256",input["fit.json"]);
            trace("retrofit_input",new{mode,source,input});
            AxisDirectory();
            foreach(var name in models.Concat(verify?RetrofitPdf:new string[0]))TakeCopy(source,name,input[name]);
            VerifyBytes();
            if(edit)Migrate(source,input,lead);
            else AxisDrawings(AX,BS,lead,verify?"verify":"update");
            CloseOwned();VerifyBytes();
            AxisVerify(lead,verify);
            VerifyBytes();
            var expected=ChangedParts.Concat(new[]{AX,AF}).Concat(RetrofitSheets).Concat(edit?new string[0]:RetrofitPdf);
            var output=Manifest(dir,expected);
            Need(output.Count==artifacts.Count && output.All(p=>artifacts[p.Key]==p.Value) &&
                Job.Json(Manifest(source,names))==Job.Json(input),"unexpected change at close");
            Results.Add("constraints",constraints);
            Results.Add("sha256",artifacts);
        }
    }
}
