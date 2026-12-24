using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using SolidWorks.Interop.sldworks;
using Fields=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string DriveHousing="DriveHousing.SLDPRT",DriveRotor="DriveRotor.SLDPRT";
        static readonly string[] ChangedParts=AxisParts.Select(f=>f==SM?DriveHousing:f==MS?DriveRotor:f).ToArray();
        string[] DrawingParts {get{return retrofit==null?AxisParts:ChangedParts;}}
        MotorFit retrofit;

        // This adapter family accepts a square four-hole face, a circular register
        // and a single-flat shaft. The shaft tip stops 0.2 mm short of the journal.
        internal sealed class MotorFit {
            internal readonly double Shaft,End,Start,Flat,FlatStart,Boss,BossHeight,Width,Height,Depth,Hole,HoleDepth,Pitch;
            internal readonly double HousingVolume,RotorVolume;
            internal readonly double[][] Holes;
            internal readonly string HousingHash,RotorHash,SourceHash;
            internal const double Wall=6,InsertDepth=9.7;
            internal double FaceZ {get{return -14.2-End;}}
            internal double StandX {get{return Width+3;}}
            internal double StandY {get{return Height+3;}}
            internal double Register {get{return Boss+.05;}}
            internal double ClearanceHole {get{return Hole+.2;}}
            internal double Bore {get{return Shaft+.02;}}
            internal double Key {get{return Flat+.02;}}
            static double Profile(double r,double x){
                return (Math.PI-Math.Acos(x/r))*r*r+x*Math.Sqrt(r*r-x*x);
            }
            internal double PlateVolume {get{return AxisVolume(BP)+Wall*(2*StandX*(StandY+33)-
                Math.PI*(Register*Register+4*ClearanceHole*ClearanceHole));}}
            internal double HubVolume {get{return AxisVolume(CP)+InsertDepth*(Math.PI*64-Profile(Bore,Key));}}
            static double Numeric(object x){
                Need(x is int || x is double,"fit number expected");
                double v=Convert.ToDouble(x,CultureInfo.InvariantCulture);
                Need(Job.Finite(v),"nonfinite motor parameter");
                return v;
            }
            static string Hash(Fields map,string field){
                var s=map[field] as string;
                Need(s!=null && Regex.IsMatch(s,@"\A[0-9a-f]{64}\z"),"invalid "+field);
                return s;
            }
            internal MotorFit(string text){
                var map=(Fields)StrictJson.Parse(text);
                Func<string,double> n=k=>Numeric(map[k]);
                Shaft=n("shaft_radius");End=n("shaft_end");Start=n("shaft_start");
                Flat=n("shaft_flat_x");FlatStart=n("shaft_flat_start");
                Boss=n("boss_radius");BossHeight=n("boss_height");
                Width=n("half_width");Height=n("half_height");Depth=n("body_depth");
                Hole=n("hole_radius");HoleDepth=n("hole_depth");Pitch=n("hole_pitch");
                Holes=((object[])map["holes_xy"]).Cast<object[]>().Select(t=>t.Select(Numeric).ToArray()).ToArray();
                HousingHash=Hash(map,"housing_sha256");RotorHash=Hash(map,"rotor_sha256");
                SourceHash=Hash(map,"source_sha256");
                HousingVolume=n("housing_volume_mm3");RotorVolume=n("rotor_volume_mm3");
                Need(Shaft>=1 && Shaft<7.5 && Flat>=.5 && Flat<Shaft-.05 && End>17 && End<=45 &&
                    Start>0 && Near(Start,BossHeight) && FlatStart>Start && FlatStart<End-10 &&
                    Boss>=Shaft+1 && BossHeight<Wall && Depth>HoleDepth && Depth<120 &&
                    Width<50 && Height<32 && Width>Pitch/2+ClearanceHole && Height>Pitch/2+ClearanceHole &&
                    Hole>=.5 && Hole<4 && HoleDepth>0 && Pitch/Math.Sqrt(2)>Register+ClearanceHole+1 &&
                    Register+1<Math.Min(StandX,StandY),"motor outside adapter envelope");
                Need(Holes.Length==4 && Holes.All(p=>p.Length==2),"four XY pairs required");
                foreach(int i in new[]{-1,1})foreach(int j in new[]{-1,1})
                    Need(Holes.Count(p=>Near(p[0],i*Pitch/2) && Near(p[1],j*Pitch/2))==1,"invalid hole pattern");
                double rotor=Math.PI*Shaft*Shaft*(FlatStart-Start)+Profile(Shaft,Flat)*(End-FlatStart);
                Need(Near(rotor,RotorVolume,.02) && HousingVolume>0 && HousingVolume<=4*Width*Height*(Depth+BossHeight),
                    "inconsistent motor volumes");
            }
        }

        void AdaptPlate(){
            var d=AxisEditableCopy(BP);
            var m=retrofit;
            // The one millimetre overlap fuses the new upright to the existing
            // base. The original top surface is at y=-33, and z0 is at -86.
            Sketch(d,"MR_Mount",s=>{
                Block(s,-m.StandX,m.StandX,-34,m.StandY);
                Circle(s,0,0,m.Register);
                foreach(var p in m.Holes)Circle(s,p[0],p[1],m.ClearanceHole);
            },MotorFit.Wall,false,false,m.FaceZ+86);
            CheckVolume(d,m.PlateVolume);
            AxisReseal(d,BP);
        }
        void AdaptHub(){
            var d=AxisEditableCopy(CP);
            var m=retrofit;
            // Add material only on the motor side. The screw end retains its
            // original 16 mm bore. The flat is clocked in the positive X direction.
            Sketch(d,"MR_SplitBore",s=>{
                Circle(s,0,0,9);
                double x=m.Key*.001,r=m.Bore*.001,y=Math.Sqrt(r*r-x*x);
                Need(s.Create3PointArc(x,y,0,x,-y,0,-r,0,0)!=null &&
                    s.CreateLine(x,-y,0,x,y,0)!=null,"D profile creation failed");
            },MotorFit.InsertDepth);
            CheckVolume(d,m.HubVolume);
            AxisReseal(d,CP);
        }
        void CheckVolume(IModelDoc2 d,double target){
            Rebuild(d);
            var b=Body(d);
            double volume=((double[])b.GetMassProperties(1))[3]*1e9;
            trace("retrofit_volume",new{doc=d.GetTitle(),faces=b.GetFaceCount(),volume,target});
            Need(Near(volume,target,.05),"modified or imported body volume mismatch");
        }

        // Use only the B-rep of the neutral file. A fresh feature from the
        // temporary Parasolid body has no dependency on a STEP file, even when
        // the user's session defaults to 3D Interconnect. No global toggle is set.
        IBody2 ImportSolid(string file,double target){
            guard();VerifyBytes();
            Need(sw.GetDocumentCount()==0 && artifacts.ContainsKey(file),"isolated STEP input required");
            string path=At(file);
            bool interconnect=sw.GetUserPreferenceToggle(691);
            int e=0;
            trace("retrofit_import_request",new{file,interconnect,hash=artifacts[file]});
            object options=sw.GetImportFileData(path);
            var d=(IModelDoc2)sw.LoadFile4(path,"r",options,ref e);
            guard();
            trace("retrofit_import",new{file,e,docs=sw.GetDocumentCount(),model=d==null?null:d.GetPathName()});
            Need(d!=null && d.GetType()==1 && sw.GetDocumentCount()==1 &&
                (String.IsNullOrEmpty(d.GetPathName()) || Eq(Path.GetDirectoryName(d.GetPathName()),dir)),
                "expected an isolated imported part");
            created.Add(d);
            Active(d);
            Need(e==0 && sw.GetUserPreferenceToggle(691)==interconnect,"STEP failed or import preference changed");
            CheckVolume(d,target);
            var body=(IBody2)Body(d).Copy();
            Need(body!=null && body.IsTemporaryBody() && body.GetType()==0,"temporary body copy failed");
            CloseOwned();VerifyBytes();
            return body;
        }
        void ConvertMotorPart(ExampleModels imports,string file,string step,double target,double density,string role,double[] color){
            var body=imports.ImportSolid(step,target);
            var d=Create(1);
            var feature=((IPartDoc)d).CreateFeatureFromBody3(body,false,1) as IFeature;
            Healthy(feature);
            feature.Name="MR_ImportedSolid";
            var ext=(IModelDocExtension)d.Extension;
            bool set=ext.SetUserPreferenceDouble(7,0,density);
            double read=ext.GetUserPreferenceDouble(7,0);
            trace("axis_density",new{file,density,set,read});
            Need(Near(read,density),"unable to assign part density");
            AxisProperty(d,"MR_Density_kg_m3",density.ToString("G",CultureInfo.InvariantCulture));
            AxisProperty(d,"MR_Role",role);
            AxisProperty(d,"MR_SourceSHA256",retrofit.SourceHash);
            AxisProperty(d,"MR_StepSHA256",imports.artifacts[step]);
            d.MaterialPropertyValues=color.Concat(new[]{.35,.72,.45,.35,0,0}).ToArray();
            CheckVolume(d,target);
            Save(d,file);Seal(file);
            d=Open(file);CheckVolume(d,target);CheckStandalone(d,file);
            CloseOwned();VerifyBytes();
        }
        void CheckStandalone(IModelDoc2 d,string file){
            var ext=(IModelDocExtension)d.Extension;
            var refs=Items((object)ext.GetDependencies(false,false,false,true,true));
            var auxiliary=d.ListAuxiliaryExternalFileReferencesCount();
            var external=ext.ListExternalFileReferencesCount();
            trace("retrofit_links",new{file,refs,auxiliary,external});
            Need(refs.Length==0 && auxiliary==0 && external==0 &&
                AxisText(d,"MR_SourceSHA256")==retrofit.SourceHash &&
                AxisText(d,"MR_StepSHA256")== (file==DriveRotor?retrofit.RotorHash:retrofit.HousingHash),
                "wrong or linked motor part "+file);
        }
        object AdaptedPart(IComponent2 c){
            string file=Path.GetFileName(c.GetPathName());
            if(file!=BP && file!=CP && file!=DriveHousing && file!=DriveRotor)return AxisReadPart(c);
            var d=(IModelDoc2)c.GetModelDoc2();
            bool rotor=file==DriveRotor,housing=file==DriveHousing;
            if(rotor || housing)CheckStandalone(d,file);
            var b=Body(d);
            double density=AxisNumber(d,"MR_Density_kg_m3");
            var mass=(double[])b.GetMassProperties(density);
            var pose=Pose(c);
            var motion=AxisText(d,"MR_Role");
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(b,i)).ToArray();
            var features=Features(d).Where(f=>f.Name.StartsWith("MR_",StringComparison.Ordinal) &&
                !f.Name.EndsWith("_Profile",StringComparison.Ordinal)).ToArray();
            foreach(var f in features)Healthy(f);
            double vol=rotor?retrofit.RotorVolume:housing?retrofit.HousingVolume:file==CP?retrofit.HubVolume:retrofit.PlateVolume;
            double iz=mass[8]+mass[5]*(mass[0]*mass[0]+mass[1]*mass[1]);
            var row=new{id=c.Name2,file,motion,pose,dimensions_mm=spans,diameter_mm=rotor?2*retrofit.Shaft:file==CP?28:0,
                length_mm=spans[2],density_kg_m3=density,volume_mm3=mass[3]*1e9,mass_kg=mass[5],
                inertia_kg_m2=motion=="rotary"?iz:mass[8],body_properties_si=mass,features=features.Select(f=>f.Name).ToArray(),
                document_density_kg_m3=((IModelDocExtension)d.Extension).GetUserPreferenceDouble(7,0)};
            trace("axis_part",row);
            Need(features.Length==(rotor || housing?1:2) && mass.All(Job.Finite) &&
                Near(row.volume_mm3,vol,.05) && Near(mass[5],mass[3]*density,1e-8) &&
                iz>0 && spans.All(v=>v>0) && Near(density,rotor?7850:housing?4100:2700) &&
                motion==(rotor || file==CP?"rotary":"fixed"),"adapted part mismatch "+file);
            return row;
        }
    }
}
