# 装配打开、迁移及宿主退出 · Reopen, relocation and shutdown

~~~sh
python -B -m mechrunbook reopen tools
python -B -m mechrunbook reopen review examples/reopen/fixture.json
python -B -m mechrunbook reopen review examples/reopen/stale.json
~~~

[双目录夹具](fixture.json) 为合成记录，几何和宿主复核为 PASS。[旧目录引用](stale.json) 中第二次打开仍指向原目录，预期 FAIL。两例均不证明装配真实可动。

在可信来源留存输入文件的 SHA-256。可用 `--expect-sha256 HEX` 绑定请求原始字节，用 `--package DIR` 从指定解压目录重算本次交付件摘要。默认只核记录，package_status 为 NOT_RUN。工具只读取清单中的同级普通文件。记录内目录只用于比较。下面用合成字节验证文件核对功能，不打开 CAD。

~~~python
import json, tempfile
from pathlib import Path
from mechrunbook.reopen import review
data = json.loads(Path("examples/reopen/fixture.json").read_bytes())
with tempfile.TemporaryDirectory() as d:
    for file in data["files"]:
        (Path(d) / file).write_bytes(("synthetic-" + file).encode())
    assert review(data, package=d)["package_status"] == "PASS"
    (Path(d) / data["entry"]).unlink()
    assert review(data, package=d)["status"] == "FAIL"
~~~

## 采集和判定

有基准但尚未采集打开记录时，显式填写 `"runs": []`。打开、迁移及宿主结论均为 UNVERIFIED。文件清单一致不能证明打开成功。已知的清单不符、以全固定件满足活动要求仍为 FAIL。

- 按版次准备独立基准。assembly 为一层总装和同级 SLDPRT，part 为单件，AP203、AP214 为自包含的交换几何。files 是主文件及依赖的 SHA-256 小写值，不能靠文件名识别设计版次。多层总装请另用 [delivery](../delivery/README.md) 配合逐层查验。
- bodies 用稳定实体 ID 对应质心 mm、体积 mm³、面数。center_mm 为允许的三维距离差，relative_volume 为体积相对差。fixed 指示各组件固定状态。原生组件 poses 是三根正交单位轴顺次展开再加位移 mm。旋转元素合计二范数容差 1e−7。仅有质心时，两端均填空对象，orientation_checked 保持 false。
- 每轮使用独立 id，记录本轮实际文件、目录、所有同级完整绝对引用、主件的 opens、重建结果与 pending 数。只支持 Windows 本地绝对目录。warning 32 需核重建，无警告填 0，未采集填 null。保留未决警告与缺失重建。relocation 为 true 时须有两个不同目录的成功记录。同目录重开不能代替迁移。
- host 记录进程退出码、监督作业码、关联异常事件 ID 和关档结果。无证据用 null。关档失败、异常退出或事件使严格总判为 ERROR，同时保留 open_status、functional_status。worker 3 保持 UNVERIFIED。不能用另一轮正常退出覆盖失败。
- purpose 是 geometry、motion 或 limited。交换件、单件或全部固定时活动要求失败。其余情况须用 [articulation](../articulation/README.md) 另验。重建、程序拖动、视口、真人拖动和异机互不代替。工具不启动宿主，不推断用户端失败原因。

## English

With a reference inventory but no observations, use `"runs": []`. Opening, relocation and host status stay UNVERIFIED even if every file matches. Package mismatches and motion requests for fully fixed assemblies still fail.

The synthetic fixture passes a geometry-only review. The stale example fails because a reference still points to the original folder. Provide a separately trusted input byte digest with `--expect-sha256 HEX`. Without `--package DIR`, only recorded inventories are compared. With it, the caller selects a local directory and each listed peer is hashed again. Recorded directory strings are never followed.

Use flat assembly plus SLDPRT peers, a single part, or self-contained AP203/AP214 geometry. Match revision and lowercase SHA-256 inventories, stable body IDs, face counts, centroids in mm and volumes in mm³. The tolerances are Euclidean center error and relative volume error. For each native peer, provide its fixed flag and three consecutive right-handed unit axes followed by translation in mm. Empty pose maps on both sides leave orientation unchecked. Rotation error uses the Euclidean norm of all nine entries with tolerance 1e−7.

Keep one ID per session, a local absolute Windows directory, full resolved peer paths, top-level opens and rebuild observations. A successful rebuild must clear pending work. Warning 32 is handled with rebuild evidence. Use null for missing warnings. Relocation requires two distinct successful directories. Check process and worker exit codes, document closure and associated incident IDs separately. Any incident or abnormal exit remains ERROR even when the function worked. Worker code 3 or missing host evidence remains UNVERIFIED.

The purpose is geometry, motion or limited. Static or exchange geometry fails a motion requirement. Movable candidates still require a separate articulation review. This audit of supplied evidence cannot authenticate the records or prove hand dragging, operation on a second machine or the cause of an import failure.
