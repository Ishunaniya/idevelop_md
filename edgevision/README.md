# EdgeVision 资料导航

本目录保存需求原文和技术报告。开发源码位于 `/home/tronlong/lyp/code/edgevision`，接口与实现按报告标注的源码提交查阅。

## 三份报告

| 报告及适用范围 | 直接入口 |
| --- | --- |
| [EdgeVision 总体报告](docs/edgevision分析报告.md)，核验至 `cb5fd06` | [人员检测](docs/edgevision分析报告.md#sub-5-5)、[高度限位](docs/edgevision分析报告.md#sub-5-6)、[构建与测试](docs/edgevision分析报告.md#sub-8-3)、[示例交付 ZIP](docs/edgevision分析报告.md#sub-8-9) |
| [冰雪四 API 调用链](docs/卷扬冰雪四个对外API调用链分析_0836b37.md)，源码 `aa67258` | [接口与 ABI 迁移](docs/卷扬冰雪四个对外API调用链分析_0836b37.md#section-3-4)、[构建和运行示例](docs/卷扬冰雪四个对外API调用链分析_0836b37.md#section-11-8)、[告警逐帧案例](docs/卷扬冰雪四个对外API调用链分析_0836b37.md#section-12-7) |
| [冰雪 UI 实现与板端验证](docs/evs_ice_ui/evs_ice_ui_核验与优化.md)，2026-10-21 历史宿主 | [两轮板端结果与原始证据](docs/evs_ice_ui/evs_ice_ui_核验与优化.md#ui-evidence)、[历史复现条件](docs/evs_ice_ui/evs_ice_ui_核验与优化.md#ui-reproduction) |

## 需求与设计

- 原始需求、业务范围及计划。[需求原文 V5.1](demand/中控智能安全功能需求说明v5.1.docx)、[需求整理稿](demand/中控智能安全功能需求规格说明书_整理稿.md)、[需求与时间计划核验](demand/项目需求与时间计划核验报告.md)
- 客户详细设计和接口要求。[详细设计原文](demand/中控详细设计说明书0921.docx)、[设计理解与核验](demand/中控详细设计说明书0921_理解与核验报告.md)

## 历史资料

资料提交 `6762489` 收录了 2026-11-19 的[高度限位示例](firmware/20261119/height_limit_example_20261119.zip)与[卷扬冰雪示例](firmware/20261119/winch_snow_example_20261119.zip)。这两份历史包含旧布局和随包平台库，使用各自包内的说明。`cb5fd06` 的生成步骤和验证结果见[交付 ZIP](docs/edgevision分析报告.md#sub-8-9)。

七份并入主报告或移出日常阅读入口的专题原文可在资料提交 `e585ac7` 按原路径查阅。更早的交付包、源码快照、设备核验和重锤模型验证材料见 `7c03819`。可在资料仓库根目录查阅这些版本。

```bash
git ls-tree -r --name-only e585ac7 -- edgevision/docs
git show 'e585ac7:edgevision/docs/evs_ice_ui/evs_ice_ui_接入实现方案.md'
git ls-tree -r --name-only 7c03819 -- edgevision/releases edgevision/archives edgevision/docs/validation
```
