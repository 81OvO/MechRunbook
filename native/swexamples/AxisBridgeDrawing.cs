using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // Design-review intent only. A is the support face, B-B is an axial
        // section, and the thickness tolerance is a native reference dimension.
        const string BridgeGtolXml="<GtolFrame><ToleranceSymbol>IGTOL-PARA</ToleranceSymbol>"+
            "<ToleranceRangeInfo><PrimaryToleranceValue>0.04</PrimaryToleranceValue></ToleranceRangeInfo>"+
            "<DatumCompartment><DatumDetail><DatumLetter>A</DatumLetter></DatumDetail></DatumCompartment></GtolFrame>";
        IView BridgeSection(IModelDoc2 d,IView parent,bool assembly,bool fasteners=false){
            Active(d,true);
            var drawing=(IDrawingDoc)d;
            Need(drawing.ActivateView(parent.GetName2()),"open axial section parent");
            d.ClearSelection2(true);
            var sm=(ISketchManager)d.SketchManager;
            double h=(bridge.W/2+8)*.001,offset=fasteners?bridge.X*.001:0;
            ISketchSegment line;
            bool db=sm.AddToDB;
            try{sm.AddToDB=true;line=(ISketchSegment)sm.CreateLine(offset,-h,0,offset,h,0);}
            finally{sm.AddToDB=db;}
            d.ClearSelection2(true);
            Need(line!=null && line.Select4(false,null),"select axial section line");
            // Keep the fastener cut above the lower notes and to the
            // left of the A3 title block. The B section stays on its axis.
            double x=fasteners?.1855:assembly?.207:.366,y=fasteners?.056:assembly?(bridge.Bolted?.123:.108):.197;
            var v=drawing.CreateSectionViewAt5(x,y,0,fasteners?"C":"B",1|8,null,0) as IView;
            Need(v!=null && v.Type==2,"native axial section failed");
            var cut=(IDrSection)v.GetSection();
            cut.SetAutoHatch(true);
            if((v.GetAlignment()&2)!=0)v.RemoveAlignment();
            if(fasteners)v.ScaleDecimal=.35;
            v.Position=new[]{x,y};
            d.ClearSelection2(true);
            trace("bridge_section",new{name=v.GetName2(),label=cut.GetLabel(),box=v.GetOutline(),h});
            return v;
        }
        static IEdge BridgeEdge(IModelDoc2 part,int axis,double x,double y,double z){
            double[] a={x,y,z};
            return Items((object)Body(part).GetEdges()).Cast<IEdge>()
                .Where(edge=>((ICurve)edge.GetCurve()).IsLine())
                .Single(edge=>{
                    var p=(double[])edge.GetCurveParams2();
                    return Math.Abs(p[axis]-p[axis+3])>1e-5 &&
                        Enumerable.Range(0,3).All(i=>i==axis || (Near(1000*p[i],a[i]) && Near(1000*p[i+3],a[i])));
                });
        }
        void BridgeTolerance(IModelDoc2 d,IView side){
            var display=Items((object)side.GetDisplayDimensions()).Cast<IDisplayDimension>().Single();
            var dim=(IDimension)display.GetDimension2(0);
            var tol=(IDimensionTolerance)dim.Tolerance;
            tol.Type=2;
            bool set=tol.SetValues(-.00005,.00005);
            // Keep the value and bilateral tolerance outside the witness
            // lines, including when the first issue is a thin plate.
            display.CenterText=false;
            var annotation=(IAnnotation)display.GetAnnotation();
            BridgeCheck(annotation.SetPosition2(.249,.127,0),"thickness annotation placement");
            d.ClearSelection2(true);
            trace("bridge_thickness_tolerance",new{set,dim.FullName,tol.Type,min=tol.GetMinValue(),max=tol.GetMaxValue()});
            BridgeCheck(set && tol.Type==2,"native thickness tolerance");
        }
        bool BridgeSelectEdge(IModelDoc2 d,IView v,IEdge edge){
            Active(d,true);d.ClearSelection2(true);
            return ((IDrawingDoc)d).ActivateView(v.GetName2()) && v.SelectEntity(edge,false) &&
                ((ISelectionMgr)d.SelectionManager).GetSelectedObjectCount2(-1)==1;
        }
        void BridgeSymbols(IModelDoc2 d,IView side,IEdge underside,IEdge upper){
            // The historical and 2022+ GTol formats have different setters.
            // Keep creation results and re-read native attachments after save.
            bool datum=false,parallel=false,finish=false;
            if(BridgeSelectEdge(d,side,underside)){
                var tag=d.InsertDatumTag2() as IDatumTag;
                if(tag!=null){
                    tag.SetLabel("A");
                    var a=(IAnnotation)tag.GetAnnotation();
                    bool positioned=a.SetPosition2(bridge.Bolted?.261:.253,.205,0);
                    datum=tag.GetLabel()=="A";
                    trace("bridge_datum",new{positioned,label=tag.GetLabel(),position=a.GetPosition()});
                }
            }
            if(BridgeSelectEdge(d,side,upper)){
                var g=d.InsertGtol() as IGtol;
                if(g!=null){
                    int format=g.GetFormat();
                    if(format==2){
                        if(g.GetFrameCount()==0)g.AddFrame();
                        var frame=g.GetFrameCount()>0?g.GetFrame(1) as IGtolFrame:null;
                        if(frame!=null)parallel=frame.SetSymbolXml(BridgeGtolXml);
                    }else if(format==1){
                        g.SetFrameSymbols2(1,"<IGTOL-PARA>",false,"",false,"","","","");
                        parallel=g.SetFrameValues2(1,"0.04","","A","","");
                    }
                    var a=(IAnnotation)g.GetAnnotation();
                    bool positioned=a.SetPosition2(.310,.219,0);
                    trace("bridge_parallel",new{format,parallel,positioned,position=a.GetPosition()});
                }
            }
            if(BridgeSelectEdge(d,side,upper)){
                var sf=(ISFSymbol)((IModelDocExtension)d.Extension).InsertSurfaceFinishSymbol3(
                    1,1,.314,.167,0,0,1,"","","","","Ra 1.6","","");
                if(sf!=null){
                    var a=(IAnnotation)sf.GetAnnotation();
                    bool positioned=a.SetPosition2(.314,.167,0);
                    finish=sf.IsAttached();
                    trace("bridge_finish",new{positioned,finish,position=a.GetPosition()});
                }
            }
            d.ClearSelection2(true);
            BridgeRecord("annotation_insert",new{datum,parallel,finish});
            BridgeCheck(datum && parallel && finish,"native datum, parallelism or surface finish insertion");
        }
        static IEdge BridgeRound(IModelDoc2 model,double x,double y,double z,double dia){
            return Items((object)Body(model).GetEdges()).Cast<IEdge>().Single(e=>{
                var c=(ICurve)e.GetCurve();
                if(!c.IsCircle())return false;
                var p=(double[])c.CircleParams;
                return Near(1000*p[0],x) && Near(1000*p[1],y) && Near(1000*p[2],z) && Near(2000*p[6],dia);
            });
        }
        void BridgeHoleDimensions(IModelDoc2 d,IModelDoc2 model,IView front){
            var b=bridge;
            var left=BridgeRound(model,-b.X,b.Y,b.Initial,11);
            var right=BridgeRound(model,b.X,b.Y,b.Initial,11);
            var lower=BridgeRound(model,b.X,-b.Y,b.Initial,11);
            var through=BridgeRound(model,-b.X,-b.Y,b.Initial-6.5,6.6);
            AxisDimension(d,front,.146,.255,false,left,right);
            Need(BridgeSelectEdge(d,front,right) && front.SelectEntity(lower,true) &&
                d.AddVerticalDimension2(.146+.0005*b.L+.008,.197,0)!=null,"bolt row pitch dimension");
            d.ClearSelection2(true);
            AxisDimension(d,front,.105,.173,true,through);
            AxisDimension(d,front,.186,.174,true,lower);
        }
        void BridgeBalloonPositions(IModelDoc2 d,IView section,IView fasteners){
            // Select by the attached part, since BOM item numbering can change.
            // The empty strip ahead of the sleeve exposes the ram in section B.
            var b=bridge;
            // Keep the automatic fastener balloon off the revision note.
            if(fasteners!=null){
                foreach(var n in Items((object)fasteners.GetNotes()).Cast<INote>().Where(k=>k.IsBomBalloon())){
                    var a=(IAnnotation)n.GetAnnotation();
                    var c=Items((object)a.GetAttachedEntities3()).OfType<IEntity>()
                        .Select(e=>e.GetComponent() as IComponent2).SingleOrDefault();
                    if(c==null || !Eq(c.GetPathName(),At(BridgeBolt)))continue;
                    n.LockPosition=false;
                    bool moved=a.SetPosition2(.158,.031,((double[])a.GetPosition())[2]);
                    n.LockPosition=true;
                    BridgeCheck(moved && n.LockPosition,"fastener balloon placement");
                }
            }
            foreach(var n in Items((object)section.GetNotes()).Cast<INote>().Where(k=>k.IsBomBalloon())){
                var a=(IAnnotation)n.GetAnnotation();
                var c=Items((object)a.GetAttachedEntities3()).OfType<IEntity>()
                    .Select(e=>e.GetComponent() as IComponent2).SingleOrDefault();
                if(c==null || !Eq(c.GetPathName(),At(BridgeRam)))continue;
                double z=b.Home+(b.Ram-b.Length)/2;
                double x=.207+.0005*(z-(b.Home+b.Ram+b.Cap)/2);
                double y=bridge.Bolted?.123:.108;
                // Use the section's native sheet depth, retain the linked
                // occurrence and lock the note only. Read back after rebuild
                // and again on both reopened drawings, never infer success
                // from a setter or silently substitute a free-standing note.
                if(b.Bolted)n.LockPosition=false;
                double depth=((double[])a.GetPosition())[2];
                bool moved=a.SetPosition2(x,y-.036,depth);
                bool aimed=a.GetLeaderCount()==1 &&
                    a.SetLeaderAttachmentPointAtIndex(0,x,y-.00015*b.Diameter,depth);
                if(b.Bolted)n.LockPosition=true;
                trace("bridge_ram_leader",new{x,y,z,depth,moved,aimed,locked=n.LockPosition,
                    position=a.GetPosition(),leader=a.GetLeaderCount()==1?a.GetLeaderPointsAtIndex(0):null});
                BridgeCheck(moved && aimed && (!b.Bolted || n.LockPosition),"ram leader routing");
            }
            Rebuild(d);
            if(b.Bolted)foreach(var n in Items((object)section.GetNotes()).Cast<INote>().Where(k=>k.IsBomBalloon())){
                var a=(IAnnotation)n.GetAnnotation();
                trace("bridge_leader_rebuilt",new{position=a.GetPosition(),locked=n.LockPosition,
                    leader=a.GetLeaderCount()==1?a.GetLeaderPointsAtIndex(0):null});
            }
        }
        void BridgeDimensions(IModelDoc2 d,IModelDoc2 model,IView front,IView side,bool assembly){
            var b=bridge;
            var plate=assembly?Find(model,BridgePlate):null;
            var part=assembly?(IModelDoc2)plate.GetModelDoc2():model;
            var edge=BridgeEdge(part,2,-b.L/2,-b.W/2,0);
            if(assembly){
                var guide=Find(model,BridgeGuide);
                var cap=BridgeEdge((IModelDoc2)guide.GetModelDoc2(),0,0,-b.W/2,b.Cap);
                AxisDimension(d,front,.081,.158,false,guide.GetCorrespondingEntity(cap));
                AxisDimension(d,side,.186,.158,false,plate.GetCorrespondingEntity(edge));
                return;
            }
            var length=BridgeEdge(part,0,0,-b.W/2,b.Initial);
            var width=BridgeEdge(part,1,-b.L/2,0,b.Initial);
            var baseEdge=BridgeEdge(part,1,-b.L/2,0,0);
            var hole=Items((object)Body(part).GetEdges()).Cast<IEdge>().Single(e=>{
                var curve=(ICurve)e.GetCurve();
                if(!curve.IsCircle())return false;
                var p=(double[])curve.CircleParams;
                return Near(p[2]*1000,b.Initial) && Near(p[6]*2000,b.Hole);
            });
            AxisDimension(d,front,.146,.121,false,length);
            Need(BridgeSelectEdge(d,front,width) && d.AddVerticalDimension2(.038,.197,0)!=null,
                "bridge width dimension");
            d.ClearSelection2(true);
            AxisDimension(d,front,.190,.222,true,hole);
            AxisDimension(d,side,.285,.127,false,edge);
            if(b.Bolted)BridgeHoleDimensions(d,model,front);
            BridgeTolerance(d,side);
            BridgeSymbols(d,side,baseEdge,width);
        }
        void BridgeNewSheet(bool assembly){
            string file=assembly?BridgeTop:BridgePlate,drw=assembly?BridgeDrawing:BridgeSheet;
            var d=Create(3);
            var draw=(IDrawingDoc)d;
            SheetSize(draw);Need(!Views(draw).Any(),"blank A3 sheet required");
            var sheet=(ISheet)draw.GetCurrentSheet();
            var props=(double[])sheet.GetProperties2();
            sheet.SetProperties2((int)props[0],(int)props[1],1,assembly?2:1,true,props[5],props[6],props[7]!=0);
            draw.AutomaticViewUpdate=true;
            AxisProperty(d,"MR_DrawingNo",assembly?"BR-00":"BR-01");
            AxisProperty(d,"MR_DrawingName",assembly?"导向压装总成":"承载桥板");
            AxisProperty(d,"MR_State",assembly?"B":"A");
            draw.EditTemplate();
            try{
                foreach(var n in Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()){
                    if(n.PropertyLinkedText=="$PRPSHEET:\"代号\"")n.PropertyLinkedText="$PRP:\"MR_DrawingNo\"";
                    if(n.PropertyLinkedText=="$PRPSHEET:\"名称\"")n.PropertyLinkedText="$PRP:\"MR_DrawingName\"";
                    if((n.GetText()??"").Contains("材质 <未指定>") || n.PropertyLinkedText=="$PRPSHEET:\"材料\"" ||
                       n.PropertyLinkedText=="$PRPSHEET:\"材质\"")
                        n.PropertyLinkedText=assembly?"见明细表":"$PRPSHEET:\"MR_Stock\"";
                }
            }finally{draw.EditSheet();}
            var title=d.GetTitle();
            var model=Open(file);
            var names=Items((object)model.GetModelViewNames()).Cast<string>().ToArray();
            guard();int err=0;
            Need(names.Length>=8 && ReferenceEquals(sw.ActivateDoc3(title,false,2,ref err),d) && err==0,
                "lost drawing or model views");
            double scale=assembly?.5:1;
            var front=AxisPlaceView(d,file,names[1],assembly?.081:.146,assembly?.205:.197,scale);
            var side=AxisPlaceView(d,file,names[3],assembly?.207:.285,assembly?.205:.197,scale);
            AxisPlaceView(d,file,names[7],assembly?.081:.322,assembly?.100:.094,.4);
            Rebuild(d);
            sheet.SetScale(1,assembly?2:1,false,false);sheet.CustomPropertyView=front.GetName2();
            var cut=BridgeSection(d,front,assembly);
            Rebuild(d);
            var fasteners=assembly && bridge.Bolted?BridgeSection(d,front,true,true):null;
            Rebuild(d);
            BridgeDimensions(d,model,front,side,assembly);
            if(assembly){
                AxisBill(d,side,cut,ShopMaterial);
                if(fasteners!=null){
                    var feature=Features(d).Single(f=>f.GetTypeName2()=="BomFeat");
                    AxisBalloons(d,fasteners,feature.Name,4);
                }
            }
            d.ClearSelection2(true);Need(draw.ActivateView(""),"return to sheet");
            Note(d,assembly?"BR-00    /    导向压装总成    ·    $PRP:\"MR_State\"":
                "BR-01    /    承载桥板    ·    $PRP:\"MR_State\"",.036,.276,.0055);
            Note(d,"第一角法    /    mm    /    等轴测  2 : 5",.284,.275,.0037);
            if(assembly){
                Note(d,"装配与运动",.286,.170,.0045);
                Note(d,"额定行程    $PRPSHEET:\"MR_Travel_mm\"    mm",.286,.154,.0038);
                Note(d,"压头沿导套轴线移动，配合限制转动。",.286,.140,.0034);
                Note(d,"下止点接触工件，上止点接触顶板。",.286,.127,.0034);
                Note(d,bridge.Bolted?"4 × M6×25。螺纹简化，预紧待核。":"示意模型省略紧固、防护及驱动部件。",.286,.114,.0034);
                if(bridge.Bolted){
                    Note(d,"支座各 2 × M6 深 16，底孔 Ø5 深 20。",.286,.088,.0033);
                    Note(d,"C-C  7 : 20。防护及驱动另核。",.286,.075,.0033);
                }
                Note(d,"压装载荷、刚度与安全需另行验证。",.286,.101,.0034);
            }else{
                Note(d,"加工与检验意图",.036,.100,.0044);
                Note(d,"材料    $PRPSHEET:\"MR_Stock\"    /    钢种与热处理待定",.036,.085,.0037);
                Note(d,"孔轴通过外形中心，垂直于板面，贯穿全厚。",.036,.072,.0036);
                Note(d,"下支承面为基准 A。上承压面对 A 的平行度 0.04 mm，Ra 1.6 μm。",.036,.059,.0036);
                Note(d,bridge.Bolted?"A 面平面度 0.03 mm。去毛刺，未注公差待核。":
                    "A 面平面度 0.03 mm。去毛刺，未注公差与孔位验收条件待核。",.036,.046,.0036);
                if(bridge.Bolted){
                    Note(d,"4 × Ø6.6 贯通，正面沉孔 Ø11 深 6.5。",.179,.097,.0033);
                    Note(d,"孔组关于两中心面对称，孔轴垂直 A。",.179,.084,.0033);
                    Note(d,"逐孔复核孔距、深度和支座螺纹配合。",.179,.071,.0033);
                }
            }
            Note(d,HoldNote,.036,.024,.0038);
            Note(d,"系列    $PRPSHEET:\"MR_Issue\"",.140,.024,.0035);
            Rebuild(d);
            if(assembly)BridgeBalloonPositions(d,cut,fasteners);
            Save(d,drw);Seal(drw);
        }
        void BridgeUpdateSheet(){
            var d=AxisSheetCopy(BridgeSheet);
            var draw=(IDrawingDoc)d;
            Active(d,true);
            var views=Views(draw).ToArray();
            Need(views.Length==4 && views.All(v=>v.ReferencedDocument!=null &&
                Eq(((IModelDoc2)v.ReferencedDocument).GetPathName(),At(BridgePlate)) && !v.DisableAutoUpdate),
                "local associated views required");
            // Never delete or recreate dimensions. Update this drawing against
            // the edited solid, inspect its own references, and save in place.
            AxisProperty(d,"MR_State","B");
            foreach(var view in views)view.UpdateViewDisplayGeometry();
            d.GraphicsRedraw2();Rebuild(d);
            BridgeReadSheet(d,BridgeSheet,"edited",bridge.T);
            AxisReseal(d,BridgeSheet);
        }
    }
}
