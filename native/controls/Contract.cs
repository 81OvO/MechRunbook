using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;

namespace MechRunbook.Controls {
    // Internal exchange injection only. This executable never calls Session.Open.
    internal sealed class Contract : IExchange {
        readonly List<string> seen=new List<string>();
        string fail;
        int commits,ends;
        bool badOutput,repartition,faultDuringCleanup;
        public void Initialize(Definition d) {
            Need(d.Pin==17 && d.Pout==0 && d.Inputs[0].Id==31 && d.Outputs[1].Name=="DriveEcho");
        }
        public void Conditions(){}
        public int Outputs(double time,double[] u,double[] y) {
            Need(time==commits*.002);
            y[0]=time;y[1]=badOutput?Double.NaN:u[0];
            return repartition?1:0;
        }
        public void Update(){commits++;}
        public void Terminate(){ends++;}
        public void Dispose(){seen.Add("Release");}
        public void Check(string stage) {
            seen.Add(stage);
            if(stage==fail || (stage=="Terminate" && faultDuringCleanup))throw new InvalidOperationException(stage);
        }
        static int checks;
        static void Need(bool b) {
            if(!b)throw new Exception("Contract assertion "+checks);
            checks++;
        }
        static Exception Reject(Action action) {
            try {action();} catch(Exception e) {checks++;return e;}
            throw new Exception("Unexpected success");
        }
        static void Main(string[] args) {
            string json=File.ReadAllText(Path.Combine(args[0],"config.json"));
            var d=Definition.Parse(json);
            Need(d.Steps==50 && d.Interval==.002 && d.InputCount==1 && d.OutputCount==2);
            string path=Path.Combine(args[1],d.Model+".adm");
            string deck=File.ReadAllText(Path.Combine(args[0],d.Model+".adm.in"));
            File.WriteAllText(path,deck);
            d.ValidateDeck(path);
            foreach(var change in new[]{"\"pin\": 0","\"pin\": -5","\"pin\": 2.5","\"pin\": true",
                    "\"pin\": 17,\"pin\": 17","\"pin\": 17,\"extra\": 17"})
                Reject(()=>Definition.Parse(json.Replace("\"pin\": 17",change)));
            Reject(()=>Definition.Parse(json.Replace("AxisTravel","drive")));
            Reject(()=>Definition.Parse(json.Replace("\"id\": 42","\"id\": 31")));
            Reject(()=>Definition.Parse(json.Replace("cart_axis","../x")));
            Reject(()=>Definition.Parse(json.Replace("0.002","0")));
            var alt=Definition.Parse(json.Replace("\"pout\": 0","\"pout\": 23"));
            alt.ValidateDeck(path);
            Reject(()=>Definition.Parse(json.Replace("\"pout\": 0","\"pout\": 99")).ValidateDeck(path));
            foreach(string changed in new[]{deck.Replace("/17,","/18,"),deck.Replace("42,43","43,42"),
                    deck.Replace("DriveEcho","BadName"),deck.Replace("END","POUTPUT/24, VARIABLES=42,43\nEND")}) {
                File.WriteAllText(path,changed);Reject(()=>d.ValidateDeck(path));
            }
            File.WriteAllText(path,deck);
            Native.CheckResponse("Stage",0,new byte[]{0});
            Reject(()=>Native.CheckResponse("Stage",0,new byte[]{65,0}));
            Reject(()=>Native.CheckResponse("Stage",1,new byte[]{0}));
            Reject(()=>Native.CheckResponse("Stage",-1,new byte[]{65}));
            var fake=new Contract();
            using(var s=new Session(d,fake,null)) {
                for(int i=0;i<=d.Steps;i++) {
                    var u=new[]{(double)i};
                    s.Sample(i*d.Interval,u)[0]=-2;
                    var repeated=s.Sample(i*d.Interval,u);
                    Need(repeated[0]==i*d.Interval && repeated[1]==i && fake.commits==i+1);
                }
                Need(s.Complete);
                Reject(()=>s.Sample((d.Steps+1)*d.Interval,new[]{1d}));
                Reject(()=>s.Sample(0,new[]{1d}));
            }
            Need(fake.ends==1 && fake.seen.Take(4).SequenceEqual(new[]{"Initialize","InitializeConditions","Outputs","Update"}));
            foreach(var mode in new[]{"change","skip","offgrid","rollback","infinity","size","output","repartition","nonzeroStart"}) {
                fake=new Contract();
                var s=new Session(d,fake,null);
                if(mode=="nonzeroStart") {
                    Reject(()=>s.Sample(0,new[]{1d}));s.Dispose();Need(fake.ends==1 && fake.commits==0);continue;
                }
                s.Sample(0,new[]{0d});
                if(mode=="rollback" || mode=="change")s.Sample(d.Interval,new[]{0d});
                fake.badOutput=mode=="output";fake.repartition=mode=="repartition";
                double time=mode=="rollback"?0:mode=="skip"?.004:mode=="offgrid"?.001:.002;
                var val=mode=="size"?new double[0]:new[]{mode=="infinity"?Double.PositiveInfinity:2d};
                Reject(()=>s.Sample(time,val));s.Dispose();Need(fake.ends==1 && fake.commits==(mode=="rollback" || mode=="change"?2:1));
            }
            foreach(string op in new[]{"Initialize","InitializeConditions","Outputs","Update","Terminate"}) {
                fake=new Contract{fail=op,faultDuringCleanup=true};
                var error=Reject(()=>{using(var s=new Session(d,fake,null))s.Sample(0,new[]{0d});});
                Need(error.Message==op && fake.ends==1 && fake.seen.Last()=="Release");
            }
            Console.WriteLine("SIMULATED  assertions="+checks+"  samples="+(d.Steps+1)+"  vendor_calls=0");
        }
    }
}
