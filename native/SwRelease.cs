using System;
using System.Diagnostics;
using System.IO;

namespace MechRunbook.Native {
    // The executable selected for this run establishes the expected revision.
    // Build recommendations do not determine which sessions can be used.
    internal sealed class SwRelease {
        internal const string Recommendations="SOLIDWORKS 2023 SP5 and 2024 SP4 are recommended. Other releases may be tried.";
        readonly string path;
        readonly Version version;

        static bool OfficialCompany(string company){
            // Match the complete company field. File metadata alone cannot
            // authenticate a digital signature or establish file provenance.
            return String.Equals(company,"Dassault Systèmes SolidWorks Corporation",StringComparison.OrdinalIgnoreCase)
                || String.Equals(company,"Dassault Systemes SolidWorks Corporation",StringComparison.OrdinalIgnoreCase);
        }

        internal SwRelease(string file,string company,bool prerelease,Version identity){
            if(!String.Equals(Path.GetFileName(file),"SLDWORKS.exe",StringComparison.OrdinalIgnoreCase)
                || !OfficialCompany(company)
                || prerelease || identity==null || identity.Major<=0 || identity.Build<0 || identity.Revision<0)
                throw new InvalidDataException("Expected a release SOLIDWORKS executable with vendor and file version");
            path=Path.GetFullPath(file);
            version=identity;
        }
        internal static SwRelease Read(string file){
            Job.Regular(file,false);
            var v=FileVersionInfo.GetVersionInfo(file);
            return new SwRelease(file,v.CompanyName,v.IsPreRelease,
                new Version(v.FileMajorPart,v.FileMinorPart,v.FileBuildPart,v.FilePrivatePart));
        }
        internal void VerifyImage(SwRelease running){
            if(running==null || !String.Equals(path,running.path,StringComparison.OrdinalIgnoreCase) ||
                version!=running.version)throw new InvalidDataException("SOLIDWORKS process image or file version changed");
        }
        internal void VerifyRevision(string reported){
            // ISldWorks.RevisionNumber reports major.service-pack.hotfix.
            // The fourth file-version component is a build identifier.
            if(!String.Equals(reported,version.ToString(3),StringComparison.Ordinal))
                throw new InvalidDataException("SOLIDWORKS session revision does not match its executable");
        }
    }
}
