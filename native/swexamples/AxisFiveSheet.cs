using System;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        void FiveSheet(bool verify){
            const string drawingName="平面五杆机构";
            if(!verify){
                var page=Create(3);
                var dw=(IDrawingDoc)page;
                SheetSize(dw);
                Need(!Views(dw).Any(),"use an empty A3 template");
                var s=(ISheet)dw.GetCurrentSheet();
                var p=(double[])s.GetProperties2();
                s.SetProperties2((int)p[0],(int)p[1],1,1,true,p[5],p[6],p[7]!=0);
                dw.AutomaticViewUpdate=true;
                AxisProperty(page,"MR_DrawingNo","MR-F05");
                AxisProperty(page,"MR_DrawingName",drawingName);
                dw.EditTemplate();
                try{
                    foreach(var n in Items((object)((IView)dw.GetFirstView()).GetNotes()).Cast<INote>()){
                        if(n.PropertyLinkedText=="$PRPSHEET:\"代号\"")n.PropertyLinkedText="$PRP:\"MR_DrawingNo\"";
                        if(n.PropertyLinkedText=="$PRPSHEET:\"名称\"")n.PropertyLinkedText="$PRP:\"MR_DrawingName\"";
                    }
                }finally{dw.EditSheet();}
                Active(page,true);
                var title=page.GetTitle();
                var doc=Open(FiveTop);
                var names=Items((object)doc.GetModelViewNames()).Cast<string>().ToArray();
                guard();int e=0;
                Need(names.Length>=8 && ReferenceEquals(sw.ActivateDoc3(title,false,2,ref e),page) && e==0,"lost five-bar sheet");
                var v=AxisPlaceView(page,FiveTop,names[1],.119,.173,1);
                AxisPlaceView(page,FiveTop,names[3],.241,.173,1);
                AxisPlaceView(page,FiveTop,names[7],.342,fiveDelivery?.142:.199,.5);
                Rebuild(page);
                s.SetScale(1,1,false,false);
                s.CustomPropertyView=v.GetName2();
                if(fiveDelivery)AxisBill(page,v,null,"MR_Role");
                Need(dw.ActivateView(""),"return to sheet");
                Note(page,"MR-F05     /     双输入平面五杆机构     ·     装配与运动简图",.036,.278,.0056);
                Note(page,"正视图    1:1",.101,.089,.0036);
                Note(page,"左视图    1:1",.224,.089,.0036);
                Note(page,"等轴测    1:2",.324,fiveDelivery?.081:.142,.0036);
                if(fiveDelivery){
                    Note(page,"机构参数    /    mm       固定轴距    120       曲柄中心距    40       连杆中心距    100",.037,.075,.0037);
                }else{
                    Note(page,"机构参数     /     mm",.288,.119,.0042);
                    Note(page,"固定轴距    120       曲柄中心距    40",.288,.107,.0037);
                    Note(page,"连杆中心距    100    初角    30° / 150°",.288,.097,.0037);
                }
                Note(page,"装配说明",.037,.064,.0042);
                Note(page,"1    两侧曲柄位于柔性子装配内。上层两连杆在输出轴处闭合。",.037,.052,.0037);
                Note(page,"2    角度以正视图水平向右为零，逆时针为正。图示为上交点构型。",.037,.041,.0037);
                Note(page,"3    仅供运动关系复核。省略紧固、防脱与润滑结构，禁止据此加工。",.037,.030,.0037);
                Rebuild(page);
                Save(page,FiveDrawing);Seal(FiveDrawing);
            }
            var d=AxisOpenSheet(FiveDrawing,true);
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
            trace("five_sheet",data);
            Need(docs.All(Owned) && props[4]!=0 && Near(props[2]/props[3],1) && d.LengthUnit==0 &&
                views.Length==3 && views.Select(v=>v.standard).OrderBy(k=>k).SequenceEqual(new[]{1,3,7}) &&
                views.All(v=>Eq(v.model,At(FiveTop)) && Eq(v.reference,v.model) && v.visible && !v.stale &&
                    Near(v.scale,v.standard==7?.5:1) && v.box.Length==4 && v.box.All(Job.Finite)) &&
                notes.Any(v=>v.text==drawingName) && notes.Any(v=>v.text=="MR-F05") &&
                notes.Any(v=>v.text.Contains("禁止据此加工")),"invalid five-bar sheet");
            fiveData.Add("sheet",data);
            if(fiveDelivery)FiveBill(d,Views(draw).Single(v=>v.GetName2()==sheet.CustomPropertyView));
            if(!verify){AxisPublish(d,FiveDrawing,FivePdf);Seal(FivePdf);}
        }
    }
}
