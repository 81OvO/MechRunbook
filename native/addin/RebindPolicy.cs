using System;
using System.Collections.Generic;
using System.Linq;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // Build a complete candidate set first. Never register partial ownership
    // based on a title, a COM enumeration index or the previous part RCWs.
    internal static class RebindPolicy {
        internal static Dictionary<string,T> Claim<T>(T[] open,int count,T assembly,string entry,
            IEnumerable<string> paths,Func<T,string> pathOf,Func<T,int> typeOf) where T:class {
            var allowed=new HashSet<string>(paths,StringComparer.OrdinalIgnoreCase);
            var candidate=new Dictionary<string,T>(StringComparer.OrdinalIgnoreCase);
            CadInput.Check(count==open.Length && count>0 && count<=allowed.Count+1,
                "Replacement document count mismatch");
            foreach(T item in open) {
                CadInput.Check(item!=null,"Null replacement document");
                string path=pathOf(item);
                bool main=String.Equals(path,entry,StringComparison.OrdinalIgnoreCase);
                CadInput.Check(!String.IsNullOrWhiteSpace(path) && !candidate.ContainsKey(path) &&
                    (main ? ReferenceEquals(item,assembly) && typeOf(item)==2 :
                            !ReferenceEquals(item,assembly) && allowed.Contains(path) && typeOf(item)==1),
                    "Unexpected replacement document");
                candidate.Add(path,item);
            }
            CadInput.Check(candidate.ContainsKey(entry),"Missing working assembly");
            return candidate;
        }
        internal static void Access(D prior,D current) {
            CadInput.Check((int)current["type"]==1 && !(bool)current["view_only"] &&
                (int)current["configuration_count"]==1 && (bool)current["read_only"] &&
                Equals(prior["configuration_sha256"],current["configuration_sha256"]),
                "Replacement part access or configuration changed");
            if((bool)current["save_flag"])
                CadInput.Check((bool)prior["save_flag"] && (bool)prior["read_only"] &&
                    (int)prior["needs_rebuild"]==0 && (int)current["needs_rebuild"]==0 &&
                    (bool)current["same_document"],"New or unverified dirty replacement part");
        }
        internal static string Geometry(D part) {
            var faces=(D[])part["faces"];
            CadInput.Check((int)part["solids"]>0 && faces.Length>0 && faces.All(f=>CadInput.Digest(f["local"])),
                "Incomplete replacement part catalog");
            return CadInput.Sha(part["configuration"]+"\n"+part["solids"]+"\n"+
                String.Join("\n",faces.Select(f=>(string)f["local"]).OrderBy(k=>k,StringComparer.Ordinal)));
        }
        internal static void Verify(D prior,D current,D part,string expected,bool matchesFile) {
            Access(prior,current);
            current["file_match"]=matchesFile;
            current["geometry_match"]=Geometry(part)==expected;
            CadInput.Check(matchesFile && (bool)current["geometry_match"],"Replacement part data changed");
            if((bool)current["save_flag"]) {
                CadInput.Check(((D[])part["faces"]).All(f=>Equals(f["surface"],"plane") || Equals(f["surface"],"cylinder")),
                    "Cannot verify dirty part with opaque geometry");
                current["unchanged_dirty_read_only"]=true;
            }
        }
    }
}
