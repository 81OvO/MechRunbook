using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using D=System.Collections.Generic.Dictionary<string,object>;
namespace MechRunbook.Live {
    internal sealed class RebindTest {
        sealed class Doc {
            internal string Path;
            internal int Type;
            internal Doc(string path,int type) {Path=path;Type=type;}
        }
        static List<string> tests=new List<string>();
        static void Reject(string label,Action act) {
            try {act();}
            catch(InvalidDataException){tests.Add(label);return;}
            throw new InvalidOperationException("Expected rejection: "+label);
        }
        static void Pass(string label,bool ok) {CadInput.Check(ok,label);tests.Add(label);}
        static D Item(bool dirty) {
            return new D{{"read_only",true},{"view_only",false},{"save_flag",dirty},{"type",1},{"same_document",true},
                {"configuration_count",1},{"configuration_sha256",CadInput.Sha("a")},{"needs_rebuild",0}};
        }
        static D Catalog() {
            return new D{{"configuration","a"},{"solids",1},{"faces",new[]{
                new D{{"surface","plane"},{"local",CadInput.Sha("a")}},
                new D{{"surface","cylinder"},{"local",CadInput.Sha("b")}}
            }}};
        }
        static int Main() {
            var asm=new Doc("f/A.sldasm",2);
            var a=new Doc("f/B.sldprt",1);
            var b=new Doc("f/C.sldprt",1);
            var names=new[]{a.Path,b.Path};
            Func<Doc[],int,Dictionary<string,Doc>> take=(opened,count)=>
                RebindPolicy.Claim(opened,count,asm,asm.Path,names,x=>x.Path,x=>x.Type);
            var owned=take(new[]{b,asm,a},3);
            Pass("unordered complete set",owned.Count==3);
            Pass("closed part",take(new[]{asm,b},2).Count==2);
            var newer=new Doc("F/b.sldprt",1);
            Pass("fresh reference exact path",ReferenceEquals(take(new[]{asm,newer},2)[a.Path],newer));
            Reject("count changed",()=>owned=take(new[]{asm},2));
            Reject("assembly absent",()=>owned=take(new[]{a,b},2));
            Reject("wrong assembly object",()=>owned=take(new[]{new Doc(asm.Path,2),a},2));
            Reject("foreign title",()=>owned=take(new[]{asm,a,new Doc("outside/C.sldprt",1)},3));
            Reject("wrong type",()=>owned=take(new[]{asm,a,new Doc(b.Path,2)},3));
            Reject("duplicate path",()=>owned=take(new[]{asm,a,newer},3));
            Reject("null slot",()=>owned=take(new[]{asm,a,null},3));
            Pass("identity failure retains complete ownership",owned.Count==3 && ReferenceEquals(owned[b.Path],b));
            string g=RebindPolicy.Geometry(Catalog());
            Action<D,D,D,bool> check=(first,last,part,match)=>RebindPolicy.Verify(first,last,part,g,match);
            var before=Item(true);var after=Item(true);
            check(before,after,Catalog(),true);
            Pass("unchanged dirty read-only",true.Equals(after["unchanged_dirty_read_only"]));
            check(Item(false),Item(false),Catalog(),true);
            Pass("clean",true);
            Reject("preexisting not read-only",()=>{var p=Item(true);p["read_only"]=false;check(p,Item(true),Catalog(),true);});
            Reject("new dirty",()=>check(Item(false),Item(true),Catalog(),true));
            Reject("physical change",()=>check(before,Item(true),Catalog(),false));
            Reject("geometry drift",()=>{var p=Catalog();((D[])p["faces"])[0]["local"]=CadInput.Sha("changed");check(before,Item(true),p,true);});
            Reject("opaque dirty part",()=>{var p=Catalog();((D[])p["faces"])[0]["surface"]="other";check(before,Item(true),p,true);});
            foreach(var pair in new D{{"same_document",false},{"configuration_sha256",CadInput.Sha("other")},{"configuration_count",2},
                {"type",2},{"read_only",false},{"view_only",true},{"needs_rebuild",1}}) {
                Reject(pair.Key,()=>{var p=Item(true);p[pair.Key]=pair.Value;check(before,p,Catalog(),true);});
            }
            Pass("access rejection leaves all owned",owned.Count==3 && owned.ContainsKey(asm.Path));
            Console.WriteLine(LiveWire.Utf8.GetString(LiveWire.Encode(new{status="OK",cad_started=false,count=tests.Count,tests})));
            return 0;
        }
    }
}
