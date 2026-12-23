using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.ComponentModel;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
  // Use only a handle retained by the creator or independently verified in
  // the private Job. Never reacquire a process by PID during/after shutdown.
  internal static class ExitWatch {
    const uint WAIT_OBJECT_0=0, WAIT_TIMEOUT=258, STILL_ACTIVE=259;
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern uint WaitForSingleObject(IntPtr process,uint millis);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetProcessTimes(IntPtr process,out long created,out long exited,out long kernel,out long user);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetExitCodeProcess(IntPtr process,out uint code);

    internal static bool Running(Process process,uint millis=0) {
        uint result=WaitForSingleObject(process.Handle,millis);
        if(result!=WAIT_TIMEOUT && result!=WAIT_OBJECT_0)throw new Win32Exception(Marshal.GetLastWin32Error());
        return result==WAIT_TIMEOUT;
    }
    internal static bool ValidTimes(long expected,long created,long exited) {
        return created>0 && created==expected && exited>=created && exited<=DateTime.MaxValue.ToFileTimeUtc();
    }
    internal static bool Observe(D data,Process process,string key,uint millis) {
        data[key+"_exit_confirmed"]=false;
        data[key+"_exit_utc"]=data[key+"_exit_hex"]=data[key+"_exit_code"]=null;
        try {
            var handle=process.Handle;
            uint result=WaitForSingleObject(handle,millis);
            int error=Marshal.GetLastWin32Error();
            data[key+"_wait_result"]=result;
            if(result==WAIT_TIMEOUT){data[key+"_exit_reason"]="wait_timeout";return false;}
            if(result!=WAIT_OBJECT_0)throw new Win32Exception(error);
            long creation,exit,kernel,user;
            if(!GetProcessTimes(handle,out creation,out exit,out kernel,out user))throw new Win32Exception(Marshal.GetLastWin32Error());
            long expected=process.StartTime.ToUniversalTime().ToFileTimeUtc();
            if(!ValidTimes(expected,creation,exit)){data[key+"_exit_reason"]="invalid_process_times";return false;}
            uint code;
            if(!GetExitCodeProcess(handle,out code))throw new Win32Exception(Marshal.GetLastWin32Error());
            if(code==STILL_ACTIVE){data[key+"_exit_reason"]="still_active";return false;}
            data[key+"_exit_utc"]=DateTime.FromFileTimeUtc(exit).ToString("o");
            data[key+"_exit_code"]=unchecked((int)code);
            data[key+"_exit_hex"]="0x"+code.ToString("X8");
            data[key+"_exit_confirmed"]=true;
            data[key+"_exit_reason"]="signaled_and_timed";
            return true;
        } catch(Exception ex) {
            data[key+"_exit_reason"]=ex.GetType().Name+": "+ex.Message;
            return false;
        }
    }
  }
}
