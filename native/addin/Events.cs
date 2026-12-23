using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Live {
    // No += on COM sources, no generated event providers and no finalizer.
    // The server sees the SDK's actual source IID, including all its DISPIDs.
    internal sealed class EventBinding : IDisposable {
        readonly int thread=Thread.CurrentThread.ManagedThreadId;
        readonly BootLog log;
        readonly string kind;
        Func<int> invalidate,idle;
        Action<EventBinding> destroyed;
        // ocidl.h IConnectionPointContainer / IConnectionPoint. Use each returned
        // interface reference exactly once. Never enter the shared RCW cache for
        // a connection point, even if its COM identity equals the source's.
        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        delegate int FindPoint(IntPtr container,ref Guid iid,out IntPtr point);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        delegate int GetIID(IntPtr point,out Guid iid);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        delegate int Subscribe(IntPtr point,IntPtr sink,out uint cookie);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        delegate int Unsubscribe(IntPtr point,uint cookie);
        static T Slot<T>(IntPtr self,int slot) where T:class {
            if(self==IntPtr.Zero)throw new InvalidCastException("Missing COM interface");
            var method=Marshal.ReadIntPtr(Marshal.ReadIntPtr(self),slot*IntPtr.Size);
            return (T)(object)Marshal.GetDelegateForFunctionPointer(method,typeof(T));
        }
        static void Check(int hr) {
            if(hr<0)Marshal.ThrowExceptionForHR(hr,new IntPtr(-1));
        }
        IntPtr point;
        uint cookie;
        bool live;
        internal EventBinding(object source,string kind,BootLog log,Func<int> change,
                              Func<int> pump,Action<EventBinding> remove) {
            this.log=log;
            this.kind=kind;
            invalidate=change;
            idle=pump;
            destroyed=remove;
            object sink;
            Guid iid;
            if(kind=="app"){sink=new AppSink(this);iid=typeof(DSldWorksEvents).GUID;}
            else if(kind=="assembly"){sink=new AssemblySink(this);iid=typeof(DAssemblyDocEvents).GUID;}
            else if(kind=="part"){sink=new PartSink(this);iid=typeof(DPartDocEvents).GUID;}
            else throw new ArgumentException("unknown event type");
            try {
                IntPtr container=Marshal.GetComInterfaceForObject(source,typeof(IConnectionPointContainer));
                try {
                    IntPtr found;
                    Check(Slot<FindPoint>(container,4)(container,ref iid,out found));
                    point=found;
                } finally { Marshal.Release(container); }
                Guid observed;
                Check(Slot<GetIID>(point,3)(point,out observed));
                if(iid!=observed)throw new InvalidCastException("Unexpected connection point IID");
                IntPtr unknown=Marshal.GetIUnknownForObject(sink);
                try { Check(Slot<Subscribe>(point,5)(point,unknown,out cookie)); }
                finally { Marshal.Release(unknown); }
                live=true;
                log.Connection(kind,"advise",null);
            } catch(Exception ex) {
                log.Connection(kind,"advise",ex);
                Free();
                throw;
            }
        }
        bool Active() {
            if(!live)return false;
            if(thread==Thread.CurrentThread.ManagedThreadId)return true;
            log.Connection(kind,"thread",new InvalidOperationException());
            return false;
        }
        internal int Idle(){return Active() && idle!=null ? idle() : 0;}
        internal int Invalidate(){return Active() ? invalidate() : 0;}
        internal int Destroy(){
            if(!Active())return 0;
            invalidate();
            var remove=destroyed;
            if(remove!=null)remove(this);
            return 0;
        }
        void Free() {
            var owned=point;
            point=IntPtr.Zero;cookie=0;
            invalidate=null; idle=null; destroyed=null;
            // Balance only the private out-parameter from FindConnectionPoint.
            // Never release the application or a document/source RCW.
            if(owned!=IntPtr.Zero) {
                try { Marshal.Release(owned); }
                catch(Exception ex) { log.Connection(kind,"release",ex);throw; }
            }
        }
        public void Dispose(){
            if(!live)return;
            if(thread!=Thread.CurrentThread.ManagedThreadId)throw new InvalidOperationException("Owner STA required");
            live=false;
            try {
                Check(Slot<Unsubscribe>(point,6)(point,cookie));
                log.Connection(kind,"unadvise",null);
            } catch(Exception ex) {
                log.Connection(kind,"unadvise",ex);
                throw;
            } finally {Free();}
        }
    }
}
