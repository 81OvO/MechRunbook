# 在丝杠模组副本中换电机

输入为[原生丝杠模组](../axis/README.md)的完整工程和一件自备、获许可的 STEP 电机。识别器检查真实安装面、止口、方形四孔和 D 形输出轴。装配器从螺旋配合和刚性连接追溯联轴器、轴、机架与原电机，再核对指定模组的文件、特征、位姿和引用。只支持这一装配系列的已知拓扑，不能直接用于任意装配。几何识别不依赖电机文件名。

## 分开使用

1. 按[特征匹配](FIT.md)生成并复核 housing.step、rotor.step、fit.json。核对模型作者、使用权及单位。OCP 只用于识别、分割和几何测试。
2. 将下表所列输入复制到独立本地目录。所有装配和原图须来自受控工程且已审阅。拒绝链接、额外文件、混合版本与错误操作。保持原模型目录和新输出目录分离。不要让 SOLIDWORKS 自动引用外部同名文档。
3. 在源码根目录执行下列命令。示例中 4 是原机构的导程，单位 mm/转。应用程序、互操作程序集、模板、工具路径和输出由本机指定。先遵守[隔离与运行条件](../advanced/README.md)。对照可信上游逐件复核清单和预期摘要。index_package.py 只生成清单，不能证明来源或替代审批。

| 操作 | 独立输入目录 | 本次输出 |
| --- | --- | --- |
| retrofit | 原 17 件和上面三份识别结果 | 13 个模型及两张待更新原图。过期 PDF 不随行 |
| retrofit-draw | 前一步 15 件及同一 fit.json | 原图更新、重开、导出 PDF 和双向实测，共 17 件 |
| retrofit-verify | 上一步完整 17 件及同一 fit.json | 新实例先读原图、再读模型，核对字节、运动、限位、干涉 |

~~~powershell
$op = 'retrofit'
python -B examples/sw/retrofit/index_package.py $op 4 $folder $index
# 复核清单后，将可信摘要置于 $approvedSHA256
python -B examples/sw/advanced/run.py --controlled-local --tool $tool --app $app --part $part --assembly $asm --drawing $drawing --out $run --axis $op --lead-mm 4 --change-set $folder --manifest $index --expect-sha256 $approvedSHA256
python -I -B examples/sw/retrofit/audit.py $run
~~~

每步都用新目录、独立进程和对应清单。执行程序将输入额外复制到 reviewed-copy，随后仅编辑 lab/models 下的工作文件。替换前在副本中删除安装配合，保存重开并要求判错。错误机架隔离到 lab/removed，恢复后须逐件比对摘要、装配引用及配合图。真实变更通过后，核对 13 条保留配合的编号、引用和类型。新机架采用锁转同心及贴合，输入轴与联轴器采用刚性连接。D 形孔和四孔由识别结果派生。外露轴按原轴根分离，壳内转子、紧固件和螺纹不随之生成。材料、间隙和插入深度是设计假定。

无法通过严格退出检查时保留原始错误及完整证据，先审查身份、作业清理、事件、设置、输入、输出和关闭时序。仅在文档已关、已请求退出后出现 0xC0000005，且上述证据和功能核查全部成立时，可另行复算。

~~~powershell
python -I -B examples/sw/retrofit/audit.py $run --functional
~~~

该命令不产生 checked.json，既有 --source 仍只接收严格通过的原工程运行。不得用 --intake 编辑。发生其他异常应停止并核实现场，不能据此自动重试。每一步的后继都要单独核实固定摘要副本。

## 证据与适用范围

results.json 中的 migration、rollback、drive_fit、constraints 和 mechanism 分别记录配合差异、恢复、几何、实例状态及传动。逐件约束状态与整机自由度分开看。以两组刚性体、5 项轴线与轴向约束、5 项螺旋约束和 1 项防转约束推导，行程内剩下一个独立坐标。审计从原始位姿计算正反向导程，并验证重建后保持、平台反驱及离散干涉。用[等效控制模型](../../adams/axis/README.md)读取完整重开记录时，轴与联轴器的偏心惯量按平行轴定理折算。该模型仅用于简化软件试验。程序视口操作不涵盖人工拖动或连续全程避碰。

运行 test_change_set.py 测试隔离及拒绝路径。安装可选依赖后运行 test_fit.py 测试旋转、歧义及错误孔系。通用代码包不含真实电机、私有工程或厂商组件。
