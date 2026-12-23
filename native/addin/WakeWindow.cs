using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace MechRunbook.Live {
    // No work is encoded in a window message. A single-use ticket only wakes
    // the existing authenticated queue, and only its STA can call Pump.
    internal sealed class WakeWindow : NativeWindow, IDisposable {
        const int Wake=0x8000+0x319, Close=0x10;
        [DllImport("user32.dll",EntryPoint="PostMessageW",SetLastError=true)]
        static extern bool PostMessage(IntPtr window,int msg,IntPtr w,IntPtr l);
        readonly object sync=new object();
        readonly int owner=Thread.CurrentThread.ManagedThreadId;
        readonly BootLog log;
        Func<bool> pump;
        IntPtr hwnd,part1,part2;
        bool armed,stopped,inside;
        int posted,received,used,errors;
        internal WakeWindow(BootLog trace,Func<bool> dispatch) {
            if(Thread.CurrentThread.GetApartmentState()!=ApartmentState.STA || IntPtr.Size!=8)
                throw new InvalidOperationException("Owner STA required");
            log=trace;
            pump=dispatch;
            CreateHandle(new CreateParams{Parent=new IntPtr(-3),Style=0,ExStyle=0});
            hwnd=Handle;
            if(hwnd==IntPtr.Zero)throw new InvalidOperationException("No message window");
            log.Begin(BootStage.WakeReady);
        }
        // Caller holds the queue lock. PostMessage never waits for the STA.
        internal void Signal() {
            lock(sync) {
                if(stopped || armed)return;
                try {
                    var ticket=Guid.NewGuid().ToByteArray();
                    part1=new IntPtr(BitConverter.ToInt64(ticket,0));
                    part2=new IntPtr(BitConverter.ToInt64(ticket,8));
                    if(!PostMessage(hwnd,Wake,part1,part2))
                        throw new Win32Exception(Marshal.GetLastWin32Error());
                    armed=true;
                    posted++;
                } catch(Exception ex) {
                    if(Interlocked.Increment(ref errors)==1)log.Failed(BootStage.WakePost,ex);
                }
            }
        }
        protected override void WndProc(ref Message message) {
            if(message.Msg==Close){message.Result=IntPtr.Zero;return;}
            if(message.Msg!=Wake){base.WndProc(ref message);return;}
            message.Result=IntPtr.Zero;
            if(Thread.CurrentThread.ManagedThreadId!=owner)return;
            lock(sync) {
                if(stopped || !armed || message.HWnd!=hwnd ||
                   message.WParam!=part1 || message.LParam!=part2)return;
                armed=false;
                if(inside)return;
                inside=true;
            }
            try {
                if(++received==1)log.Begin(BootStage.FirstWake);
                if(pump())used++;
            } catch(Exception ex) {
                if(Interlocked.Increment(ref errors)==1)log.Failed(BootStage.WakePump,ex);
            } finally { inside=false; }
        }
        public void Dispose() {
            if(Thread.CurrentThread.ManagedThreadId!=owner)
                throw new InvalidOperationException("Owner STA required");
            lock(sync) {
                if(stopped)return;
                stopped=true;
                armed=false;
                pump=null;
                hwnd=IntPtr.Zero;
            }
            DestroyHandle();
            if(Handle!=IntPtr.Zero)throw new InvalidOperationException("Message window survived shutdown");
            log.WakeSummary(posted,received,used,errors);
            log.Begin(BootStage.WakeClosed);
        }
    }
}
