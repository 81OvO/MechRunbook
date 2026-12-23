using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Text.RegularExpressions;

namespace MechRunbook.Controls {
    internal interface IExchange : IDisposable {
        void Initialize(Definition config);
        void Conditions();
        int Outputs(double time,double[] u,double[] y);
        void Update();
        void Terminate();
        void Check(string operation);
    }

    // One process owns one discrete plant. Failure ends the exchange permanently.
    public sealed class Session : IDisposable {
        static int used;
        readonly IExchange api;
        readonly Definition spec;
        readonly int thread;
        readonly string work;
        bool initialized,closed;
        double lastExchange=-1;
        public int EdgeDivisions {get;private set;}
        public long ExchangeCount {get;private set;}
        public long ChangedFrames {get;private set;}
        public double LastEdgeStart {get;private set;}
        long previous=-1;
        double[] input,result;
        public bool Complete {get{return previous==spec.Steps;}}

        static string DirectoryPath(string path) {
            Definition.Require(!String.IsNullOrEmpty(path) && Regex.IsMatch(path,@"^[A-Za-z]:[\\/]") &&
                path.All(x=>x>=32 && x<127) && Directory.Exists(path),"Expected an absolute local ASCII path");
            string full=Path.GetFullPath(path).TrimEnd('\\');
            Definition.Require(full.Length>3 && full.Length<=180 &&
                new DriveInfo(Path.GetPathRoot(full)).DriveType==DriveType.Fixed,"Use a short local folder");
            for(var p=new DirectoryInfo(full);p!=null;p=p.Parent)
                Definition.Require((p.Attributes & FileAttributes.ReparsePoint)==0,"Linked directory");
            return full;
        }
        public static Session Open(Definition config,string installation,string workingDirectory) {
            return Connect(config,installation,workingDirectory,1);
        }
        public static Session OpenRefined(Definition config,string installation,string workingDirectory,int edgeDivisions) {
            if(edgeDivisions<2 || edgeDivisions>1024)throw new ArgumentOutOfRangeException("edgeDivisions");
            return Connect(config,installation,workingDirectory,edgeDivisions);
        }
        static void ValidateGrid(Definition config,int divisions) {
            if(config==null)throw new ArgumentNullException("config");
            Definition.Require(divisions>=1 && divisions<=1024,"Invalid edge divisions");
            if(divisions==1)return;
            double end=config.Steps*config.Interval, cut=end-config.Interval/divisions;
            Definition.Require(cut<end && cut>(config.Steps-1)*config.Interval,"Refinement not representable");
        }
        static Session Connect(Definition config,string installation,string workingDirectory,int divisions) {
            ValidateGrid(config,divisions);
            string work=DirectoryPath(workingDirectory);
            string root=DirectoryPath(installation);
            Definition.Require(Environment.Is64BitProcess && String.Equals(work,Environment.CurrentDirectory,StringComparison.OrdinalIgnoreCase)
                && !work.Contains(" "),"Use a dedicated x64 process with this folder as its current directory");
            var files=Directory.GetFileSystemEntries(work);
            Definition.Require(files.Length==1,"Work directory must contain only the reviewed ADM");
            config.ValidateDeck(files[0]);
            Definition.Require(Environment.GetEnvironmentVariable("MSC_CONTROLS_SOLVER_SELECT")=="CXX","Expected CXX in the child environment");
            if(Interlocked.Exchange(ref used,1)!=0)throw new InvalidOperationException("A fresh process is required");
            return new Session(config,new Native(root,work),work,divisions);
        }
        internal Session(Definition config,IExchange transport,string cwd,int divisions=1) {
            ValidateGrid(config,divisions);
            EdgeDivisions=divisions;
            LastEdgeStart=Double.NaN;
            spec=config; api=transport; work=cwd; thread=Thread.CurrentThread.ManagedThreadId;
            try {
                api.Initialize(spec);
                initialized=true;
                api.Check("Initialize");
                api.Conditions();
                api.Check("InitializeConditions");
            } catch(Exception error) {Abort(error);throw;}
        }
        static bool Valid(double x){return !Double.IsInfinity(x) && !Double.IsNaN(x);}
        public double[] Sample(double time,double[] values) {
            if(closed)throw new ObjectDisposedException("Session");
            if(Thread.CurrentThread.ManagedThreadId!=thread)throw new InvalidOperationException("Wrong simulation thread");
            try {
                Definition.Require(work==null || String.Equals(work,Environment.CurrentDirectory,StringComparison.OrdinalIgnoreCase),"Working directory changed");
                Definition.Require(values!=null && values.Length==spec.InputCount && values.All(Valid),"Invalid plant inputs");
                double phase=time/spec.Interval;
                double tick=Math.Round(phase);
                Definition.Require(time>=0 && Valid(phase) && tick<=spec.Steps &&
                    Math.Abs(phase-tick)<=1e-8+2e-15*tick,"Unexpected communication time");
                Definition.Require(tick!=0 || values.All(x=>x==0),"Expected zero initial inputs");
                if(tick==previous) {
                    Definition.Require(values.SequenceEqual(input),"Input changed at an already committed time");
                    return (double[])result.Clone();
                }
                Definition.Require(tick==previous+1,"Skipped or reversed communication time");
                double endpoint=tick*spec.Interval;
                double[] current=(double[])values.Clone();
                bool changed=input!=null && !input.SequenceEqual(current);
                if(changed && EdgeDivisions>1) {
                    // Keep the previous command through the long portion of this
                    // interval. The final exchange can apply the new command early.
                    double cut=endpoint-spec.Interval/EdgeDivisions;
                    Definition.Require(cut>lastExchange && cut<endpoint,"Unrepresentable transition");
                    Exchange(cut,input);
                    LastEdgeStart=cut;
                }
                double[] y=Exchange(endpoint,current);
                if(changed)ChangedFrames++;
                input=current; result=y; previous=(long)tick;
                return (double[])y.Clone();
            } catch(Exception error){Abort(error);throw;}
        }
        double[] Exchange(double time,double[] u) {
            Definition.Require(Valid(time) && time>lastExchange,"Non-increasing AEI time");
            double[] y=Enumerable.Repeat(Double.NaN,spec.OutputCount).ToArray();
            int repartition=api.Outputs(time,(double[])u.Clone(),y);
            api.Check("Outputs");
            Definition.Require(repartition==0,"Unexpected repartition request in discrete co-simulation");
            Definition.Require(y.All(Valid),"Incomplete or non-finite plant outputs");
            api.Update();
            api.Check("Update");
            lastExchange=time;
            ExchangeCount++;
            return y;
        }
        void Abort(Exception primary) {
            try {Dispose();} catch(Exception secondary){primary.Data["AEI cleanup"]=secondary.Message;}
        }
        public void Dispose() {
            if(closed)return;
            if(Thread.CurrentThread.ManagedThreadId!=thread)throw new InvalidOperationException("Wrong simulation thread");
            closed=true;
            try {
                if(initialized){api.Terminate();api.Check("Terminate");}
            } finally {api.Dispose();}
        }
    }
}
