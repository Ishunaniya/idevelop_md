# EdgeVision 资料导航

本目录保存需求原文和技术报告。开发源码位于 `/home/tronlong/lyp/code/edgevision`，接口与实现按报告标注的源码提交查阅。

## 接入与需求

| 用途 | 入口 |
| --- | --- |
| 了解整体架构、人员检测和高度限位 | [EdgeVision 总体分析](docs/edgevision分析报告.md) |
| 接入业务库和核对 ABI | [业务共享库的链接与部署](docs/edgevision分析报告.md#sub-8-8)、[客户头、类型与 ABI 迁移](docs/edgevision分析报告.md#sub-9-1) |
| 接入卷扬冰雪 | [四个对外 API 调用链](docs/卷扬冰雪四个对外API调用链分析_0836b37.md)、[冰雪库与核心库的架构关系](docs/卷扬冰雪库与核心库_架构关系_API差异及影响核验.md) |
| 查原始需求、功能范围和计划 | [需求原文 V5.1](demand/中控智能安全功能需求说明v5.1.docx)、[需求整理稿](demand/中控智能安全功能需求规格说明书_整理稿.md)、[需求与时间计划核验](demand/项目需求与时间计划核验报告.md) |
| 核对客户详细设计及接口 | [详细设计原文](demand/中控详细设计说明书0921.docx)、[设计理解与核验](demand/中控详细设计说明书0921_理解与核验报告.md) |

## 历史专题

| 用途 | 入口 |
| --- | --- |
| 旧冰雪插件设计及 API | [冰雪插件库分析](docs/evs_ice/evs_ice冰雪插件库分析报告.md)、[算法与 API 核验](docs/evs_ice/evs_ice_算法与API核验.md) |
| 高度限位专题历史实现 | [高度限位插件库分析](docs/evs_height_limit/evs_height_limit高度限位开关插件库分析报告.md)，适用于专题所标注分支 |
| 旧 Qt 冰雪界面的设计及板端结果 | [UI 逻辑](docs/evs_ice_ui/evs_ice_ui_逻辑分析.md)、[接入方案](docs/evs_ice_ui/evs_ice_ui_接入实现方案.md)、[板端验证](docs/evs_ice_ui/evs_ice_ui_实现与板端验证.md)、[核验与优化](docs/evs_ice_ui/evs_ice_ui_核验与优化.md)。日志和截图位于同目录的 `validation_20261021/` 和 `review_20261021/` |
| 旧架构下的操作步骤 | [开发与协作指南](AGENTS.md)，正文步骤适用于 `e3e86d9`，另有人员分支专项补充 |

## 历史资料

旧交付包、源码快照、设备核验及重锤模型验证材料可在资料提交 `7c03819` 中按原路径查阅。在资料仓库根目录可用以下命令列出文件。

```bash
git ls-tree -r --name-only 7c03819 -- edgevision/releases edgevision/archives edgevision/docs/validation
```
