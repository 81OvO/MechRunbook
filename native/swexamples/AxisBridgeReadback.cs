using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        string BridgeBill(IModelDoc2 d,IModelDoc2 main,List<object> rows,Dictionary<string,string> byItem){
            var feature=Features(d).Single(f=>f.GetTypeName2()=="BomFeat");
            var bill=(IBomFeature)feature.GetSpecificFeature2();
            var bom=Items((object)bill.GetTableAnnotations()).Cast<IBomTableAnnotation>().Single();
            var t=(ITableAnnotation)bom;
            var types=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnType2(i,false)).ToArray();
            int item=Array.IndexOf(types,ItemNumberColumn),qty=Array.IndexOf(types,QuantityColumn),
                code=Array.IndexOf(types,PartNumberColumn),stock=Array.FindIndex(types,AxisPropertyColumn);
            var instances=Items((object)((IAssemblyDoc)main).GetComponents(false)).Cast<IComponent2>()
                .Where(c=>Eq(Path.GetExtension(c.GetPathName()),".SLDPRT")).ToArray();
            var widths=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnWidth(i)).ToArray();
            var heights=Enumerable.Range(0,t.RowCount).Select(i=>t.GetRowHeight(i)).ToArray();
            var pos=(double[])((IAnnotation)t.GetAnnotation()).GetPosition();
            var prop=stock<0?null:bom.GetColumnCustomProperty(stock);
            trace("bridge_bom",new{name=feature.Name,types,widths,heights,pos,prop,type=bill.TableType});
            BridgeCheck(bill.TableType==1 && item>=0 && qty>=0 && code>=0 && stock>=0 && prop==ShopMaterial &&
                pos[0]>=.275 && pos[0]+widths.Sum()<.415 && pos[1]-heights.Sum()>.173 &&
                instances.Length==(bridge.Bolted?10:6),"BOM columns, material or position");
            for(int i=0;i<t.RowCount;i++){
                string number,part;
                int count=bom.GetComponentsCount2(i,"",out number,out part);
                if(count<=0)continue;
                var cells=Enumerable.Range(0,t.ColumnCount).Select(j=>t.get_DisplayedText2(i,j,false)).ToArray();
                var refs=Items((object)bom.GetComponents2(i,"")).Cast<IComponent2>().ToArray();
                var row=new{number,part,count,cells,instances=refs.Select(c=>c.Name2).OrderBy(n=>n).ToArray(),
                    paths=refs.Select(c=>c.GetPathName()).ToArray(),columns=types,property=prop};
                rows.Add(row);
                if(refs.Length==0 || String.IsNullOrEmpty(number) || byItem.ContainsKey(number)){
                    BridgeCheck(false,"empty or duplicate BOM row "+i);continue;
                }
                string file=Path.GetFileName(refs[0].GetPathName());
                var expected=instances.Where(c=>Eq(c.GetPathName(),At(file))).Select(c=>c.Name2).OrderBy(n=>n);
                BridgeCheck(BridgeParts.Contains(file) && count==(file==BridgeBolt?4:file==BridgeFoot?2:1) && count==refs.Length &&
                    row.paths.All(p=>Eq(p,At(file))) && row.instances.SequenceEqual(expected) &&
                    item>=0 && code>=0 && stock>=0 && qty>=0 && cells[item]==number && cells[stock]=="Steel" &&
                    cells[code]==part && part==Path.GetFileNameWithoutExtension(file) &&
                    cells[qty]==count.ToString(CultureInfo.InvariantCulture),"BOM item "+number);
                byItem.Add(number,At(file));
            }
            BridgeCheck(rows.Count==BridgeParts.Length && byItem.Count==BridgeParts.Length &&
                BridgeParts.All(f=>byItem.Values.Any(p=>Eq(p,At(f)))),"incomplete parts-only BOM");
            return feature.Name;
        }
        static object BridgeAttachment(IAnnotation a){
            var edges=Items((object)a.GetAttachedEntities3()).OfType<IEdge>().Select(e=>{
                var c=(ICurve)e.GetCurve();
                return c!=null && c.IsLine()?((double[])e.GetCurveParams2()).Take(6).ToArray():null;
            }).ToArray();
            return new{position=a.GetPosition(),dangling=a.IsDangling(),attachments=a.GetAttachedEntityCount3(),edges};
        }
        static bool BridgeAttached(IAnnotation a){
            return !a.IsDangling() && a.GetAttachedEntityCount3()>0;
        }
        bool BridgeMarkEdge(IAnnotation a,double z){
            if(!BridgeAttached(a) || a.GetAttachedEntityCount3()!=1)return false;
            var edges=Items((object)a.GetAttachedEntities3()).OfType<IEdge>().ToArray();
            if(edges.Length!=1 || !((ICurve)edges[0].GetCurve()).IsLine())return false;
            var xyz=(double[])edges[0].GetCurveParams2();
            return xyz.Length>=6 && Near(1000*xyz[0],-bridge.L/2,.001) && Near(1000*xyz[3],-bridge.L/2,.001) &&
                Near(Math.Abs(1000*xyz[1]),bridge.W/2,.001) && Near(xyz[1],-xyz[4],1e-6) &&
                Near(1000*xyz[2],z,.001) && Near(1000*xyz[5],z,.001);
        }
        bool BridgeCutLine(double[] line,bool assembly,string label){
            if(label!="B" && !(assembly && label=="C"))return false;
            double x=label=="B"?0:bridge.X*.001,h=bridge.W*.0005+.008,inner=h-(assembly?.0127:.00635);
            var points=new[]{x,-h,0,x,-inner,0,x,h,0,x,inner,0};
            return line!=null && line.Length==points.Length && line.Zip(points,(a,b)=>Near(a,b,1e-6)).All(v=>v);
        }
        bool BridgeRamRouting(double[] position,double[][] leaders){
            double z=bridge.Home+(bridge.Ram-bridge.Length)/2;
            double x=.207+.0005*(z-(bridge.Home+bridge.Ram+bridge.Cap)/2);
            double margin=Math.Min(.002,(bridge.Ram-bridge.Length)*.00025-.0002);
            if(position==null || position.Length!=3 || !Near(position[0],x,.0015) || !Near(position[1],.087,.002) ||
                leaders.Length!=1 || leaders[0]==null)return false;
            var line=leaders[0];
            return line.Length>=6 && line.Length%3==0 && line.All(Job.Finite) &&
                Enumerable.Range(0,line.Length/3).All(i=>Near(line[3*i],x,margin)) &&
                line[1]<.098 && line[line.Length-2]>.107 &&
                Near(line[line.Length-2],.123,.00025*bridge.Diameter);
        }
        void BridgeReadSheet(IModelDoc2 d,string file,string phase,double thickness){
            Active(d);
            Need(Eq(d.GetPathName(),At(file)),"unexpected drawing path");
            bool assembly=file==BridgeDrawing;
            string modelFile=assembly?BridgeTop:BridgePlate;
            var draw=(IDrawingDoc)d;
            SheetSize(draw);
            var sheet=(ISheet)draw.GetCurrentSheet();
            var properties=(double[])sheet.GetProperties2();
            var docs=Items((object)sw.GetDocuments()).Cast<IModelDoc2>().ToArray();
            var all=Views(draw).ToArray();
            Need(docs.All(Owned) && all.Length==(assembly && bridge.Bolted?5:4),"drawing references or view count");
            var main=(IModelDoc2)all[0].ReferencedDocument;
            Need(main!=null && Eq(main.GetPathName(),At(modelFile)),"wrong drawing model");
            var names=Items((object)main.GetModelViewNames()).Cast<string>().ToArray();
            var entries=Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()
                .Select(n=>new{text=n.GetText(),source=n.PropertyLinkedText}).ToArray();
            var notes=entries.Select(n=>n.text).ToArray();
            var views=all.Select(v=>{
                var model=(IModelDoc2)v.ReferencedDocument;
                var section=v.Type==2?(IDrSection)v.GetSection():null;
                int n=section!=null && sw.GetDocumentVisible(3) && d.Visible?
                    Items((object)v.GetFaceHatches()).OfType<IFaceHatch>().Count():0;
                var cut=section==null?null:new{label=section.GetLabel(),hatches=n,partial=section.GetPartialSection(),
                    auto_hatch=section.GetAutoHatch(),line=section.GetLineInfo()};
                var row=new{name=v.GetName2(),type=v.Type,orientation=v.Type==2?-1:Array.IndexOf(names,v.GetOrientationName()),
                    orientation_name=v.GetOrientationName(),box=(double[])v.GetOutline(),scale=v.ScaleDecimal,
                    visible=v.GetVisible(),stale=v.IsModelOutOfDate(),model=model==null?null:model.GetPathName(),
                    reference=v.GetReferencedModelName(),config=v.ReferencedConfiguration,cut};
                trace("bridge_view",row);
                if(bridge.Bolted){
                    BridgeCheck(row.box.Length==4 && (row.box[2]<=.232 || row.box[1]>=.064),
                        "view intrudes into title block "+row.name+" "+phase);
                    if(cut!=null)BridgeCheck(BridgeCutLine((double[])cut.line,assembly,cut.label),
                        "wrong native cut line "+row.name+" "+phase);
                }
                Need(Eq(row.model,At(modelFile)) && Eq(row.reference,row.model),"wrong or external drawing view");
                BridgeCheck(row.visible && !row.stale && row.box.Length==4 && row.box.All(Job.Finite) &&
                    row.box[0]>.005 && row.box[2]<.415 && row.box[1]>.005 && row.box[3]<.292 &&
                    Near(row.scale,row.orientation==7?.4:section!=null && cut.label=="C"?.35:assembly?.5:1),"drawing view "+row.name+" "+phase);
                return row;
            }).ToArray();
            var dimensions=all.SelectMany(v=>Items((object)v.GetDisplayDimensions()).Cast<IDisplayDimension>().Select(dd=>{
                var dim=(IDimension)dd.GetDimension2(0);
                var tol=(IDimensionTolerance)dim.Tolerance;
                var a=(IAnnotation)dd.GetAnnotation();
                return new{name=dim.FullName,mm=1000*dim.SystemValue,view=v.GetName2(),type=tol.Type,
                    dimension_type=dd.Type2,lower_mm=1000*tol.GetMinValue(),upper_mm=1000*tol.GetMaxValue(),
                    attachments=a.GetAttachedEntityCount3(),dangling=a.IsDangling(),overridden=dd.GetOverride(),
                    position=a.GetPosition(),attachment=BridgeAttachment(a)};
            })).ToArray();
            double datumX=Double.NaN;
            var datums=all.SelectMany(v=>Items((object)v.GetDatumTags()).OfType<IDatumTag>().Select(tag=>{
                var a=(IAnnotation)tag.GetAnnotation();
                if(bridge.Bolted){
                    datumX=((double[])a.GetPosition())[0];
                    BridgeCheck(BridgeMarkEdge(a,0),"datum A must attach to the lower support face "+phase);
                }
                return new{view=v.GetName2(),label=tag.GetLabel(),attached=BridgeAttached(a),attachment=BridgeAttachment(a)};
            })).ToArray();
            var gtols=all.SelectMany(v=>Items((object)v.GetGTols()).OfType<IGtol>().Select(g=>{
                var a=(IAnnotation)g.GetAnnotation();
                if(bridge.Bolted)BridgeCheck(BridgeMarkEdge(a,thickness),"parallelism must target upper face "+phase);
                int format=g.GetFormat();
                var frame=format==2 && g.GetFrameCount()>0?g.GetFrame(1) as IGtolFrame:null;
                string xml=frame==null?null:frame.GetSymbolXml();
                object symbols=format==1?g.GetFrameSymbols2(1):null,values=format==1?g.GetFrameValues(1):null;
                return new{view=v.GetName2(),format,xml,symbols,values,attached=BridgeAttached(a),attachment=BridgeAttachment(a)};
            })).ToArray();
            var finishes=all.SelectMany(v=>Items((object)v.GetSFSymbols()).OfType<ISFSymbol>().Select(sf=>{
                var a=(IAnnotation)sf.GetAnnotation();
                if(bridge.Bolted)BridgeCheck(BridgeMarkEdge(a,thickness),"finish must target upper face "+phase);
                int count=sf.GetTextCount();
                return new{view=v.GetName2(),symbol=sf.GetSymbolType(),count,maximum=count>0?sf.GetText(5):null,
                    value=count>0?sf.GetText(8):null,attached=sf.IsAttached() && BridgeAttached(a),attachment=BridgeAttachment(a)};
            })).ToArray();
            var rows=new List<object>();
            var targets=new Dictionary<string,string>();
            string table=assembly?BridgeBill(d,main,rows,targets):null;
            var balloons=all.SelectMany(v=>Items((object)v.GetNotes()).Cast<INote>().Where(n=>n.IsBomBalloon()).Select(n=>{
                var a=(IAnnotation)n.GetAnnotation();
                var attached=Items((object)a.GetAttachedEntities3()).OfType<IEntity>()
                    .Select(e=>e.GetComponent() as IComponent2).Where(c=>c!=null).ToArray();
                var c0=attached.Length==1?attached[0]:null;
                var row=new{view=v.GetName2(),number=n.GetBomBalloonText(true),target=c0==null?null:c0.GetPathName(),
                    instance=c0==null?null:c0.Name2,
                    leaders=Enumerable.Range(0,a.GetLeaderCount()).Select(i=>(double[])a.GetLeaderPointsAtIndex(i)).ToArray(),
                    text=n.GetText(),position=a.GetPosition(),linked=v.GetKeepLinkedToBOM(),
                    table=v.GetKeepLinkedToBOMName(),dangling=a.IsDangling(),attachments=a.GetAttachedEntityCount3()};
                if(bridge.Bolted && Eq(row.target,At(BridgeRam))){
                    BridgeCheck(n.LockPosition && BridgeRamRouting((double[])row.position,row.leaders),
                        "reopened ram balloon or leader displaced "+phase);
                }
                BridgeCheck(!String.IsNullOrEmpty(row.number) && targets.ContainsKey(row.number) &&
                    Eq(targets[row.number],row.target) && row.linked && row.table==table && !row.dangling &&
                    row.attachments==1 && n.GetBomBalloonTextStyle(true)==2 && row.text==row.number,"unlinked BOM balloon");
                return row;
            })).ToArray();
            BridgeRecord("sheet",new{file,phase,path=d.GetPathName(),read_only=d.IsOpenedReadOnly(),views,dimensions,
                datums,gtols,finishes,notes,note_sources=entries,rows,balloons,loaded=docs.Select(m=>m.GetPathName()).ToArray(),
                state=AxisText(d,"MR_State"),first_angle=properties[4]!=0,unit=d.LengthUnit});
            BridgeCheck(properties[4]!=0 && d.LengthUnit==0 && notes.Contains(HoldNote) &&
                views.Select(v=>v.orientation).OrderBy(i=>i).SequenceEqual(
                    assembly && bridge.Bolted?new[]{-1,-1,1,3,7}:new[]{-1,1,3,7}) &&
                (!assembly || !bridge.Bolted ||
                 views.Count(v=>v.type==2 && v.cut.label=="C" && v.cut.auto_hatch && !v.cut.partial && v.cut.hatches>0)==1) &&
                views.Count(v=>v.type==2 && v.cut.label=="B" && v.cut.auto_hatch && !v.cut.partial && v.cut.hatches>0)==1,
                "native views, units or section "+file+" "+phase);
            for(int i=0;i<views.Length;i++)for(int j=0;j<i;j++){
                var a=views[i].box;var b=views[j].box;
                BridgeCheck(a[0]>b[2] || b[0]>a[2] || a[1]>b[3] || b[1]>a[3],"overlapping views "+file+" "+phase);
            }
            var expected=assembly?new[]{bridge.L,thickness}:new[]{bridge.L,bridge.W,bridge.Hole,thickness};
            bool holes=bridge.Bolted && !assembly;
            if(holes)expected=expected.Concat(new[]{2*bridge.X,2*bridge.Y,6.6,11}).ToArray();
            BridgeCheck(dimensions.Length==expected.Length &&
                dimensions.All(r=>!r.overridden && !r.dangling && (r.attachments==1 || (holes && r.attachments==2))) &&
                dimensions.Count(r=>r.attachments==2)==(holes?2:0) &&
                dimensions.Select(r=>r.mm).OrderBy(x=>x).Zip(expected.OrderBy(x=>x),(x,y)=>Near(x,y,.001)).All(ok=>ok),
                "association or dimension "+file+" "+phase);
            if(holes){
                BridgeCheck(dimensions.Count(r=>r.attachments==2 && Near(r.mm,2*bridge.Y,.001) &&
                    ((double[])r.position)[0]>=.150+.0005*bridge.L && ((double[])r.position)[0]<=datumX-.012)==1,
                    "bolt pitch dimension overlaps datum A or plate "+phase);
            }
            if(assembly){
                BridgeCheck(balloons.Length==BridgeParts.Length && balloons.Select(x=>x.number).Distinct().Count()==BridgeParts.Length,
                    "one linked balloon per BOM item "+phase);
            }else{
                BridgeCheck(dimensions.Count(r=>r.type==2 && Near(r.mm,thickness) && Near(r.lower_mm,-.05) &&
                    Near(r.upper_mm,.05) && ((double[])r.position)[0]<.265 && views.Any(v=>v.orientation==3 && v.name==r.view))==1,
                    "drawing thickness tolerance "+phase);
                BridgeCheck(datums.Length==1 && datums[0].label=="A" && datums[0].attached &&
                    gtols.Length==1 && gtols[0].attached &&
                    (gtols[0].format==1 || ((gtols[0].xml??"").Contains("PARA") && gtols[0].xml.Contains("DatumLetter"))) &&
                    finishes.Length==1 && finishes[0].attached &&
                    ((finishes[0].maximum??"")+(finishes[0].value??"")).Contains("1.6"),"annotation readback "+phase);
            }
        }
        void BridgeInspectDrawing(string file,string phase,double t,bool publish){
            var d=AxisOpenSheet(file,true);
            BridgeReadSheet(d,file,phase,t);
            if(publish){
                string pdf=Path.ChangeExtension(file,".pdf");
                AxisPublish(d,file,pdf);Seal(pdf);
            }else CloseOwned();
            VerifyBytes();
        }
    }
}
