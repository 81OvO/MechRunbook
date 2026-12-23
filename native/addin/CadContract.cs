using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using D = System.Collections.Generic.Dictionary<string, object>;

namespace MechRunbook.Live {
    // Shared by both transports and the host-free contract tests.
    internal static class CadInput {
        internal static void Check(bool valid, string description) {
            if (!valid) throw new InvalidDataException(description);
        }
        internal static void Fields(D d, string required, string optional = "") {
            string[] keys = required.Split(new[]{' '}, StringSplitOptions.RemoveEmptyEntries);
            var all = keys.Concat(optional.Split(new[]{' '}, StringSplitOptions.RemoveEmptyEntries)).ToArray();
            Check(d != null && keys.All(d.ContainsKey) && d.Keys.All(k => all.Contains(k)),
                  "Expected fields: " + required + " (optional: " + optional + ")");
        }
        internal static string Text(D d, string key) {
            string value = d[key] as string;
            Check(!String.IsNullOrWhiteSpace(value) && value.Length <= 512 &&
                  value.Trim() == value && !value.Any(Char.IsControl), "Invalid " + key);
            return value;
        }
        internal static int Number(D d, string key, int min, int max) {
            Check(d[key] is int && (int)d[key] >= min && (int)d[key] <= max, "Invalid " + key);
            return (int)d[key];
        }
        internal static D[] Rows(D d, string key, int max) {
            var rows = d[key] as IList;
            Check(rows != null && rows.Count >= 1 && rows.Count <= max && rows.Cast<object>().All(v=>v is D),
                  "Invalid list: " + key);
            return rows.Cast<D>().ToArray();
        }
        internal static bool Digest(object value) {
            return value is string && Regex.IsMatch((string)value, @"\A[0-9a-f]{64}\z");
        }
        internal static string Sha(Stream data) {
            using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(data)).Replace("-","").ToLowerInvariant();
        }
        internal static string Sha(string data) {
            using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(data),false)) return Sha(stream);
        }
        internal static string Local(string file,string configuration,string digest,byte[] bytes) {
            Check(bytes!=null && bytes.Length>0,"Missing persistent face identifier");
            return Sha(file+"\n"+configuration+"\n"+digest+"\n"+Convert.ToBase64String(bytes));
        }
        internal static string Qualified(string instance,string key) { return Sha(instance+"\n"+key); }
        internal static void Side(D side) {
            Fields(side,"instance face");
            Text(side,"instance");
            Check(Digest(side["face"]),"Expected face from this document and instance");
        }
        internal static D[] Faces(D body) {
            Fields(body,"token faces");
            Text(body,"token");
            var rows = Rows(body,"faces",512);
            var seen = new HashSet<string>();
            foreach (var row in rows) {
                Side(row);
                Check(seen.Add(row["instance"] + "\n" + row["face"]), "Duplicate selection");
            }
            return rows;
        }
    }

    internal sealed class CadRun {
        readonly Stopwatch time = Stopwatch.StartNew();
        readonly Func<bool> expired;
        readonly Dictionary<string,double> stages = new Dictionary<string,double>();
        readonly Dictionary<string,int> counts = new Dictionary<string,int>();
        readonly List<D> steps = new List<D>();
        internal readonly D Result = new D();
        internal CadRun(Func<bool> expired) { this.expired = expired; }
        internal void Guard() {
            if (expired()) throw new TimeoutException("Deadline or cancellation. Discard uncommitted work.");
        }
        internal void Call(string name) {
            int n;
            counts.TryGetValue(name,out n);
            counts[name] = n+1;
        }
        internal void Phase(string name, Action action) {
            double start = time.Elapsed.TotalMilliseconds;
            try { action(); }
            finally {
                double accumulated;
                stages.TryGetValue(name, out accumulated);
                stages[name] = accumulated + time.Elapsed.TotalMilliseconds - start;
            }
        }
        internal void Step(string op, string name, Action action) {
            var entry = new D{{"index",steps.Count},{"op",op},{"name",name}};
            steps.Add(entry);
            double start = time.Elapsed.TotalMilliseconds;
            try { Guard(); action(); entry["status"]="OK"; }
            catch (Exception ex) { entry["status"]="ERROR"; entry["error"]=ex.Message; throw; }
            finally { entry["elapsed_ms"] = time.Elapsed.TotalMilliseconds-start; }
        }
        internal D Record(Action action) {
            try { Guard(); action(); Result["status"]="OK"; }
            catch (Exception ex) {
                Result["status"]="ERROR";
                Result["error"]=ex.Message;
                Result["error_type"]=ex.GetType().Name;
                Result["hresult"]=ex.HResult;
            }
            int rebuilds;
            counts.TryGetValue("ForceRebuild3",out rebuilds);
            Result["steps"] = steps;
            Result["metrics"] = new D{{"elapsed_ms",time.Elapsed.TotalMilliseconds},
                {"stages_ms",stages},{"calls",counts},{"rebuilds",rebuilds}};
            return Result;
        }
    }

    // A generation protects against switch-away-and-back events even when paths,
    // configurations and numerical update stamps happen to be equal.
    internal sealed class CadCache {
        long generation;
        object[] identities;
        string stamp;
        internal string Token { get; private set; }
        internal long Version { get { return generation; } }
        internal void Drop() { ++generation; Token=null; identities=null; stamp=null; }
        internal bool Same(string state, object[] objects) {
            if (Token != null && state == stamp && identities.Length == objects.Length &&
                identities.Zip(objects,Object.ReferenceEquals).All(v=>v)) return true;
            Drop();
            return false;
        }
        internal void Store(string state, object[] objects, long start) {
            CadInput.Check(generation == start, "Document changed during query");
            stamp=state; identities=objects; Token=Guid.NewGuid().ToString("N");
        }
        internal void Require(string token) {
            CadInput.Check(Token != null && token == Token, "Stale selection. Query active document again.");
        }
    }

    internal sealed class CadAction {
        internal string Op, Name, File, Kind;
        internal int Alignment;
        internal double Distance;
        internal bool Flip;
        internal D A,B;
        internal static CadAction Read(D d, bool addOnly, D files) {
            var item = new CadAction();
            item.Op = CadInput.Text(d,"op");
            CadInput.Check(!addOnly || item.Op=="add","batch supports only add");
            switch (item.Op) {
            case "replace":
                CadInput.Fields(d,"op instance file");
                item.Name = CadInput.Text(d,"instance");
                item.File = CadInput.Text(d,"file");
                CadInput.Check(files.ContainsKey(item.File) && Path.GetExtension(item.File).Equals(".sldprt",StringComparison.OrdinalIgnoreCase),
                               "Replacement must be a staged part");
                break;
            case "delete":
                CadInput.Fields(d,"op name");
                item.Name = CadInput.Text(d,"name");
                break;
            case "add":
                item.Kind = CadInput.Text(d,"kind");
                CadInput.Check(new[]{"coincident","concentric","parallel","distance"}.Contains(item.Kind),
                               "Unsupported mate kind");
                CadInput.Fields(d,"op name kind alignment a b" + (item.Kind=="distance"?" distance_mm flip":""));
                item.Name = CadInput.Text(d,"name");
                CadInput.Check(Regex.IsMatch(item.Name,@"\A[\p{L}_][\p{L}\p{N}_-]{0,79}\z"),"Invalid new mate name");
                item.Alignment = CadInput.Number(d,"alignment",0,1);
                item.A=d["a"] as D; item.B=d["b"] as D;
                CadInput.Side(item.A); CadInput.Side(item.B);
                CadInput.Check(!String.Equals((string)item.A["instance"],(string)item.B["instance"],StringComparison.OrdinalIgnoreCase),
                               "Distinct instances required");
                if (item.Kind=="distance") {
                    object v=d["distance_mm"];
                    CadInput.Check((v is int || v is decimal || v is double) && d["flip"] is bool,"Invalid distance mate");
                    item.Distance = Convert.ToDouble(v); item.Flip=(bool)d["flip"];
                    CadInput.Check(item.Distance>0 && item.Distance<=1000000,"Distance out of range");
                }
                break;
            default: throw new InvalidDataException("Unknown action");
            }
            return item;
        }
        // Deletion and replacement must settle immediately. Adjacent additions
        // share a rebuild unless at an explicit boundary or the end of a run.
        internal static void Dispatch(CadAction[] actions, int interval, CadRun run,
                                      Action<CadAction> apply, Action rebuild) {
            int pending=0;
            for (int i=0;i<actions.Length;i++) {
                CadAction item=actions[i];
                bool boundary=item.Op!="add" || ++pending>=interval || i+1==actions.Length || actions[i+1].Op!="add";
                run.Step(item.Op,item.Name,delegate {
                    run.Phase(item.Op,delegate { apply(item); });
                    if (boundary) {
                        run.Guard();
                        run.Phase("rebuild",rebuild);
                        pending=0;
                    }
                });
            }
        }
    }
}
