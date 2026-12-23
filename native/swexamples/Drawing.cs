using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        static IEnumerable<IView> Views(IDrawingDoc drawing){
            IView sheet=(IView)drawing.GetFirstView();
            Need(sheet!=null && drawing.GetSheetCount()==1,"single sheet required");
            for(var v=sheet.GetNextView() as IView;v!=null;v=v.GetNextView() as IView)yield return v;
        }
        static void SheetSize(IDrawingDoc draw){
            double w=0,h=0;
            ((ISheet)draw.GetCurrentSheet()).GetSize(ref w,ref h);
            Need(Near(w,.420) && Near(h,.297),"blank A3 landscape drawing template required");
        }
        void MakeDrawing(){
            var doc=Create(3);
            var drawing=(IDrawingDoc)doc;
            SheetSize(drawing);
            var sheet=(ISheet)drawing.GetCurrentSheet();
            var p=(double[])sheet.GetProperties2();
            Need(p!=null && p.Length>=8,"missing sheet properties");
            if(p[4]==0)sheet.SetProperties2((int)p[0],(int)p[1],1,1,true,p[5],p[6],p[7]!=0);
            Need(!Views(drawing).Any(),"drawing template contains views");
            string title=doc.GetTitle();
            var carrier=Open(Carrier);
            var standards=Items((object)carrier.GetModelViewNames()).Cast<string>().ToArray();
            trace("standard_views",standards);
            Need(standards.Length>=8,"missing standard views");
            string[] names={standards[1],standards[3],standards[5],standards[7]};
            int e=0;
            guard();
            Need(ReferenceEquals((object)sw.ActivateDoc3(title,false,2,ref e),doc) && e==0,"cannot reactivate drawing");
            double[] x={.113,.218,.113,.324},y={.196,.196,.100,.193};
            for(int i=0;i<names.Length;i++){
                Active(doc,true);
                trace("create_view",names[i]);
                IView v=drawing.CreateDrawViewFromModelView3(At(Carrier),names[i],x[i],y[i],0);
                Need(v!=null,"missing view "+names[i]);
                v.UseSheetScale=0;
                v.ScaleDecimal=i==3?.8:1;
                v.Position=new[]{x[i],y[i]};
            }
            Active(doc,true);doc.ClearSelection2(true);
            Need(drawing.ActivateView(""),"cannot activate sheet");
            Note(doc,"双轴承座    /    MR-01     ·     第一角法    |    尺寸单位 mm",.048,.272,.005);
            Note(doc,"等轴测    4 : 5",.306,.121,.0035);
            Note(doc,"主视图中心为原点，向右为 X 正向，向上为 Y 正向。",.048,.071,.0035);
            Note(doc,"底板 130 × 90 × 8，四角 C8。两处凸台外径 24，高 4。",.048,.061,.0035);
            Note(doc,"轴孔 2 × Ø10 贯通，中心 (±24, 0)。凸台与轴孔同心。",.048,.051,.0035);
            Note(doc,"安装孔 4 × Ø6 贯通，中心 (±54, ±34)。",.048,.041,.0035);
            Note(doc,"减重孔 2 × Ø16 贯通，中心 (0, ±22)。",.048,.031,.0035);
            Note(doc,"参考图    /    材料及公差未定，禁止据此加工。",.048,.018,.0035);
            Rebuild(doc);ReadSheet(doc,"built");
            Save(doc,Sheet);Save(doc,"Carrier.pdf");
            Seal(Sheet,"Carrier.pdf");
            doc=Open(Sheet);
            Results.Add(Sheet,ReadSheet(doc,"reopened"));
            CloseOwned();
        }
        static void Note(IModelDoc2 d,string text,double x,double y,double height){
            d.ClearSelection2(true);
            var n=d.InsertNote(text) as INote;
            Need(n!=null,"sheet note failed");
            var ann=(IAnnotation)n.GetAnnotation();
            var format=(ITextFormat)ann.GetTextFormat(0);
            format.CharHeight=height;
            Need(ann.SetTextFormat(0,false,format) && ann.SetPosition2(x,y,0),"cannot style or position note");
            d.ClearSelection2(true);
        }
        object ReadSheet(IModelDoc2 d,string phase){
            var drawing=(IDrawingDoc)d;
            SheetSize(drawing);
            var p=(double[])((ISheet)drawing.GetCurrentSheet()).GetProperties2();
            trace("sheet_properties",p);
            Need(p[4]!=0,"first angle projection required");
            var notes=Items((object)((IView)drawing.GetFirstView()).GetNotes()).Cast<INote>().Select(v=>v.GetText()).ToArray();
            trace("sheet_notes",notes);
            Need(notes.Any(n=>n.Contains("MR-01")) && notes.Any(n=>n.Contains("禁止据此加工")),"sheet note missing");
            var rows=Views(drawing).Select(v=>{
                var doc=(IModelDoc2)v.ReferencedDocument;
                var box=v.GetOutline() as double[];
                var view=new{name=v.GetName2(),orientation=v.GetOrientationName(),scale=v.ScaleDecimal,
                    model=doc==null?null:doc.GetPathName(),box};
                trace("view",view);
                Need(Eq(view.model,At(Carrier)) && box!=null && box.Length==4 && box.All(Job.Finite) &&
                    box[0]>.005 && box[1]>.005 && box[2]<.415 && box[3]<.292 &&
                    box[2]-box[0]>.009 && box[3]-box[1]>.009,"bad drawing bounds or reference");
                return view;
            }).ToArray();
            Need(rows.Length==4 && rows.Select(v=>v.orientation).Distinct().Count()==4 &&
                rows.Count(v=>Near(v.scale,1))==3 && rows.Count(v=>Near(v.scale,.8))==1,"wrong view count, orientations or scales");
            for(int i=0;i<rows.Length;i++)for(int j=0;j<i;j++){
                var a=rows[i].box;var b=rows[j].box;
                Need(a[0]>b[2] || b[0]>a[2] || a[1]>b[3] || b[1]>a[3],"overlapping drawing views");
            }
            return new{phase,first_angle=true,views=rows,notes};
        }
    }
}

