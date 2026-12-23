using System;
using System.Threading;
using SolidWorks.Interop.sldworks;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // A single external request owns its STA until the lease is returned.
    // This adapter has no document event subscriptions or live selection.
    internal sealed class CadSession : IDisposable {
        readonly SldWorks app;
        readonly int thread=Thread.CurrentThread.ManagedThreadId;
        bool disposed;
        internal CadSession(SldWorks app) {
            CadInput.Check(Thread.CurrentThread.GetApartmentState()==ApartmentState.STA,"External STA required");
            this.app=app;
        }
        internal void ThreadCheck() {
            CadInput.Check(!disposed && Thread.CurrentThread.ManagedThreadId==thread,
                           "Wrong CAD thread or disconnected session");
        }
        internal void Invalidate() { ThreadCheck(); } // No cross-request cache.
        internal D Execute(string op,D body,Func<bool> expired) {
            ThreadCheck();
            CadInput.Check(op=="inspect" || op=="batch" || op=="edit","Copy operations only");
            return new CopyEngine(app,this).Execute(op,body,expired);
        }
        public void Dispose() {
            if(disposed)return;
            ThreadCheck();
            disposed=true;
        }
    }
}
