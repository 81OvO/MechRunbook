using System;
using System.IO;
using System.Linq;
using System.Globalization;
using SolidWorks.Interop.sldworks;
using Dimensions=System.Collections.Generic.Dictionary<string,double>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        object FormDrawing(bool verify,Dimensions q){
            const string title="参数化成形样件";
            var scales=new[]{q["bend_out"]+q["bend_radius"]+q["bend_diameter"]/2<=66?1:.5,2,
                q["loft_length"]<=100?.5:1.0/3,q["skin_length"]<=100?.5:1.0/3};
            var projections=new[]{1,3,7,7};
            if(!verify){
                var page=Create(3);
                var dw=(IDrawingDoc)page;
                SheetSize(dw);
                Need(!Views(dw).Any(),"use an empty A3 template");
                var s=(ISheet)dw.GetCurrentSheet();
                var p=(double[])s.GetProperties2();
                s.SetProperties2((int)p[0],(int)p[1],1,1,true,p[5],p[6],p[7]!=0);
                dw.AutomaticViewUpdate=true;
                AxisProperty(page,"MR_DrawingNo","MR-P20");
                AxisProperty(page,"MR_DrawingName",title);
                dw.EditTemplate();
                try{
                    foreach(var n in Items((object)((IView)dw.GetFirstView()).GetNotes()).Cast<INote>()){
                        if(n.PropertyLinkedText=="$PRPSHEET:\"代号\"")n.PropertyLinkedText="$PRP:\"MR_DrawingNo\"";
                        if(n.PropertyLinkedText=="$PRPSHEET:\"名称\"")n.PropertyLinkedText="$PRP:\"MR_DrawingName\"";
                        if(n.PropertyLinkedText=="$PRPSHEET:\"质量\"")n.PropertyLinkedText="—";
                    }
                }finally{dw.EditSheet();}
                Active(page,true);
                var pageName=page.GetTitle();
                var placed=new IView[4];
                for(int i=0;i<4;i++){
                    var doc=Open(FormParts[i]);
                    var names=Items((object)doc.GetModelViewNames()).Cast<string>().ToArray();
                    guard();int e=0;
                    Need(names.Length>=8 && ReferenceEquals(sw.ActivateDoc3(pageName,false,2,ref e),page) && e==0,
                        "lost forms sheet");
                    placed[i]=AxisPlaceView(page,FormParts[i],names[projections[i]],i%2==0?.090:.272,i<2?.215:.117,scales[i]);
                }
                Rebuild(page);s.SetScale(1,1,false,false);
                s.CustomPropertyView=placed[0].GetName2();
                Need(dw.ActivateView(""),"return to sheet");
                Note(page,"MR-P20      /      参数化成形样件      ·      几何复核",.035,.278,.0056);
                Note(page,"单位    mm      /      第一角法",.319,.277,.0038);
                Func<string,string> mm=k=>q[k].ToString("0.#",CultureInfo.InvariantCulture);
                Func<int,string> scale=i=>scales[i]==2?"2:1":scales[i]==1?"1:1":scales[i]==.5?"1:2":"1:3";
                Note(page,"01    圆截面扫描",.151,.241,.0044);
                Note(page,"正视    "+scale(0),.151,.227,.0036);
                Note(page,"直径    "+mm("bend_diameter")+"      弯曲半径    "+mm("bend_radius"),.151,.212,.0036);
                Note(page,"直段    "+mm("bend_in")+"  /  "+mm("bend_out"),.151,.200,.0036);
                Note(page,"转角    90°",.151,.188,.0036);
                Note(page,"02    螺旋切除",.327,.241,.0044);
                Note(page,"侧视    "+scale(1),.327,.227,.0036);
                Note(page,"外径    "+mm("thread_diameter")+"      螺距    "+mm("thread_pitch"),.327,.212,.0036);
                Note(page,"单头    /    圆弧牙底",.327,.200,.0036);
                Note(page,"非标准牙型",.327,.188,.0036);
                for(int i=2;i<4;i++){
                    double x=i==2?.151:.327;
                    string prefix=i==2?"loft_":"skin_";
                    Note(page,i==2?"03    偏心放样":"04    开口曲面",x,.143,.0044);
                    Note(page,"等轴测    "+scale(i),x,.129,.0036);
                    Note(page,"轴向长度    "+mm(prefix+"length"),x,.114,.0036);
                    Note(page,"出口偏置    X +"+mm(prefix+"offset"),x,.102,.0036);
                    Note(page,i==2?"三截面    /    实体":"三截面    /    无端盖",x,.090,.0036);
                }
                Note(page,"技术说明",.035,.063,.0041);
                Note(page,"1    样件各自独立。尺寸为建模输入值，改参后应重新生成本图。",.035,.050,.0036);
                Note(page,"2    03、04 采用非对称七边形截面，出口沿 Y 偏置 +5。",.035,.039,.0036);
                Note(page,"3    用于几何复核，未规定公差、材料与配合，禁止据此加工。",.035,.028,.0036);
                Rebuild(page);
                Save(page,FormSheet);Seal(FormSheet);
            }
            var d=AxisOpenSheet(FormSheet,true);
            var draw=(IDrawingDoc)d;
            SheetSize(draw);Rebuild(d);
            var sheet=(ISheet)draw.GetCurrentSheet();
            var props=(double[])sheet.GetProperties2();
            var docs=Items((object)sw.GetDocuments()).Cast<IModelDoc2>().ToArray();
            var loaded=docs.Select(m=>m.GetPathName()).ToArray();
            var views=Views(draw).Select(v=>{
                var model=(IModelDoc2)v.ReferencedDocument;
                var names=Items((object)model.GetModelViewNames()).Cast<string>().ToArray();
                return new{name=v.GetName2(),standard=Array.IndexOf(names,v.GetOrientationName()),
                    scale=v.ScaleDecimal,box=(double[])v.GetOutline(),reference=v.GetReferencedModelName(),
                    model=model.GetPathName(),visible=v.GetVisible(),stale=v.IsModelOutOfDate(),config=v.ReferencedConfiguration};
            }).ToArray();
            var notes=Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()
                .Select(v=>new{text=v.GetText(),source=v.PropertyLinkedText}).ToArray();
            var data=new{verify,loaded,props,views,notes,sheet.CustomPropertyView,d.LengthUnit};
            trace("form_sheet",data);
            Need(docs.All(Owned) && props[4]!=0 && Near(props[2]/props[3],1) && d.LengthUnit==0 &&
                views.Length==4 && Enumerable.Range(0,4).All(i=>views.Any(v=>Eq(v.model,At(FormParts[i])) &&
                    Eq(v.reference,v.model) && v.visible && !v.stale && v.standard==projections[i] &&
                    Near(v.scale,scales[i]) && v.box.Length==4 && v.box.All(Job.Finite))) &&
                notes.Any(v=>v.text==title) && notes.Any(v=>v.text=="MR-P20") &&
                notes.Any(v=>v.text.Contains("禁止据此加工")),"invalid form sheet");
            if(!verify){AxisPublish(d,FormSheet,FormPdf);Seal(FormPdf);}
            return data;
        }
    }
}
