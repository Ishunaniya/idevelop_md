# EdgeVision 资料导航

本目录保存需求原文、技术报告、SDK 交付包及历史核验证据。实际开发源码位于 `/home/tronlong/lyp/code/edgevision`。查源码实现时以对应报告标注的提交为准，使用交付包时以包内头文件、库、模型和说明为准。

## 当前接入与需求

| 用途 | 入口 |
| --- | --- |
| 了解整体架构、人员检测和高度限位 | [EdgeVision 总体分析](docs/edgevision分析报告.md) |
| 接入业务库和核对 ABI | [业务共享库的链接与部署](docs/edgevision分析报告.md#sub-8-8)、[客户头、类型与 ABI 迁移](docs/edgevision分析报告.md#sub-9-1) |
| 接入卷扬冰雪 | [四个对外 API 调用链](docs/卷扬冰雪四个对外API调用链分析_0836b37.md)、[冰雪库与核心库的架构关系](docs/卷扬冰雪库与核心库_架构关系_API差异及影响核验.md) |
| 查原始需求、功能范围和计划 | [需求原文 V5.1](demand/中控智能安全功能需求说明v5.1.docx)、[需求整理稿](demand/中控智能安全功能需求规格说明书_整理稿.md)、[需求与时间计划核验](demand/项目需求与时间计划核验报告.md) |
| 核对客户详细设计及接口 | [详细设计原文](demand/中控详细设计说明书0921.docx)、[设计理解与核验](demand/中控详细设计说明书0921_理解与核验报告.md) |

## SDK 交付包

2026-11-17 是这里按交付日期记录的最近一份。该 ZIP 包内的冰雪库为 SONAME 2，当前报告所述新接口为 SONAME 3。接入时按实际使用的头库版本选说明。

| 版本 | 下载及配套说明 |
| --- | --- |
| 2026-11-17 | [冰雪交付包](releases/edgevision-winch_snow-20261117.zip)，内含源码包、示例包和 `winch_snow.md) |
| 2026-11-13 | [历史冰雪交付包](releases/edgevision-winch_snow-20261113.zip)，内含 SONAME 1 的冰雪库 |
| 2026-11-04 | [历史冰雪交付包](releases/edgevision-winch_snow-20261104.zip)，内含另一版 SONAME 1 的冰雪库 |
| `427a3a6` | [RK3588 ZIP](releases/427a3a6/edgevision_winch_ice_sdk_rk3588_427a3a6_v1.zip)、[对应客户接入说明](releases/卷扬冰雪客户接入说明_v1.md)。ZIP 内含说明、SHA256 清单、源码和板端运行记录 |
| `d6b63ba` | [历史 RK3588 ZIP](releases/d6b63ba/edgevision_winch_ice_sdk_rk3588_d6b63ba_v1.zip) |

## 历史实现与验证记录

| 用途 | 入口 |
| --- | --- |
| 旧冰雪插件设计及 API | [冰雪插件库分析](docs/evs_ice/evs_ice冰雪插件库分析报告.md)、[算法与 API 核验](docs/evs_ice/evs_ice_算法与API核验.md) |
| 高度限位专题历史实现 | [高度限位插件库分析](docs/evs_height_limit/evs_height_limit高度限位开关插件库分析报告.md)，适用于专题所标注分支 |
| 旧 Qt 冰雪界面的设计及板端结果 | [UI 逻辑](docs/evs_ice_ui/evs_ice_ui_逻辑分析.md)、[接入方案](docs/evs_ice_ui/evs_ice_ui_接入实现方案.md)、[板端验证](docs/evs_ice_ui/evs_ice_ui_实现与板端验证.md)、[核验与优化](docs/evs_ice_ui/evs_ice_ui_核验与优化.md)。日志和截图位于同目录的 `validation_20261021/` 和 `review_20261021/` |
| 设备及重锤模型记录 | [设备目录与操作记录核验](docs/validation/device_audit_172.20.10.9_20261019/设备evs目录与history核验.md)、[重锤模型验证](docs/validation/zch_model_test_20261019/重锤模型核验与测试.md) |
| 旧架构下的操作步骤 | [开发与协作指南](AGENTS.md)，正文步骤适用于 `e3e86d9`，另有人员分支专项补充 |
| 旧源码及复核前后证据 | [历史归档](archives/edgevision_archive_20261020_231720/)、[151 项快照清单](archives/edgevision_archive_20261020_231720/manifest.json)、[2026-10-21 核验结论](archives/edgevision_archive_20261020_231720/audit_20261021/verification/核验结论.md) |

## 目录与清理

```text
edgevision/
├── demand/    需求与设计原文、整理稿、计划和配图
├── docs/      总体与接入分析、模块专题、设备和模型验证
├── releases/  SDK 交付压缩包及配套客户文档
└── archives/  历史源码快照、清单、差异和原始核验证据
```

以下是基于资料提交 `ad17157` 的清理记录。移除两份解包副本，共 202 个文件，检出目录的逻辑体积减少约 101.39 MiB。

| 路径 | 处理结果 |
| --- | --- |
| `releases/427a3a6/edgevision_winch_ice_sdk_rk3588_427a3a6_v1/` | **已移除解压副本，约 55.89 MiB。** 原 51 个文件的内容、可执行位和符号链接均可从 [保留的 ZIP](releases/427a3a6/edgevision_winch_ice_sdk_rk3588_427a3a6_v1.zip) 恢复。 |
| `archives/edgevision_archive_20261020_231720/files/` | **已移除解包副本，约 45.50 MiB。** 151 个相对路径和文件内容均可从 [保留的原 TAR](archives/edgevision_archive_20261020_231720/workspace.tar.gz) 恢复。原两份副本有 19 个文件的可执行位不同，解包按 TAR 记录恢复。 |
| `releases/edgevision-winch_snow-20261104.zip`、`…-20261113.zip` | 两份合计约 145.62 MiB，属于不同日期的交付物。可在确认客户回溯、版本对照和回滚需求后移出日常目录。 |
| `archives/edgevision_archive_20261020_231720/audit_20261021/before.tar.gz` | 保留。它是核验前快照，与 `workspace.tar.gz` 存在内容差异，核验结论也引用了它。 |
| `demand/`、专题报告和原始核验附件 | 保留。原始需求、标注截图、设备日志和校验清单用于复核；专题报告按原版本阅读。 |

原检出版本仍可通过资料提交 `ad17157` 查询。

2026-10-26 的目录迁移记录见资料提交 `8dc6fe3`。详细设计核验报告提到的四份原文截图附件当时已缺失，已提交的需求和设计原文仍可从上面的入口查阅。
