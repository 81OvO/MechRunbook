using System;
using System.IO;

namespace MechRunbook.Native {
    // Compiled separately without any CAD interop reference.
    internal static class SwReleaseCheck {
        const string Executable=@"C:\fixture\SLDWORKS.exe";
        const string Vendor="Dassault Systemes SolidWorks Corporation";
        static int accepted,rejected;
        static void Reject(Action test){
            try{test();}
            catch(InvalidDataException){rejected++;return;}
            throw new InvalidDataException("incorrect identity accepted");
        }
        static void Accept(Version file,string company=Vendor){
            var release=new SwRelease(Executable,company,false,file);
            release.VerifyImage(new SwRelease(Executable.ToLowerInvariant(),company,false,new Version(file.ToString())));
            release.VerifyRevision(file.ToString(3));
            release.VerifyRevision(file.ToString(3));
            accepted++;
        }
        static int Main(string[] args){
            try {
                if(args.Length>0){
                    Job.Need(args.Length==2 && args[0]=="--image","expected --image PATH");
                    SwRelease.Read(Job.Local(args[1]));
                    Console.WriteLine(Job.Json(new{metadata_checked=true,cad_started=false}));
                    return 0;
                }
                var reference=new Version(32,4,0,57);
                foreach(var id in new[]{new Version(31,5,0,52),reference,new Version(32,4,1,58),
                    new Version(32,3,0,45),new Version(28,2,0,20),new Version(33,0,0,1)})Accept(id);
                Accept(reference,"Dassault Systèmes SolidWorks Corporation");
                var valid=new SwRelease(Executable,Vendor,false,reference);
                Reject(()=>new SwRelease(Executable,"Unrelated SolidWorks Corporation",false,reference));
                Reject(()=>new SwRelease(Executable,"Other "+Vendor,false,reference));
                Reject(()=>new SwRelease(Executable,Vendor+" Ltd",false,reference));
                Reject(()=>new SwRelease(Executable,Vendor,true,reference));
                Reject(()=>new SwRelease(Executable,"other vendor",false,reference));
                Reject(()=>new SwRelease(Executable,null,false,reference));
                Reject(()=>new SwRelease("other.exe",Vendor,false,reference));
                Reject(()=>new SwRelease(Executable,Vendor,false,new Version(0,0,0,0)));
                Reject(()=>new SwRelease(Executable,Vendor,false,new Version(32,4)));
                Reject(()=>valid.VerifyImage(new SwRelease(@"C:\other\SLDWORKS.exe",Vendor,false,reference)));
                Reject(()=>valid.VerifyImage(new SwRelease(Executable,Vendor,false,new Version(32,4,0,58))));
                foreach(string wrong in new[]{null,"","32.-1.0","32.4","32.4.1","32.3.0","33.4.0","32.4.0.57","32.4.0 "})
                    Reject(()=>valid.VerifyRevision(wrong));
                Console.WriteLine(Job.Json(new{accepted,rejected,synthetic=true}));
                return 0;
            }catch(Exception ex){
                Console.Error.WriteLine(ex.Message);
                return 2;
            }
        }
    }
}
