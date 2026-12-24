using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // The model Z axis is horizontal in the left view. Geometry and
        // sheet coordinates passed to SOLIDWORKS below are in metres.
        internal void AxisDrawings(string assembly,string part,double leadMm,string mode){
            Need((mode=="create" || mode=="update" || mode=="verify") && Kind(assembly)==2 && Kind(part)==1 &&
                Job.Finite(leadMm) && leadMm>0 && sw.GetDocumentCount()==0,"invalid drawing request");
            VerifyBytes();
            var sheets=new List<object>();
            var issues=new List<string>();
            foreach(string file in new[]{part,assembly}){
                string drw=Path.ChangeExtension(file,".SLDDRW"),pdf=Path.ChangeExtension(file,".pdf");
                Need(artifacts.ContainsKey(file) && artifacts.ContainsKey(drw)==(mode!="create") &&
                    artifacts.ContainsKey(pdf)==(mode=="verify"),"incorrect drawing input set "+file);
                trace("axis_drawing_start",new{file,drw,pdf,mode,leadMm});
                if(mode!="verify"){
                    Need(!File.Exists(At(pdf)) && !Directory.Exists(At(pdf)),"new preview required");
                    var d=mode=="create"?AxisNewSheet(file):AxisSheetCopy(drw);
                    Rebuild(d);
                    // Only local geometry may be written, even in a failed diagnostics run.
                    Need(Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned) &&
                        Views((IDrawingDoc)d).All(v=>v.ReferencedDocument!=null &&
                            Eq(((IModelDoc2)v.ReferencedDocument).GetPathName(),At(file))),"wrong drawing references");
                    if(mode=="update" && file==assembly && DrawingParts.Contains("DriveHousing.SLDPRT"))
                        RebindDriveBill(d);
                    AxisReadSheet(d,file,part,leadMm,mode,issues);
                    Active(d,true);
                    if(mode=="create")Save(d,drw);
                    else{
                        string original=artifacts[drw];
                        Need(Eq(d.GetPathName(),At(drw)),"drawing changed before save");
                        d.SetSaveFlag();
                        int e=0,w=0;
                        bool saved=d.Save3(1,ref e,ref w);
                        trace("axis_drawing_update",new{drw,original,saved,e,w});
                        Need(saved && e==0 && w==0 && !d.GetSaveFlag(),"drawing update failed "+drw);
                        artifacts.Remove(drw);
                    }
                    Seal(drw);
                }
                var reopened=AxisOpenSheet(drw,true);
                var audit=AxisReadSheet(reopened,file,part,leadMm,"reopened",issues);
                // Publish the persisted, rebuilt drawing, including evaluated title
                // and BOM links. Never export a pre-save preview as the final sheet.
                if(mode!="verify"){
                    Need(issues.Count==0,"refusing preview of an invalid sheet "+file);
                    AxisPublish(reopened,drw,pdf);
                    Seal(pdf);
                }else CloseOwned();
                VerifyBytes();
                sheets.Add(new{drw,pdf,model=file,sha256=artifacts[drw],pdf_sha256=artifacts[pdf],audit});
            }
            trace("axis_drawing_findings",new{mode,issues});
            Need(issues.Count==0,"drawing audit failed "+String.Join(" | ",issues));
            Results.Add("axis_drawings_"+mode,sheets);
        }
        // Preserve the original BOM, views, native dimensions, title links and section.
        // The old balloon leaders may reference removed occurrences. Reattach as a set.
        void RebindDriveBill(IModelDoc2 d){
            Active(d,true);
            var draw=(IDrawingDoc)d;
            var views=Views(draw).ToArray();
            var feature=Features(d).Single(f=>f.GetTypeName2()=="BomFeat").Name;
            var old=views.SelectMany(v=>Items((object)v.GetNotes()).Cast<INote>())
                .Where(n=>n.IsBomBalloon()).Select(n=>(IAnnotation)n.GetAnnotation()).ToArray();
            d.ClearSelection2(true);
            trace("drive_rebind",new{feature,count=old.Length,detached=old.Count(n=>n.IsDangling())});
            foreach(var a in old)Need(a.Select3(true,null),"select original balloon");
            if(old.Length>0){
                Need(((ISelectionMgr)d.SelectionManager).GetSelectedObjectCount2(-1)==old.Length,"balloons only");
                Need(((IModelDocExtension)d.Extension).DeleteSelection2(0),"remove stale leaders");
            }
            d.ClearSelection2(true);
            var model=(IModelDoc2)views[0].ReferencedDocument;
            string side=Items((object)model.GetModelViewNames()).Cast<string>().ElementAt(3);
            var main=views.Single(v=>v.Type==7 && v.GetOrientationName()==side);
            var cut=views.Single(v=>v.Type==2);
            AxisProperty(d,"MR_DrawingName","丝杠直线模组");
            foreach(var n in Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()){
                var t=n.GetText();
                if(!String.IsNullOrEmpty(t) && t.StartsWith("MR-A01") && t.Contains("总装图"))
                    n.SetText("MR-A01    /    滚珠丝杠直线模组      总装图    ·    驱动换型");
            }
            Rebuild(d);
            Note(d,String.Format(CultureInfo.InvariantCulture,
                "安装孔距    {0:G} × {0:G} mm      定位孔直径    {1:G} mm",retrofit.Pitch,2*retrofit.Register),.042,.071,.0036);
            Note(d,String.Format(CultureInfo.InvariantCulture,
                "联轴器    D 形孔大径 {0:G} mm    /    圆孔直径 16 mm",2*retrofit.Bore),.042,.063,.0036);
            Rebuild(d);
            AxisBalloons(d,main,feature,3);
            AxisBalloons(d,cut,feature,4);
            d.ClearSelection2(true);
            draw.ActivateView("");
            foreach(var v in views){
                trace("drive_view_refresh",new{view=v.GetName2(),stale=v.IsModelOutOfDate(),v.DisableAutoUpdate});
                Need(!v.DisableAutoUpdate,"unexpected frozen view");
                v.UpdateViewDisplayGeometry();
            }
            d.GraphicsRedraw2();
            Rebuild(d);
        }
        void AxisPublish(IModelDoc2 d,string drawing,string pdf){
            Active(d);
            Need(d.GetType()==3 && d.IsOpenedReadOnly() && Eq(d.GetPathName(),At(drawing)) &&
                 !File.Exists(At(pdf)) && !Directory.Exists(At(pdf)) && Eq(Path.ChangeExtension(drawing,".pdf"),pdf),
                 "new preview must come from the reopened drawing");
            var settings=(IExportPdfData)sw.GetExportFileData(1);
            settings.ViewPdfAfterSaving=false;
            Need(!settings.ViewPdfAfterSaving,"external PDF viewer");
            d.ClearSelection2(true);
            int e=0,w=0;
            bool ok=((IModelDocExtension)d.Extension).SaveAs3(At(pdf),0,1,settings,null,ref e,ref w);
            trace("axis_publish",new{drawing,source=artifacts[drawing],pdf,ok,e,w});
            Need(ok && e==0 && w==0 && Eq(d.GetPathName(),At(drawing)) && d.IsOpenedReadOnly() &&
                 new FileInfo(At(pdf)).Length>0,"PDF publication failed "+pdf);
            // Seal closes the drawing and checks all hashes after the native locks are released.
        }
        IModelDoc2 AxisSheetCopy(string drw){
            return AxisOpenSheet(drw,false);
        }
        IModelDoc2 AxisOpenSheet(string drw,bool readOnly){
            guard();
            Need(Kind(drw)==3 && sw.GetDocumentCount()==0 && Job.Sha(At(drw))==artifacts[drw],"expected sealed drawing copy");
            if(readOnly)trace("open_request",drw);
            var spec=(IDocumentSpecification)sw.GetOpenDocSpec(At(drw));
            spec.DocumentType=3;
            spec.Silent=true;
            spec.ReadOnly=readOnly;
            spec.ViewOnly=false;
            spec.DetailingMode=false;
            spec.UseLightWeightDefault=false;
            spec.LightWeight=false;
            spec.LoadModel=true;
            trace("axis_resolve_request",new{drw,spec.DocumentType,spec.Silent,spec.ReadOnly,spec.ViewOnly,
                spec.DetailingMode,spec.UseLightWeightDefault,spec.LightWeight,spec.LoadModel});
            var d=(IModelDoc2)sw.OpenDoc7(spec);
            int e=spec.Error,w=spec.Warning;
            if(readOnly)trace("open",new{file=drw,e,w});
            else trace("axis_drawing_open_copy",new{drw,e,w});
            Need(d!=null && d.GetType()==3 && Eq(d.GetPathName(),At(drw)) && e==0 && (w&~(readOnly?(2|32):(2|32|8192)))==0 &&
                d.IsOpenedReadOnly()==readOnly,"cannot fully resolve drawing "+drw);
            if(!readOnly)created.Add(d);
            Active(d,!readOnly);
            Need(Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"foreign reference in copied drawing");
            if(readOnly)Rebuild(d);
            else ((IDrawingDoc)d).AutomaticViewUpdate=true;
            return d;
        }
        IModelDoc2 AxisNewSheet(string file){
            var d=Create(3);
            var draw=(IDrawingDoc)d;
            SheetSize(draw);
            Need(!Views(draw).Any(),"empty A3 drawing template required");
            bool assy=Kind(file)==2;
            var sheet=(ISheet)draw.GetCurrentSheet();
            var p=(double[])sheet.GetProperties2();
            Need(p.Length>=8,"missing drawing sheet properties");
            sheet.SetProperties2((int)p[0],(int)p[1],1,assy?2:1,true,p[5],p[6],p[7]!=0);
            draw.AutomaticViewUpdate=true;
            // Use drawing properties for document identifiers. Never edit the
            // sealed referenced model or the user's sheet format on disk.
            AxisProperty(d,"MR_DrawingNo",assy?"MR-A01":"MR-P01");
            AxisProperty(d,"MR_DrawingName",assy?"伺服直线模组":"滚珠丝杠");
            draw.EditTemplate();
            try{
                foreach(var n in Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()){
                    var key=n.PropertyLinkedText;
                    if(key=="$PRPSHEET:\"代号\"")n.PropertyLinkedText="$PRP:\"MR_DrawingNo\"";
                    if(key=="$PRPSHEET:\"名称\"")n.PropertyLinkedText="$PRP:\"MR_DrawingName\"";
                }
            }finally{draw.EditSheet();}
            Active(d,true);
            string title=d.GetTitle();
            var model=Open(file);
            var names=Items((object)model.GetModelViewNames()).Cast<string>().ToArray();
            Need(names.Length>=8,"missing model orientations");
            guard();int e=0;
            Need(ReferenceEquals((object)sw.ActivateDoc3(title,false,2,ref e),d) && e==0,"drawing lost");
            double scale=assy?.5:1;
            var front=AxisPlaceView(d,file,names[1],assy?.063:.069,.214,scale);
            var side=AxisPlaceView(d,file,names[3],assy?.193:.247,.214,scale);
            AxisPlaceView(d,file,names[7],assy?.345:.071,assy?.105:.112,assy?.25:1.0/3);
            Rebuild(d);
            // Inserting the first view can auto-select a different sheet scale.
            // All placed views have their own explicit scales.
            sheet.SetScale(1,assy?2:1,false,false);
            sheet.CustomPropertyView=front.GetName2();
            var section=AxisSection(d,front,assy);
            Rebuild(d);
            if(assy){
                var plate=Find(model,"BasePlate.SLDPRT");
                var basePart=(IModelDoc2)plate.GetModelDoc2();
                var straight=Items((object)Body(basePart).GetEdges()).Cast<IEdge>()
                    .Where(edge=>((ICurve)edge.GetCurve()).IsLine())
                    .Select(edge=>new{edge,pair=(double[])edge.GetCurveParams2()}).ToArray();
                // Choose the visible bottom edges in the two orthogonal projections.
                var wide=straight.Where(r=>Math.Abs(r.pair[3]-r.pair[0])>.10)
                    .OrderBy(r=>r.pair[1]).ThenByDescending(r=>r.pair[2]).First();
                var longitudinal=straight.Where(r=>Math.Abs(r.pair[5]-r.pair[2])>.20)
                    .OrderBy(r=>r.pair[1]).ThenBy(r=>r.pair[0]).First();
                trace("axis_base_edges",new{width=wide.pair.Take(6).ToArray(),length=longitudinal.pair.Take(6).ToArray()});
                AxisDimension(d,front,.063,.171,false,plate.GetCorrespondingEntity(wide.edge));
                AxisDimension(d,side,.193,.176,false,plate.GetCorrespondingEntity(longitudinal.edge));
                AxisBill(d,side,section);
            }else{
                var rings=Items((object)Body(model).GetEdges()).Cast<IEdge>()
                    .Where(edge=>((ICurve)edge.GetCurve()).IsCircle())
                    .Select(edge=>new{edge,p=(double[])((ICurve)edge.GetCurve()).CircleParams})
                    .OrderBy(r=>r.p[2]).ToArray();
                trace("axis_screw_rings",rings.Select(r=>r.p).ToArray());
                var shoulder=rings.Where(r=>Near(r.p[6],.012,1e-7)).ToArray();
                Need(shoulder.Length==2 && rings.Length>=4,"missing spindle shoulder edges");
                AxisDimension(d,front,.044,.233,true,shoulder.Last().edge);
                AxisDimension(d,front,.093,.194,true,rings.Last().edge);
                AxisDimension(d,side,.247,.183,false,rings.First().edge,rings.Last().edge);
                AxisDimension(d,side,.138,.244,false,rings.First().edge,shoulder.First().edge);
                AxisDimension(d,side,.172,.244,false,shoulder.First().edge,shoulder.Last().edge);
            }
            Active(d,true);d.ClearSelection2(true);
            Need(draw.ActivateView(""),"sheet activation failed");
            Note(d,assy?"MR-A01    /    伺服滚珠丝杠直线模组      总装图":"MR-P01    /    滚珠丝杠      零件图",.042,.272,.005);
            Note(d,assy?"第一角法      1 : 2      mm":"第一角法      1 : 1      mm",.307,.272,.0038);
            Note(d,"导程    $PRPSHEET:\"MR_Lead_mm\"    mm/转",.042,.055,.0045);
            Note(d,assy?"等轴测比例 1 : 4，明细表按零件汇总。":"等轴测比例 1 : 3，轴肩为轴向定位基准。",.042,.042,.0035);
            Note(d,"滚道、滚珠与回流结构省略，导程取自模型属性。",.042,.031,.0035);
            Note(d,"设计核对用图    /    材料及公差未定，禁止据此加工。",.042,.018,.0035);
            return d;
        }
        IView AxisPlaceView(IModelDoc2 d,string file,string orientation,double x,double y,double scale){
            Active(d,true);
            trace("axis_drawing_view",new{file,orientation,x,y,scale});
            var v=(IView)((IDrawingDoc)d).CreateDrawViewFromModelView3(At(file),orientation,x,y,0);
            Need(v!=null,"cannot create drawing view");
            v.UseSheetScale=0;v.ScaleDecimal=scale;
            v.Position=new[]{x,y};
            trace("axis_placed",new{name=v.GetName2(),box=v.GetOutline(),position=v.Position,scale=v.ScaleDecimal});
            return v;
        }
        IView AxisSection(IModelDoc2 d,IView front,bool assy){
            Active(d,true);
            var draw=(IDrawingDoc)d;
            Need(draw.ActivateView(front.GetName2()),"cannot enter section parent");
            d.ClearSelection2(true);
            var sk=(ISketchManager)d.SketchManager;
            // Section sketch coordinates are relative to the front view.
            // Both the assembly shaft axis and the part axis project to X=0.
            // The assembly envelope spans Y = -43 to +30 mm. Leave room
            // outside that silhouette for the arrowheads and the A labels.
            double low=assy?-.061:-.021,high=assy?.055:.021;
            trace("axis_cut_line",new{low,high,parent=front.GetName2(),transform=((IMathTransform)front.ModelToViewTransform).ArrayData});
            ISketchSegment line;
            bool db=sk.AddToDB;
            try{sk.AddToDB=true;line=(ISketchSegment)sk.CreateLine(0,low,0,0,high,0);}
            finally{sk.AddToDB=db;}
            d.ClearSelection2(true);
            Need(line!=null && line.Select4(false,null),"cannot select section line");
            double x=assy?.193:.247,y=assy?.111:.121;
            // swCreateSectionView_NotAligned | swCreateSectionView_ScaleWithModel
            var v=(IView)draw.CreateSectionViewAt5(x,y,0,"A",1|8,null,0);
            Need(v!=null && v.Type==2,"native section creation failed");
            var cut=(IDrSection)v.GetSection();
            Need(cut!=null,"missing section definition");
            cut.SetAutoHatch(true);
            if((v.GetAlignment()&2)!=0)v.RemoveAlignment();
            v.Position=new[]{x,y};
            trace("axis_section_created",new{name=v.GetName2(),label=cut.GetLabel(),box=v.GetOutline()});
            d.ClearSelection2(true);
            return v;
        }
        void AxisDimension(IModelDoc2 d,IView v,double x,double y,bool diameter,params object[] edges){
            Active(d,true);
            d.ClearSelection2(true);
            Need(((IDrawingDoc)d).ActivateView(v.GetName2()),"cannot activate dimension view");
            trace("axis_dimension_request",new{view=v.GetName2(),x,y,diameter,edge_count=edges.Length});
            for(int i=0;i<edges.Length;i++)
                Need(edges[i] is IEdge && v.SelectEntity(edges[i],i>0),"drawing edge selection failed "+i);
            Need(((ISelectionMgr)d.SelectionManager).GetSelectedObjectCount2(-1)==edges.Length,"incomplete drawing selection");
            var dd=(diameter?d.AddDiameterDimension2(x,y,0):d.AddHorizontalDimension2(x,y,0)) as IDisplayDimension;
            Need(dd!=null,"native drawing dimension failed");
            var dim=(IDimension)dd.GetDimension2(0);
            var annotation=(IAnnotation)dd.GetAnnotation();
            trace("axis_dimension_created",new{dim.FullName,mm=1000*dim.SystemValue,dd.Type2,
                target=new[]{x,y},position=annotation.GetPosition(),attachments=annotation.GetAttachedEntityCount3()});
            d.ClearSelection2(true);
        }
        const int UserColumn=0,PartNumberColumn=201,ItemNumberColumn=202,QuantityColumn=203,PropertyColumn=204;
        const string LeadColumn="MR_Lead_mm";
        static bool AxisPropertyColumn(int type){return type==UserColumn || type==PropertyColumn;}
        void AxisBill(IModelDoc2 d,IView side,IView section){
            Active(d,true);d.ClearSelection2(true);
            string root=sw.GetExecutablePath();
            if(!Directory.Exists(root))root=Path.GetDirectoryName(root);
            string lang=sw.GetCurrentLanguage();
            string template=new[]{lang,"english"}.Where(OwnedName)
                .Select(s=>Path.Combine(root,"lang",s,"bom-standard.sldbomtbt")).First(File.Exists);
            Job.Regular(template,false);
            trace("axis_bom_create",new{lang,template,sha256=Job.Sha(template),side.ReferencedConfiguration});
            // Parts-only BOM, top left insertion point. Never populate a cell
            // with a literal item number, quantity, filename, or screw lead.
            var bom=(IBomTableAnnotation)side.InsertBomTable4(false,.286,.247,1,1,
                side.ReferencedConfiguration,template,false,0,false);
            Need(bom!=null,"parts-only BOM failed");
            var t=(ITableAnnotation)bom;
            t.TitleVisible=false;
            var cols=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnType2(i,false)).ToArray();
            trace("axis_bom_columns",new{cols,t.RowCount,t.ColumnCount});
            int custom=Array.FindIndex(cols,AxisPropertyColumn);
            if(custom==-1){
                custom=t.ColumnCount;
                Need(t.InsertColumn2(4,0,LeadColumn,0),"cannot add BOM property");
            }
            // IBomTableAnnotation.SetColumnCustomProperty binds a user-defined
            // column directly. Changing it to type 204 first is rejected by
            // some templates. Verify the binding and the evaluated cells.
            var available=Items((object)bom.GetAllCustomProperties()).Cast<string>().ToArray();
            trace("axis_bom_property_request",new{custom,previous=bom.GetColumnCustomProperty(custom),
                available=available.Contains(LeadColumn),count=available.Length});
            bool assigned=bom.SetColumnCustomProperty(custom,LeadColumn);
            trace("axis_bom_property",new{assigned,custom,type=t.GetColumnType2(custom,false),property=bom.GetColumnCustomProperty(custom)});
            Need(assigned && bom.GetColumnCustomProperty(custom)==LeadColumn,"BOM lead property link failed");
            var tf=t.GetTextFormat();
            tf.CharHeight=.003;
            t.SetTextFormat(false,tf);
            for(int i=0;i<t.ColumnCount;i++){
                int type=t.GetColumnType2(i,false);
                string title=type==ItemNumberColumn?"序号":type==PartNumberColumn?"零件代号":type==QuantityColumn?"数量":"导程 / mm";
                t.SetColumnTitle2(i,title,false);
                t.SetColumnWidth(i,type==PartNumberColumn?.047:i==custom?.026:.015,0);
            }
            for(int i=0;i<t.RowCount;i++)t.SetRowHeight(i,.0075,0);
            var ann=(IAnnotation)t.GetAnnotation();
            ann.SetPosition2(.286,.247,0);
            string feature=((IFeature)((IBomFeature)bom.BomFeature).GetFeature()).Name;
            Rebuild(d);
            trace("axis_bom_bound",new{feature,property=bom.GetColumnCustomProperty(custom),
                values=Enumerable.Range(0,t.RowCount).Select(i=>t.get_DisplayedText2(i,custom,false)).ToArray()});
            AxisBalloons(d,side,feature,3);
            AxisBalloons(d,section,feature,4);
        }
        void AxisBalloons(IModelDoc2 d,IView v,string feature,int layout){
            Active(d,true);d.ClearSelection2(true);
            var draw=(IDrawingDoc)d;
            bool linked=v.SetKeepLinkedToBOM(true,feature);
            trace("axis_balloons_request",new{view=v.GetName2(),feature,linked,layout});
            Need(draw.ActivateView(v.GetName2()) && ((IModelDocExtension)d.Extension).SelectByID2(
                v.GetName2(),"DRAWINGVIEW",0,0,0,false,0,null,0),"balloon view selection failed");
            var opt=draw.CreateAutoBalloonOptions();
            opt.Layout=layout;opt.IgnoreMultiple=true;opt.LeaderAttachmentToFaces=true;
            opt.Style=1;opt.Size=2;opt.UpperTextContent=1;
            opt.ItemNumberStart=1;opt.ItemNumberIncrement=1;opt.ItemOrder=1;
            opt.InsertMagneticLine=false;opt.EditBalloons=false;
            var createdNotes=Items((object)draw.AutoBalloon5(opt));
            trace("axis_balloons_created",new{layout,count=createdNotes.Length});
            d.ClearSelection2(true);
        }
        object AxisReadSheet(IModelDoc2 d,string file,string part,double leadMm,string phase,List<string> issues){
            Action<bool,string> check=(ok,message)=>{
                if(ok)return;
                trace("axis_drawing_issue",new{phase,file,message});
                issues.Add(file+" "+phase+" "+message);
            };
            Active(d);
            var draw=(IDrawingDoc)d;
            bool assy=Kind(file)==2;
            var sheet=(ISheet)draw.GetCurrentSheet();
            SheetSize(draw);
            var props=(double[])sheet.GetProperties2();
            var docs=Items((object)sw.GetDocuments()).Cast<IModelDoc2>().ToArray();
            var loaded=docs.Select(m=>m.GetPathName()).ToArray();
            var allViews=Views(draw).ToArray();
            trace("axis_sheet",new{phase,file,loaded,props,d.LengthUnit,sheet.CustomPropertyView,views=allViews.Length});
            Need(docs.All(Owned) && allViews.Length==4 && props[4]!=0 && d.LengthUnit==0,"unexpected references, sheet units, projection or views");
            var main=(IModelDoc2)allViews[0].ReferencedDocument;
            Need(main!=null && Eq(main.GetPathName(),At(file)),"bad drawing parent");
            string raw,resolved;bool evaluated,linked;
            var manager=(ICustomPropertyManager)((IModelDocExtension)main.Extension).get_CustomPropertyManager("");
            manager.Get6("MR_Lead_mm",false,out raw,out resolved,out evaluated,out linked);
            var notes=Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()
                .Select(n=>new{text=n.GetText(),source=n.PropertyLinkedText}).ToArray();
            // Compare the resolved title mass with the physical instances in
            // the referenced model, including both rails and both saddles.
            if(phase=="reopened"){
                var massNote=notes.Single(n=>n.source=="$PRPSHEET:\"质量\"");
                var members=assy?Items((object)((IAssemblyDoc)main).GetComponents(false)).Cast<IComponent2>()
                    .Select(c=>(IModelDoc2)c.GetModelDoc2()).Where(m=>m.GetType()==1).ToArray():new[]{main};
                double total=members.Sum(m=>Items((object)((IPartDoc)m).GetBodies2(0,false)).Cast<IBody2>()
                    .Sum(b=>((double[])b.GetMassProperties(AxisNumber(m,"MR_Density_kg_m3")))[5]));
                double titleMass=Double.Parse(massNote.text,CultureInfo.InvariantCulture);
                trace("axis_title_mass",new{file,total,titleMass,instances=members.Length,source=massNote.source});
                check(members.Length==(assy?13:1) && Near(titleMass,total,.000501),"stale title mass");
            }
            trace("axis_sheet_notes",new{phase,file,leadMm,raw,resolved,evaluated,linked,notes});
            string expected=leadMm.ToString("G",CultureInfo.InvariantCulture);
            var scales=notes.Where(n=>n.source!=null && n.source.Contains("(Sheet Scale)")).ToArray();
            var names=notes.Where(n=>n.source=="$PRP:\"MR_DrawingName\"").ToArray();
            var codes=notes.Where(n=>n.source=="$PRP:\"MR_DrawingNo\"").ToArray();
            check(Near(props[2]/props[3],assy?.5:1) && scales.Length>0 &&
                scales.All(n=>n.text.Replace(" ","")==(assy?"1:2":"1:1")),"wrong sheet scale");
            check(!notes.Any(n=>n.text!=null && (n.text.Contains("图样名称") || n.text.Contains("图样代号"))) &&
                names.Length>0 && names.All(n=>n.text==(assy?(DrawingParts.Contains("DriveHousing.SLDPRT")?"丝杠直线模组":"伺服直线模组"):"滚珠丝杠")) &&
                codes.Length>0 && codes.All(n=>n.text==(assy?"MR-A01":"MR-P01")),"unresolved title block");
            check(evaluated && resolved==expected && notes.Any(n=>n.source!=null && n.source.Contains("$PRPSHEET:\"MR_Lead_mm\"") &&
                n.text.Replace(" ","")=="导程"+expected+"mm/转") && notes.Any(n=>n.text.Contains("禁止据此加工")),
                "missing, stale or unlinked lead or release notice");
            string[] standards=Items((object)main.GetModelViewNames()).Cast<string>().ToArray();
            Need(standards.Length>=8,"missing standard projection names");
            var views=allViews.Select(v=>{
                var model=(IModelDoc2)v.ReferencedDocument;
                var box=(double[])v.GetOutline();
                var section=v.Type==2?(IDrSection)v.GetSection():null;
                // Only inspect a resolved drawing with a live display. In
                // particular, face-hatch queries need a populated view.
                Need(sw.GetDocumentVisible(3) && d.Visible,"drawing must be displayed");
                var faces=section==null?new object[0]:Items((object)v.GetFaceHatches());
                if(section!=null){
                    Need(faces.Length>0 && faces.All(h=>h is IFaceHatch),"missing native hatch objects");
                    var types=faces.Cast<IFaceHatch>().Select(h=>h.HatchType).ToArray();
                    trace("axis_section_hatches",new{file,phase,types});
                }
                var cut=section==null?null:new{label=section.GetLabel(),name=section.GetName(),hatches=faces.Length,
                    auto_hatch=section.GetAutoHatch(),partial=section.GetPartialSection(),line=section.GetLineInfo()};
                var row=new{name=v.GetName2(),type=v.Type,orientation=v.GetOrientationName(),scale=v.ScaleDecimal,
                    config=v.ReferencedConfiguration,reference=v.GetReferencedModelName(),loaded_model=model==null?null:model.GetPathName(),
                    center=v.Position,alignment=v.GetAlignment(),visible=v.GetVisible(),stale=v.IsModelOutOfDate(),box,cut,bom_link=assy && v.GetKeepLinkedToBOM(),
                    bom_name=assy?v.GetKeepLinkedToBOMName():null};
                trace("axis_sheet_view",row);
                check(Eq(row.loaded_model,At(file)) && Eq(row.reference,At(file)) && row.visible && !row.stale && box.Length==4 && box.All(Job.Finite) &&
                    box[0]>.025 && box[1]>.005 && box[2]<.415 && box[3]<.292 &&
                    box[2]-box[0]>.009 && box[3]-box[1]>.009,"wrong or out-of-bounds view "+row.name);
                return row;
            }).ToArray();
            check(views.Count(v=>v.cut!=null && v.cut.label=="A" && !v.cut.partial && v.cut.auto_hatch &&
                v.cut.hatches>0 && Near(v.scale,assy?.5:1))==1 &&
                new[]{1,3,7}.All(i=>views.Count(v=>v.type==7 && v.orientation==standards[i] &&
                    Near(v.scale,i==7?(assy?.25:1.0/3):(assy?.5:1)))==1) &&
                views.Any(v=>v.name==sheet.CustomPropertyView && v.orientation==standards[1]),
                "wrong section, projections or scales");
            for(int i=0;i<views.Length;i++)for(int j=0;j<i;j++){
                var a=views[i].box;var b=views[j].box;
                double dx=Math.Max(a[0]-b[2],b[0]-a[2]),dy=Math.Max(a[1]-b[3],b[1]-a[3]);
                trace("axis_view_clearance",new{first=views[i].name,second=views[j].name,dx,dy});
                check(dx>0 || dy>0,"overlap "+views[i].name+" / "+views[j].name);
            }
            var dimensions=allViews.SelectMany(v=>Items((object)v.GetDisplayDimensions()).Cast<IDisplayDimension>().Select(dd=>{
                var dim=(IDimension)dd.GetDimension2(0);
                var a=(IAnnotation)dd.GetAnnotation();
                var row=new{view=v.GetName2(),dim.FullName,mm=1000*dim.SystemValue,dd.Type2,overridden=dd.GetOverride(),
                    dangling=a.IsDangling(),attachments=a.GetAttachedEntityCount3(),position=a.GetPosition()};
                trace("axis_sheet_dimension",row);
                bool endView=v.GetOrientationName()==standards[1];
                check(!row.overridden && !row.dangling && (endView || v.GetOrientationName()==standards[3]) &&
                    row.Type2==(!assy && endView?6:2) && row.attachments==(assy || endView?1:2) &&
                    (!assy || Near(row.mm,endView?120:318,.001)) &&
                    (assy || endView==(Near(row.mm,16,.001) || Near(row.mm,24,.001))),"invalid reference dimension");
                return row;
            })).ToArray();
            double[] required=assy?new[]{120d,318}:new[]{4d,16,24,26,246};
            check(dimensions.Length==required.Length && dimensions.Select(n=>n.mm).OrderBy(x=>x)
                .Zip(required,(actual,target)=>Near(actual,target,.001)).All(ok=>ok),"key dimension mismatch");
            var itemNumbers=new Dictionary<string,string>();
            string billName=null;
            object bill=assy?AxisReadBill(d,main,part,expected,itemNumbers,check,out billName):null;
            var balloons=allViews.SelectMany(v=>Items((object)v.GetNotes()).Cast<INote>().Where(n=>n.IsBomBalloon()).Select(n=>{
                var a=(IAnnotation)n.GetAnnotation();
                var targets=Items((object)a.GetAttachedEntities3()).OfType<IEntity>()
                    .Select(entity=>entity.GetComponent() as IComponent2).Where(c=>c!=null).Select(c=>c.GetPathName()).ToArray();
                var row=new{view=v.GetName2(),targets,number=n.GetBomBalloonText(true),text=n.GetText(),style=n.GetBomBalloonTextStyle(true),
                    dangling=a.IsDangling(),attachments=a.GetAttachedEntityCount3(),position=a.GetPosition(),linked=v.GetKeepLinkedToBOM()};
                trace("axis_sheet_balloon",row);
                check(!String.IsNullOrEmpty(row.number) && itemNumbers.ContainsKey(row.number) && targets.Length==1 &&
                    Eq(targets[0],itemNumbers[row.number]) && row.text==row.number && row.style==2 && !row.dangling &&
                    row.attachments==1 && row.linked && v.GetKeepLinkedToBOMName()==billName,
                    "invalid BOM balloon");
                return row;
            })).ToArray();
            check(balloons.Length==itemNumbers.Count && (!assy || itemNumbers.Count==DrawingParts.Length) &&
                balloons.Select(b=>b.number).Distinct().Count()==itemNumbers.Count,"expected one native balloon per BOM part number");
            return new{phase,file,lead_mm=leadMm,lead_property=resolved,loaded,first_angle=true,units="mm",props,notes,views,
                dimensions,bill,balloons,unballooned=itemNumbers.Keys.Except(balloons.Select(b=>b.number)).OrderBy(n=>n).ToArray()};
        }
        object AxisReadBill(IModelDoc2 d,IModelDoc2 main,string part,string lead,Dictionary<string,string> numbers,
            Action<bool,string> check,out string name){
            name=null;
            var tables=Features(d).Where(f=>f.GetTypeName2()=="BomFeat").ToArray();
            check(tables.Length==1,"expected one BOM feature");
            if(tables.Length!=1)return null;
            var feature=tables[0];
            name=feature.Name;
            var bill=(IBomFeature)feature.GetSpecificFeature2();
            var bom=Items((object)bill.GetTableAnnotations()).Cast<IBomTableAnnotation>().Single();
            var t=(ITableAnnotation)bom;
            var cols=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnType2(i,false)).ToArray();
            int item=Array.IndexOf(cols,ItemNumberColumn),quantity=Array.IndexOf(cols,QuantityColumn);
            int custom=Array.FindIndex(cols,AxisPropertyColumn),code=Array.IndexOf(cols,PartNumberColumn);
            var position=(double[])((IAnnotation)t.GetAnnotation()).GetPosition();
            var widths=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnWidth(i)).ToArray();
            var heights=Enumerable.Range(0,t.RowCount).Select(i=>t.GetRowHeight(i)).ToArray();
            string property=custom<0?null:bom.GetColumnCustomProperty(custom);
            trace("axis_sheet_bom",new{feature.Name,cols,t.RowCount,bill.TableType,position,widths,heights,property,t.AnchorType});
            check(bill.TableType==1 && cols.Length==4 && item>=0 && quantity>=0 && code>=0 && custom>=0 &&
                property==LeadColumn,"wrong BOM columns, type or lead binding");
            check(t.AnchorType==1 && !t.TitleVisible && position[0]>=.280 && position[0]+widths.Sum()<.415 &&
                position[1]<.260 && position[1]-heights.Sum()>.145 && heights.All(h=>h>=.006) && widths.All(w=>w>=.012),
                "BOM outside reserved sheet area");
            var instances=Items((object)((IAssemblyDoc)main).GetComponents(false)).Cast<IComponent2>()
                .Where(c=>Eq(Path.GetExtension(c.GetPathName()),".SLDPRT")).ToArray();
            var expected=instances.GroupBy(c=>c.GetPathName(),StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g=>g.Key,g=>g.Count(),StringComparer.OrdinalIgnoreCase);
            check(instances.Select(c=>Path.GetFileName(c.GetPathName())).OrderBy(s=>s)
                .SequenceEqual(DrawingParts.Concat(new[]{GR,SL}).OrderBy(s=>s)),"incomplete assembly for BOM");
            var rows=new List<object>();
            bool leadRow=false;
            for(int i=0;i<t.RowCount;i++){
                string number,partNumber;
                var cells=Enumerable.Range(0,t.ColumnCount).Select(j=>t.get_DisplayedText2(i,j,false)).ToArray();
                int count=bom.GetComponentsCount2(i,"",out number,out partNumber);
                trace("axis_sheet_bom_cells",new{i,cells,number,partNumber,count});
                if(count<=0)continue;
                var components=Items((object)bom.GetComponents2(i,"")).Cast<IComponent2>()
                    .Select(c=>new{instance=c.Name2,path=c.GetPathName()}).ToArray();
                var row=new{i,cells,number,partNumber,count,components};
                trace("axis_sheet_bom_row",row);
                check(item>=0 && quantity>=0 && code>=0 && !String.IsNullOrEmpty(number) && components.Length==count && components.All(c=>Eq(c.path,components[0].path)) &&
                    cells[item]==number && !numbers.ContainsKey(number) && Eq(cells[code],partNumber) &&
                    cells[quantity]==count.ToString(CultureInfo.InvariantCulture),"inconsistent BOM row");
                if(components.Length==0 || String.IsNullOrEmpty(number) || numbers.ContainsKey(number)){
                    check(false,"invalid BOM item "+i);continue;
                }
                string path=components[0].path;
                check(Eq(path,At(Path.GetFileName(path))) && Eq(partNumber,Path.GetFileNameWithoutExtension(path)) &&
                    expected.ContainsKey(path) && expected[path]==count && components.Select(c=>c.instance).OrderBy(s=>s)
                        .SequenceEqual(instances.Where(c=>Eq(c.GetPathName(),path)).Select(c=>c.Name2).OrderBy(s=>s)),"unexpected BOM references");
                expected.Remove(path);numbers.Add(number,path);
                if(Eq(path,At(part))){
                    check(custom>=0 && cells[custom]==lead,"stale BOM lead");leadRow=true;
                }else check(custom>=0 && String.IsNullOrEmpty(cells[custom]),"lead shown on another BOM row");
                rows.Add(row);
            }
            check(expected.Count==0 && leadRow && rows.Count+1==t.RowCount,"missing BOM rows or unexpected headers");
            return new{name=feature.Name,position,widths,heights,columns=cols,property,rows,instances=instances.Length};
        }
    }
}
