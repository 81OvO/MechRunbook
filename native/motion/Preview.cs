using System;
using System.Globalization;
using System.IO;
using System.Text;
using System.Threading;

namespace MechRunbook.Motion {
    internal static class Preview {
        static int Main(string[] args){
            var utf8=new UTF8Encoding(false,true);
            Console.OutputEncoding=utf8;
            Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
            try{
                if(args.Length==1 && args[0]=="--help"){
                    Console.WriteLine(Canonical.Json(new{schema=1,tool="sw.mate-preview",status="OK",
                        usage="MatePreview.exe --simulate PLAN.json",cad_started=false}));
                    return 0;
                }
                Canonical.Need(args.Length==2 && args[0]=="--simulate","expected --simulate PLAN.json");
                string path=Path.GetFullPath(args[1]);
                Canonical.Need(!path.StartsWith(@"\\") && path.IndexOf(':',2)<0 &&
                    new DriveInfo(Path.GetPathRoot(path)).DriveType==DriveType.Fixed &&
                    Path.GetExtension(path).Equals(".json",StringComparison.OrdinalIgnoreCase),"expected local .json");
                for(FileSystemInfo f=new FileInfo(path);f!=null;f=f is FileInfo?
                    ((FileInfo)f).Directory:((DirectoryInfo)f).Parent)
                    Canonical.Need(f.Exists && (f.Attributes & FileAttributes.ReparsePoint)==0,"missing path or link");
                using(var fs=File.OpenRead(path)){
                    Canonical.Need(fs.Length>0 && fs.Length<=1048576,"expected 1..1048576 bytes");
                    using(var r=new StreamReader(fs,utf8,false)){
                        string json=r.ReadToEnd();
                        if(json[0]=='\ufeff')json=json.Substring(1);
                        Console.WriteLine(Plan.Read(json).Simulate());
                    }
                }
                return 0;
            }catch(Exception e){
                Console.WriteLine(Canonical.Json(new{schema=1,tool="sw.mate-preview",status="ERROR",
                    error=new{type=e.GetType().Name,message=e.Message},
                    cad_started=false,motion_verified=false,engineering_release=false}));
                return 2;
            }
        }
    }
}
