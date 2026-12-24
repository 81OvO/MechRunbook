using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    // Independent native reference fixture for examples/manufacture/welded.json.
    // The datum is the lower left corner of the underside. Units here are mm.
    internal sealed partial class ExampleModels {
        const string ShopBase="MR-240-01.SLDPRT",ShopRib="MR-240-02.SLDPRT",ShopTop="MR-240-00.SLDASM";
        const string ShopMaterial="MR_Stock",Stock="S235JR";
        const string BottomNote="底板下表面（-Z）    焊后加工    Ra ≤ 1.6 μm";
        const string WeldNote="两肋各双侧连续角焊    焊脚 z4    4 × 80    沿 Y 全宽";
        const string HoldNote="仅供设计评审，禁止据此加工。";

        object ShopCheckPart(IModelDoc2 d,string name,double length,double depth){
            var body=Body(d);
            var mass=(double[])body.GetMassProperties(1);
            var xyz=mass.Take(3).Select(x=>1000*x).ToArray();
            var volume=mass[3]*1e9;
            string raw,resolved;bool evaluated,linked;
            AxisProps(d).Get6(ShopMaterial,false,out raw,out resolved,out evaluated,out linked);
            var result=new{file=name,material=resolved,centroid_mm=xyz,volume_mm3=volume,faces=body.GetFaceCount()};
            trace("shop_part",result);
            Healthy(Features(d).Single(f=>f.Name=="MR_Plate"));
            Need(result.faces==6 && resolved==Stock && Near(xyz[0],length/2) && Near(xyz[1],40) &&
                 Near(xyz[2],depth/2) && Near(volume,length*80*depth,.01),"stock geometry or property mismatch");
            return result;
        }

        void ShopPart(string file,double length,double depth){
            var d=Create(1);
            AxisProperty(d,ShopMaterial,Stock);
            AxisProperty(d,"MR_Revision","A");
            Sketch(d,"MR_Plate",s=>Block(s,0,length,0,80),depth);
            Rebuild(d);ShopCheckPart(d,file,length,depth);
            Save(d,file);Seal(file);
            Results.Add(file,ShopCheckPart(Open(file),file,length,depth));
            CloseOwned();
        }

        object ShopInstances(IModelDoc2 model){
            var parts=Items((object)((IAssemblyDoc)model).GetComponents(false)).Cast<IComponent2>()
                .OrderBy(c=>Pose(c)[9]).ToArray();
            Need(parts.Length==3,"expected base and two ribs");
            return parts.Select((c,i)=>{
                var pose=Pose(c);
                string expected=i==0?ShopBase:ShopRib;
                double x=new[]{0d,46,186}[i],z=i==0?0:12;
                var target=new[]{1d,0,0,0,1,0,0,0,1,x*.001,0,z*.001,1,0,0,0};
                var part=(IModelDoc2)c.GetModelDoc2();
                Need(c.IsFixed() && !c.IsSuppressed() && Eq(c.GetPathName(),At(expected)) && Owned(part) &&
                    Eq(part.GetPathName(),At(expected)) && pose.Length==16 &&
                    pose.Zip(target,(a,b)=>Near(a,b,1e-8)).All(b=>b),"invalid welded instance");
                return new{instance=c.Name2,file=expected,pose,part=ShopCheckPart(part,expected,i==0?240:8,i==0?12:40)};
            }).ToArray();
        }

        void ShopDimensions(IModelDoc2 d,IModelDoc2 basePart,IView front,IView side){
            var edges=Items((object)Body(basePart).GetEdges()).Cast<IEdge>()
                .Select(edge=>new{edge,p=(double[])edge.GetCurveParams2()}).ToArray();
            var length=edges.Single(e=>Math.Abs(e.p[3]-e.p[0])>.23 && Near(e.p[1],0) && Near(e.p[2],.012));
            var width=edges.Single(e=>Math.Abs(e.p[4]-e.p[1])>.07 && Near(e.p[0],0) && Near(e.p[2],.012));
            var thickness=edges.Single(e=>Math.Abs(e.p[5]-e.p[2])>.01 && Near(e.p[1],0) && Near(e.p[0],0));
            AxisDimension(d,front,.173,.128,false,length.edge);
            var display=Items((object)front.GetDisplayDimensions()).Cast<IDisplayDimension>().Single();
            var tol=(IDimensionTolerance)((IDimension)display.GetDimension2(0)).Tolerance;
            tol.Type=2; // swTolBILAT
            bool set=tol.SetValues(-.0001,.0002);
            trace("shop_tolerance",new{set,tol.Type,min=tol.GetMinValue(),max=tol.GetMaxValue()});
            Need(set && tol.Type==2,"cannot assign native length tolerance");
            d.ClearSelection2(true);
            Need(front.SelectEntity(width.edge,false) && d.AddVerticalDimension2(.038,.190,0)!=null,"width dimension");
            d.ClearSelection2(true);
            AxisDimension(d,side,.346,.128,false,thickness.edge);
        }

        object ShopBill(IModelDoc2 d,IModelDoc2 model,IView view){
            var feature=Features(d).Single(f=>f.GetTypeName2()=="BomFeat");
            var b=(IBomFeature)feature.GetSpecificFeature2();
            var bom=Items((object)b.GetTableAnnotations()).Cast<IBomTableAnnotation>().Single();
            var t=(ITableAnnotation)bom;
            var types=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnType2(i,false)).ToArray();
            int item=Array.IndexOf(types,ItemNumberColumn),qty=Array.IndexOf(types,QuantityColumn),
                code=Array.IndexOf(types,PartNumberColumn),stock=Array.FindIndex(types,AxisPropertyColumn);
            Need(b.TableType==1 && t.RowCount==3 && types.Length==4 && item>=0 && qty>=0 && code>=0 &&
                stock>=0 && bom.GetColumnCustomProperty(stock)==ShopMaterial,"invalid table type or material binding");
            var parts=Items((object)((IAssemblyDoc)model).GetComponents(false)).Cast<IComponent2>().ToArray();
            var map=new Dictionary<string,string>();
            var rows=new List<object>();
            for(int i=0;i<t.RowCount;i++){
                string number,part;
                int count=bom.GetComponentsCount2(i,"",out number,out part);
                if(count<=0)continue;
                var cells=Enumerable.Range(0,t.ColumnCount).Select(j=>t.get_DisplayedText2(i,j,false)).ToArray();
                var instances=Items((object)bom.GetComponents2(i,"")).Cast<IComponent2>().ToArray();
                var row=new{number,part,count,cells,instances=instances.Select(c=>c.Name2).OrderBy(x=>x).ToArray()};
                trace("shop_row",row);
                string file=number=="1"?ShopBase:ShopRib;
                Need((number=="1" || number=="2") && count==(number=="1"?1:2) && cells[item]==number &&
                    cells[qty]==count.ToString() && cells[code]==part && part==Path.GetFileNameWithoutExtension(file) &&
                    cells[stock]==Stock && instances.Length==count && instances.All(c=>Eq(c.GetPathName(),At(file))) &&
                    row.instances.SequenceEqual(parts.Where(c=>Eq(c.GetPathName(),At(file))).Select(c=>c.Name2).OrderBy(x=>x)),
                    "inconsistent item, count, material or instance");
                map.Add(number,At(file));rows.Add(row);
            }
            var balloons=Items((object)view.GetNotes()).Cast<INote>().Where(n=>n.IsBomBalloon()).Select(n=>{
                var a=(IAnnotation)n.GetAnnotation();
                var target=Items((object)a.GetAttachedEntities3()).OfType<IEntity>()
                    .Select(e=>e.GetComponent() as IComponent2).Where(c=>c!=null).Single();
                var row=new{number=n.GetBomBalloonText(true),target=target.GetPathName(),instance=target.Name2,
                    text=n.GetText(),position=a.GetPosition(),linked=view.GetKeepLinkedToBOM(),table=view.GetKeepLinkedToBOMName()};
                trace("shop_balloon",row);
                Need(row.linked && row.table==feature.Name && !a.IsDangling() && a.GetAttachedEntityCount3()==1 &&
                    n.GetBomBalloonTextStyle(true)==2 && row.number==row.text && Eq(row.target,map[row.number]),"unlinked balloon");
                return row;
            }).ToArray();
            Need(map.Count==2 && balloons.Length==2 && balloons.Select(r=>r.number).Distinct().Count()==2,"missing item or balloon");
            return new{rows,balloons,instances=ShopInstances(model)};
        }

        void ShopSheet(bool assembly){
            string file=assembly?ShopTop:ShopBase;
            string id=Path.GetFileNameWithoutExtension(file),drw=id+".SLDDRW",pdf=id+".pdf";
            string label=assembly?"焊接底座":"底板加工图";
            var d=Create(3);
            var draw=(IDrawingDoc)d;
            SheetSize(draw);
            Need(!Views(draw).Any(),"empty A3 template required");
            var sheet=(ISheet)draw.GetCurrentSheet();
            var p=(double[])sheet.GetProperties2();
            sheet.SetProperties2((int)p[0],(int)p[1],1,assembly?2:1,true,p[5],p[6],p[7]!=0);
            draw.AutomaticViewUpdate=true;
            AxisProperty(d,"MR_DrawingNo",id);
            AxisProperty(d,"MR_DrawingName",label);
            draw.EditTemplate();
            try{
                foreach(var n in Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>()){
                    if(n.PropertyLinkedText=="$PRPSHEET:\"代号\"")n.PropertyLinkedText="$PRP:\"MR_DrawingNo\"";
                    if(n.PropertyLinkedText=="$PRPSHEET:\"名称\"")n.PropertyLinkedText="$PRP:\"MR_DrawingName\"";
                    if(n.GetText().Contains("材质 <未指定>") || n.PropertyLinkedText=="$PRPSHEET:\"材料\"" ||
                       n.PropertyLinkedText=="$PRPSHEET:\"材质\"")n.PropertyLinkedText=Stock;
                    if(n.PropertyLinkedText=="$PRPSHEET:\"质量\"")n.PropertyLinkedText="—";
                }
            }finally{draw.EditSheet();}
            string title=d.GetTitle();
            var model=Open(file);
            var names=Items((object)model.GetModelViewNames()).Cast<string>().ToArray();
            guard();int err=0;
            Need(names.Length>=8 && ReferenceEquals(sw.ActivateDoc3(title,false,2,ref err),d) && err==0,"lost sheet");
            if(assembly){
                var iso=AxisPlaceView(d,file,names[7],.149,.190,.5);
                AxisPlaceView(d,file,names[1],.149,.092,.5);
                Rebuild(d);sheet.SetScale(1,2,false,false);sheet.CustomPropertyView=iso.GetName2();
                AxisBill(d,iso,null,ShopMaterial);
            }else{
                var front=AxisPlaceView(d,file,names[1],.173,.190,1);
                var side=AxisPlaceView(d,file,names[3],.346,.190,1);
                Rebuild(d);sheet.SetScale(1,1,false,false);sheet.CustomPropertyView=front.GetName2();
                ShopDimensions(d,model,front,side);
            }
            Need(draw.ActivateView(""),"activate sheet");
            Note(d,id+"    /    "+label+"    ·    A",.033,.277,.0056);
            Note(d,"第一角法    /    mm    /    "+Stock,.297,.276,.0038);
            if(assembly){
                Note(d,"焊接要求",.286,.193,.0046);
                Note(d,WeldNote,.286,.178,.0035);
                Note(d,"肋板  8 × 80 × 40    中心距两端各 50",.286,.164,.0035);
                Note(d,"焊缝未建实体。工艺与检验要求待定。",.286,.150,.0035);
                Note(d,"底板长度方向为 X，宽度方向为 Y。肋板立于 +Z 面。",.035,.048,.0036);
            }else{
                Note(d,"加工要求",.035,.094,.0046);
                Note(d,BottomNote,.035,.079,.0038);
                Note(d,"成品长度范围    239.9 至 240.2 mm",.035,.065,.0038);
                Note(d,"宽度及厚度仅为名义尺寸，未注公差待定。",.035,.051,.0038);
            }
            Note(d,HoldNote,.035,.031,.004);
            Rebuild(d);Save(d,drw);Seal(drw);
            d=AxisOpenSheet(drw,true);
            draw=(IDrawingDoc)d;
            SheetSize(draw);
            var all=Views(draw).ToArray();
            var views=all.Select(v=>new{model=((IModelDoc2)v.ReferencedDocument).GetPathName(),
                reference=v.GetReferencedModelName(),name=v.GetName2(),orientation=Array.IndexOf(names,v.GetOrientationName()),
                box=(double[])v.GetOutline(),scale=v.ScaleDecimal,visible=v.GetVisible(),stale=v.IsModelOutOfDate()}).ToArray();
            var notes=Items((object)((IView)draw.GetFirstView()).GetNotes()).Cast<INote>().Select(n=>n.GetText()).ToArray();
            var dimensions=all.SelectMany(v=>Items((object)v.GetDisplayDimensions()).Cast<IDisplayDimension>().Select(dd=>{
                var dim=(IDimension)dd.GetDimension2(0);var tol=(IDimensionTolerance)dim.Tolerance;
                var a=(IAnnotation)dd.GetAnnotation();
                return new{mm=1000*dim.SystemValue,view=v.GetName2(),type=tol.Type,lower_mm=1000*tol.GetMinValue(),
                    upper_mm=1000*tol.GetMaxValue(),attachments=a.GetAttachedEntityCount3(),dangling=a.IsDangling(),
                    overridden=dd.GetOverride(),position=a.GetPosition()};
            })).OrderBy(r=>r.mm).ToArray();
            var info=new{views,notes,dimensions};
            trace("shop_sheet",info);
            Need(d.LengthUnit==0 && notes.Contains(id) && notes.Contains(label) && notes.Contains(HoldNote) &&
                notes.Contains(assembly?WeldNote:BottomNote) && views.Length==2 &&
                views.Select(v=>v.orientation).OrderBy(i=>i).SequenceEqual(new[]{1,assembly?7:3}) &&
                views.All(v=>Eq(v.model,At(file)) && Eq(v.reference,v.model) && !v.stale && v.visible &&
                    Near(v.scale,assembly?.5:1) && v.box.All(Job.Finite) && v.box[0]>.01 && v.box[2]<.41 &&
                    v.box[1]>.055 && v.box[3]<.265),"sheet identity, note or view mismatch");
            if(assembly)Results.Add("bom",ShopBill(d,(IModelDoc2)all[0].ReferencedDocument,all.Single(v=>v.GetOrientationName()==names[7])));
            else Need(dimensions.Length==3 && dimensions.All(r=>!r.overridden && !r.dangling && r.attachments==1) &&
                dimensions.Select(r=>r.mm).Zip(new[]{12d,80,240},(a,b)=>Near(a,b)).All(ok=>ok) &&
                dimensions[2].type==2 && Near(dimensions[2].lower_mm,-.1) && Near(dimensions[2].upper_mm,.2),
                "missing linked dimension or bilateral tolerance");
            Results.Add(drw,info);
            AxisPublish(d,drw,pdf);Seal(pdf);
        }

        internal void RunManufacture(){
            AxisDirectory();
            ShopPart(ShopBase,240,12);
            ShopPart(ShopRib,8,40);
            ShopSheet(false);
            var d=Create(2);
            Insert(d,ShopBase,0,0,0,true);
            Insert(d,ShopRib,46,0,12,true);
            Insert(d,ShopRib,186,0,12,true);
            Rebuild(d);ShopInstances(d);
            Save(d,ShopTop);Seal(ShopTop);
            Results.Add(ShopTop,ShopInstances(Open(ShopTop)));CloseOwned();
            ShopSheet(true);
            VerifyBytes();
            Need(artifacts.Count==7 && Directory.GetFileSystemEntries(dir).Length==7,"unexpected outputs");
            Results.Add("sha256",artifacts);
        }
    }
}
