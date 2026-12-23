using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // A transaction owns a fresh sibling of the requested output. No hard links,
    // overwrites, in-place rollback or recursive deletion of caller data.
    internal sealed class CopyPlan : IDisposable {
        internal readonly string Source, Output, Entry;
        internal readonly D Files;
        internal readonly CadAction[] Actions;
        internal readonly int Interval;
        internal string Folder { get; private set; }
        internal string AssemblyPath { get { return Path.Combine(Folder,Entry); } }
        internal IEnumerable<string> Parts { get { return Files.Keys.Where(k=>k!=Entry).OrderBy(k=>k,StringComparer.Ordinal); } }
        readonly List<FileStream> locked = new List<FileStream>();
        static readonly StringComparer Eq=StringComparer.OrdinalIgnoreCase;
        internal static void Leaf(string name) {
            CadInput.Check(!String.IsNullOrWhiteSpace(name) && name.Length<=130 && name==name.Trim() &&
                !name.EndsWith(".") && name.IndexOfAny(Path.GetInvalidFileNameChars())<0 &&
                !Regex.IsMatch(name,@"\A(?:con|conin\$|conout\$|prn|aux|nul|(?:com|lpt)[0-9¹²³]) *(?:\.|$)",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),"Invalid local filename");
        }
        static string Local(string path, bool create) {
            CadInput.Check(Regex.IsMatch(path,@"\A[a-zA-Z]:[\\/]") && path.IndexOf(':',2)<0,
                           "Absolute local file path required");
            string full=Path.GetFullPath(path);
            CadInput.Check(Eq.Equals(full,path.Replace('/','\\')) && new DriveInfo(full.Substring(0,3)).DriveType==DriveType.Fixed,
                           "Noncanonical or non-local path");
            string here=full.Substring(0,3);
            foreach (string piece in full.Substring(3).Split('\\')) {
                Leaf(piece);
                here=Path.Combine(here,piece);
                if (create && here==full) {
                    CadInput.Check(!File.Exists(full) && !Directory.Exists(full),"Output already exists");
                    continue;
                }
                var flags=File.GetAttributes(here);
                CadInput.Check((flags & FileAttributes.ReparsePoint)==0 &&
                    ((flags & FileAttributes.Directory)!=0)==(here!=full),"Unexpected path type");
                // Reject aliases including 8.3 names and trailing-space variants.
                CadInput.Check(Eq.Equals(Path.GetFileName(Directory.EnumerateFileSystemEntries(
                    Path.GetDirectoryName(here),piece).Single()),piece),"Aliased path");
            }
            return full;
        }
        internal CopyPlan(string op,D body) {
            CadInput.Check(op=="inspect" || op=="batch" || op=="edit","Unexpected operation");
            bool read=op=="inspect";
            CadInput.Fields(body,read?"source files out":"source files out actions",read?"":"rebuild_every");
            Source=Local(CadInput.Text(body,"source"),false);
            Entry=Path.GetFileName(Source);
            Output=Local(CadInput.Text(body,"out"),true);
            CadInput.Check(Eq.Equals(Path.GetExtension(Entry),".sldasm"),"Expected assembly entry");
            CadInput.Check(!Output.StartsWith(Path.GetDirectoryName(Source).TrimEnd('\\')+"\\",StringComparison.OrdinalIgnoreCase),
                "Output must be outside the source directory");
            Files=body["files"] as D;
            CadInput.Check(Files!=null && Files.Count>=2 && Files.Count<=257 && Files.ContainsKey(Entry),
                "Provide the entry and every part digest");
            var seen=new HashSet<string>(Eq);
            foreach(var pair in Files) {
                Leaf(pair.Key);
                CadInput.Check(CadInput.Digest(pair.Value) && seen.Add(Path.GetFileNameWithoutExtension(pair.Key)) &&
                    (pair.Key==Entry || Eq.Equals(Path.GetExtension(pair.Key),".sldprt")),"Ambiguous name or invalid digest");
                Local(Path.Combine(Path.GetDirectoryName(Source),pair.Key),false);
            }
            Interval=body.ContainsKey("rebuild_every")? CadInput.Number(body,"rebuild_every",1,512):16;
            Actions=read? new CadAction[0]: CadInput.Rows(body,"actions",512).Select(d=>CadAction.Read(d,op=="batch",Files)).ToArray();
        }
        string NewFolder() {
            return Path.Combine(Path.GetDirectoryName(Output),".pending-"+Guid.NewGuid().ToString("N"));
        }
        internal void Stage(CadRun run) {
            Folder=NewFolder();
            Local(Folder,true);
            Directory.CreateDirectory(Folder);
            run.Result["pending"]=Folder;
            foreach(var pair in Files) {
                run.Guard();
                string origin=Local(Path.Combine(Path.GetDirectoryName(Source),pair.Key),false);
                var file=new FileStream(origin,FileMode.Open,FileAccess.Read,FileShare.Read);
                locked.Add(file);
                CadInput.Check(CadInput.Sha(file)==(string)pair.Value,"Source changed: "+pair.Key);
                file.Position=0;
                string destination=Path.Combine(Folder,pair.Key);
                using(var copy=new FileStream(destination,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                    file.CopyTo(copy);
            }
            Verify(run,false);
        }
        internal bool PartMatches(string name) {
            CadInput.Check(Files.ContainsKey(name) && name!=Entry,"Expected a planned part");
            string path=Local(Path.Combine(Folder,name),false);
            using(var stream=File.OpenRead(path))
                return stream.Length>0 && CadInput.Sha(stream)==(string)Files[name];
        }
        internal D Verify(CadRun run,bool modified) {
            var result=new D();
            CadInput.Check(new HashSet<string>(Directory.GetFileSystemEntries(Folder).Select(Path.GetFileName),
                StringComparer.Ordinal).SetEquals(Files.Keys),"Unexpected staged directory contents");
            foreach(var pair in Files) {
                run.Guard();
                var path=Local(Path.Combine(Folder,pair.Key),false);
                using(var file=File.OpenRead(path)) {
                    CadInput.Check(file.Length>0,"Empty staged model");
                    string hash=CadInput.Sha(file);
                    CadInput.Check((modified && pair.Key==Entry) || hash==(string)pair.Value,
                        "Unexpected staged file change: "+pair.Key);
                    result.Add(pair.Key,hash);
                }
            }
            return result;
        }
        internal void Relocate(CadRun run) {
            string next=NewFolder();
            run.Guard();
            Directory.Move(Folder,next);
            Folder=next;
            run.Result["pending"]=next;
        }
        internal void Commit(CadRun run,D verified) {
            var final=Verify(run,Actions.Length!=0);
            CadInput.Check(final.All(k=>Equals(verified[k.Key],k.Value)), "File changed after verification");
            Local(Output,true);
            run.Guard();
            Directory.Move(Folder,Output);
            run.Result.Remove("pending");
            run.Result["output"]=Output;
            run.Result["files"]=final;
            run.Result["committed"]=true;
        }
        public void Dispose() {
            foreach(var file in locked) file.Dispose();
            locked.Clear();
        }
    }
}
