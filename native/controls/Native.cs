using System;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace MechRunbook.Controls {
    // Windows x64, C ABI declared by the installation's mdi_aei.h and ac_def.h.
    // Keep names, IDs and string vectors alive until the external plant terminates.
    internal sealed class Native : IExchange {
        [DllImport("kernel32.dll",SetLastError=true,ExactSpelling=true,CharSet=CharSet.Unicode)]
        static extern IntPtr LoadLibraryExW(string file,IntPtr unused,uint flags);
        [DllImport("kernel32.dll",SetLastError=true,ExactSpelling=true,CharSet=CharSet.Ansi)]
        static extern IntPtr GetProcAddress(IntPtr module,string symbol);
        [DllImport("kernel32.dll",SetLastError=true,ExactSpelling=true,CharSet=CharSet.Unicode)]
        static extern uint GetModuleFileNameW(IntPtr module,StringBuilder name,int length);

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        delegate void Setup(IntPtr top,IntPtr executable,IntPtr results,IntPtr model,
            int nu,IntPtr uNames,IntPtr uIds,int ny,IntPtr yNames,IntPtr yIds,ref int states,
            int animation,int initialization,int simulation,int equilibrium,int commandCount,IntPtr commands,
            int solver,IntPtr host,IntPtr directory,int transport,int interpolation,int extrapolation,int lead,
            int inputList,int outputList,int zeroInputs);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        delegate void Initial(double time,IntPtr states,ref int count,int repartition);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        delegate void Evaluate(double time,[In,Out] double[] y,IntPtr states,[In] double[] u,ref int repartition,int direct,int linear);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        delegate int ExceptionStatus([Out] byte[] text);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        delegate void Operation();

        readonly IntPtr module;
        readonly Setup configure;
        readonly Initial initial;
        readonly Evaluate evaluate;
        readonly Operation commit,stop;
        readonly ExceptionStatus status;
        readonly string root,work;
        readonly List<IntPtr> memory=new List<IntPtr>();
        readonly byte[] diagnostic=new byte[65536];
        int states;

        internal Native(string installation,string directory) {
            root=installation;work=directory;
            string lib=Path.Combine(root,"win64","plant.dll");
            Definition.Require(File.Exists(lib) &&
                (File.GetAttributes(Path.GetDirectoryName(lib)) & FileAttributes.ReparsePoint)==0 &&
                (File.GetAttributes(lib) & FileAttributes.ReparsePoint)==0,"Missing or linked plant library");
            // The external library owns process-global state. Keep it mapped until exit.
            module=LoadLibraryExW(lib,IntPtr.Zero,0x8);
            if(module==IntPtr.Zero)throw new Win32Exception(Marshal.GetLastWin32Error(),"Cannot load selected plant library");
            var actual=new StringBuilder(1024);
            Definition.Require(GetModuleFileNameW(module,actual,actual.Capacity)>0 &&
                String.Equals(actual.ToString(),lib,StringComparison.OrdinalIgnoreCase),"Wrong plant library");
            configure=Resolve<Setup>("AEI_Initialize");
            initial=Resolve<Initial>("AEI_InitializeConditions");
            evaluate=Resolve<Evaluate>("AEI_Outputs");
            commit=Resolve<Operation>("AEI_Update");
            stop=Resolve<Operation>("AEI_Terminate");
            status=Resolve<ExceptionStatus>("AEI_Exception");
        }
        T Resolve<T>(string name) where T:class {
            IntPtr address=GetProcAddress(module,name);
            if(address==IntPtr.Zero)throw new EntryPointNotFoundException(name);
            return (T)(object)Marshal.GetDelegateForFunctionPointer(address,typeof(T));
        }
        IntPtr Keep(IntPtr p){memory.Add(p);return p;}
        IntPtr Text(string s){return Keep(Marshal.StringToHGlobalAnsi(s));}
        IntPtr Names(Definition.Port[] ports) {
            IntPtr[] strings=ports.Select(p=>Text(p.Name)).ToArray();
            IntPtr vector=Keep(Marshal.AllocHGlobal(IntPtr.Size*strings.Length));
            Marshal.Copy(strings,0,vector,strings.Length);
            return vector;
        }
        IntPtr Ids(Definition.Port[] ports) {
            int[] ids=ports.Select(p=>p.Id).ToArray();
            IntPtr vector=Keep(Marshal.AllocHGlobal(sizeof(int)*ids.Length));
            Marshal.Copy(ids,0,vector,ids.Length);
            return vector;
        }
        public void Initialize(Definition config) {
            const int batch=0,automatic=0,discrete=1,cpp=2,pipe=1,hold=0,simulinkLeads=0,zero=1;
            configure(Text(root+"\\"),IntPtr.Zero,Text(config.Model),Text(config.Model),
                config.InputCount,Names(config.Inputs),Ids(config.Inputs),
                config.OutputCount,Names(config.Outputs),Ids(config.Outputs),ref states,
                batch,automatic,discrete,0,0,IntPtr.Zero,cpp,Text("localhost"),Text(work),
                pipe,hold,hold,simulinkLeads,config.Pin,config.Pout,zero);
        }
        public void Conditions(){initial(0,IntPtr.Zero,ref states,0);}
        public int Outputs(double time,double[] u,double[] y) {
            int repartition=0;
            evaluate(time,y,IntPtr.Zero,u,ref repartition,1,0);
            return repartition;
        }
        public void Update(){commit();}
        public void Terminate(){stop();}
        public void Check(string operation) {
            // Follow the discrete example in AEI_proto.c. Inspect the solver MSG separately.
            Array.Clear(diagnostic,0,diagnostic.Length);
            int code=status(diagnostic);
            CheckResponse(operation,code,diagnostic);
        }
        internal static void CheckResponse(string operation,int code,byte[] diagnostic) {
            if(code==0 && diagnostic[0]==0)return;
            int size=Array.IndexOf(diagnostic,(byte)0);
            throw new InvalidOperationException("AEI_"+operation+" failed ("+code+"). "+
                Encoding.Default.GetString(diagnostic,0,Math.Min(1024,size<0?diagnostic.Length:size)));
        }
        public void Dispose(){
            foreach(IntPtr p in memory)Marshal.FreeHGlobal(p);
            memory.Clear();
        }
    }
}
