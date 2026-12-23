using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;

namespace MechRunbook.Native {
    internal static class Program {
        static object Tests(){
            const string good=@"{""schema"":1,""operation"":""part"",""part"":{""name"":""Shelf"",""width_mm"":80,""height_mm"":50,""thickness_mm"":6,""holes"":[{""x_mm"":15,""y_mm"":10,""diameter_mm"":5}]}}";
            const string hole=@"{""x_mm"":15,""y_mm"":10,""diameter_mm"":5}";
            string row=@"{""name"":""Main.SLDASM"",""sha256"":"""+new string('a',64)+@"""}";
            string driver=@"{""name"":""Tilt"",""unit"":""deg"",""values"":[0,30,0]}";
            string drive=@"{""schema"":1,""operation"":""drive"",""assembly"":{""entry"":""Main.SLDASM"",""files"":["+row+","+row.Replace("Main.SLDASM","Joint.sldprt")+@"]},""driver"":"+driver+"}";
            var plate=Job.Decode(good);
            Job.Need(Math.Abs(plate.Area-4000+Math.PI*6.25)<1e-10 && plate.X>40 && plate.Y>25,"area/centroid");
            Job.Need(Job.Decode(good.Replace(hole,"")).Holes.Count==0,"empty hole list");
            Job.Need(Job.Decode(drive).Steps.SequenceEqual(new double[]{0,30,0}),"order");
            Job.Need(Job.Decode(drive.Replace(@"""drive""",@"""interference""")).Files.Count==2,"interference");
            foreach(var key in new[]{"inspect","rebuild","interference"})
                Job.Need(Job.Decode(drive.Replace(@"""drive""","\""+key+"\"").Replace(driver,"null")).Steps==null,key);
            string[] bad={good.Replace("80","80.01.1"),good.Replace("80","1e309"),good.Replace("80","true"),
                good.Replace("Shelf","../b"),good.Replace("Shelf","Lpt2"),good.Replace("80","0.009"),
                good.Replace("80","10001"),good.Replace(hole,hole+","+hole),good.Replace(":15",":2.5"),
                good.Replace(@"""schema"":1",@"""schema"":1,""s\u0063hema"":1"),good.Replace("schema","other"),
                drive.Replace("Joint.sldprt","Main.SLDASM"),drive.Replace("Joint.sldprt","New.SLDASM"),
                drive.Replace("Joint.sldprt","bad..p.SLDPRT"),drive.Replace("Tilt","T ilt"),
                drive.Replace(driver,"null"),drive.Replace("deg","bad"),drive.Replace("[0,30,0]","[]"),
                drive.Replace("30","1000001"),drive.Replace(@"""drive""",@"""rebuild""")};
            foreach(string item in bad){
                bool reject=false;
                try{Job.Decode(item);}catch(InvalidDataException){reject=true;}catch(OverflowException){reject=true;}
                Job.Need(reject,"bad input was accepted");
            }
            return new {schema=1,tool="sw.self_test",status="TESTED",positive=7,negative=bad.Length,cad_started=false,cad_verified=false};
        }
        static int Main(string[] args){
            Console.OutputEncoding=Job.Utf8;
            Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
            try{
                object reply;
                if(args.Length==2 && args[0]=="--validate")reply=Job.Load(args[1]).Brief();
                else if(args.Length==1 && args[0]=="--self-test")reply=Tests();
                else if(args.Length==1 && args[0]=="--help")
                    reply=new {schema=1,tool="sw.help",status="OK",commands=new[]{"--validate PATH_TO_JOB.JSON","--self-test"},cad_started=false};
                else throw new ArgumentException("usage: SwJob.exe --validate <job.json> | --self-test | --help");
                Console.WriteLine(Job.Json(reply));return 0;
            }catch(Exception ex){
                Console.WriteLine(Job.Json(new{schema=1,tool="sw.validate",status="ERROR",error=new{type=ex.GetType().Name,message=ex.Message},cad_started=false,cad_verified=false}));
                return 2;
            }
        }
    }
}
