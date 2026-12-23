using System;
namespace MechRunbook.Native {
    // SW rotation in row order (local X,Y,Z in world coordinates), all distances in mm.
    internal sealed class Instance {
        public string Id,File;
        public double[] Origin,Rotation;
    }
    internal class SurfaceRef {
        public string Instance,Surface;
        public double[] Point,Direction;
        public double Radius,Length;
        public double? Area;
    }
    internal sealed class Face : SurfaceRef {
        public string Key,File;
        public bool ExteriorRim; // verified generated disk or radial cam sidewall
        public object Entity=null; // assembly-context IFace2 or IEdge, never serialized
    }
    internal sealed class Step {
        public string Id,Kind;
        public SurfaceRef A,B;
        public int Alignment; // 0 aligned, 1 opposed, 2 closest (cam follower)
        public double Distance,Min,Max,Numerator,Denominator,PitchDiameter;
        public bool Reverse,Flip;
    }
    internal sealed class State {
        public string Id,File,Name,Config;
        public bool Fixed;
        public int Constraint;
        public double[] Origin,Rotation;
    }
    internal class Observed {
        public string Id,Kind,First,Second,KeyA,KeyB;
        public bool Locked;
        public int Alignment;
        public double Distance,Min,Max,Numerator,Denominator;
        public bool Reverse,Flip;
    }
    // Keep existing evidence rows byte-compatible for the other mate kinds.
    internal sealed class RackObserved : Observed {
        public double PitchDiameter;
    }
    internal interface IEditPort {
        void OpenCopy(string path,Instance[] parts,string ground,System.Collections.Generic.Dictionary<string,string> names);
        void RemoveMate(string id);
    }
    internal interface IAssemblyPort {
        void Create(string folder); // blank assembly, no open docs. Parts already staged.
        void Insert(Instance spec,bool ground); // maintains active assembly, floats all except ground
        State[] Inventory(); // actual instances mapped by unique saved SW component name, paths local to current folder
        Face[] Faces(string instance); // real local geometry + assembly context; stable key even after reopen
        void Mate(Step step,Face a,Face b); // create feature, assign unique name, explicit rotation-lock policy
        void Rebuild();
        Observed[] List(); // real mates from document including count, errors, entity keys, lock, ratio, limits
        void Save(string assemblyPath);
        void Close(); // owned documents only, empty at end
        void Reopen(string assemblyPath); // fully resolved, refresh component map, recheck paths in new location
        int Interferences(); // initial only
    }
}
