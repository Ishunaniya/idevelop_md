# EdgeVision 资料导航

本目录保存 EdgeVision 的需求、技术分析、SDK交付包和历史核验资料。实际开发源码位于 `/home/tronlong/lyp/code/edgevision`；构建和源码 Git 操作应在该源码仓库执行。

**源码版本（2026-10-28）**：总体、冰雪及架构关系分析按 `feature/split-core-plugin-libs` 的 `e3e86d9` 更新；[统一demo](docs/edgevision分析报告.md#67-冰雪-demo-与-qt-quick-宿主)使用 image/camera/ui 子命令。现有SDK仍为下表版本，历史板测不自动覆盖新源码。高度限位专题分析的是另一分支的 `3dec8e4`，与本分支占位实现有区别。

## 按用途查找

| 你要做什么 | 阅读入口 |
| --- | --- |
| 第一次了解项目 | [整体分析报告](docs/edgevision分析报告.md) → [开发与协作指南](AGENTS.md) |
| 查业务需求和计划 | [需求整理稿](demand/中控智能安全功能需求规格说明书_整理稿.md)、[需求与时间计划核验](demand/项目需求与时间计划核验报告.md) |
| 查中控详细设计及接口要求 | [详细设计原文](demand/中控详细设计说明书0921.docx)、[理解与核验报告](demand/中控详细设计说明书0921_理解与核验报告.md) |
| 理解核心库和冰雪库的关系 | [架构关系、API差异及影响核验](docs/卷扬冰雪库与核心库_架构关系_API差异及影响核验.md) |
| 阅读冰雪算法、API和调用链 | [冰雪插件库分析报告](docs/evs_ice/evs_ice冰雪插件库分析报告.md)、[算法与API核验](docs/evs_ice/evs_ice_算法与API核验.md) |
| 阅读高度限位实现 | [高度限位插件库分析报告](docs/evs_height_limit/evs_height_limit高度限位开关插件库分析报告.md) |
| 理解历史冰雪UI实现（当前统一入口见总体报告6.7） | [UI逻辑分析](docs/evs_ice_ui/evs_ice_ui_逻辑分析.md)、[UI接入实现方案](docs/evs_ice_ui/evs_ice_ui_接入实现方案.md) |
| 查UI板端记录、日志和截图 | [实现与板端验证](docs/evs_ice_ui/evs_ice_ui_实现与板端验证.md)、[核验与优化](docs/evs_ice_ui/evs_ice_ui_核验与优化.md)；配套证据保存在同目录的 `validation_20261021/` 和 `review_20261021/` |
| 拿SDK或接入客户程序 | [客户接入说明](releases/卷扬冰雪客户接入说明_v1.md)，包版本见下表 |
| 查设备操作和重锤模型记录 | [设备目录与history核验](docs/validation/device_audit_172.20.10.9_20261019/设备evs目录与history核验.md)、[重锤模型核验与测试](docs/validation/zch_model_test_20261019/重锤模型核验与测试.md) |
| 查历史源码快照 | [归档清单](archives/edgevision_archive_20261020_231720/manifest.json)、[历史快照目录](archives/edgevision_archive_20261020_231720/) |

## 目录约定

```text
edgevision/
├── README.md                  # 资料导航
├── AGENTS.md                  # 开发与协作指南
├── demand/                    # 需求、设计、计划及配图
├── docs/                      # 总体分析和库关系报告
│   ├── evs_ice/               # 冰雪插件资料
│   ├── evs_height_limit/      # 高度限位插件资料
│   ├── evs_ice_ui/            # UI报告及配套日志、截图
│   └── validation/            # 设备和模型专项核验资料
├── releases/                  # SDK交付包与客户接入说明
│   ├── 427a3a6/               # 该提交的zip和完整解压目录
│   └── d6b63ba/               # 该提交的zip
└── archives/                  # 历史快照及旧目录留存
```

新增技术资料按模块放入 `docs/`；报告的日志、截图和证据包与对应报告就近存放。SDK按提交版本放入 `releases/`，保留完整包名和包内目录。历史源码快照及验证清单在 `archives/` 中整体保存。

## 现有SDK版本

| 源码提交 | 文件 | 使用说明 |
| --- | --- | --- |
| `427a3a6` | [SDK压缩包](releases/427a3a6/edgevision_winch_ice_sdk_rk3588_427a3a6_v1.zip)、[解压目录说明](releases/427a3a6/edgevision_winch_ice_sdk_rk3588_427a3a6_v1/README.md) | 现有客户接入说明配套版本；包内含 `VERSION.json`、`SHA256SUMS` 和运行记录 |
| `d6b63ba` | [SDK压缩包](releases/d6b63ba/edgevision_winch_ice_sdk_rk3588_d6b63ba_v1.zip) | 历史版本，按对应头文件、库和模型使用 |

各报告记录的提交、模型、平台和验证日期可能不同。源码检查、mock测试和板端记录各自保留原验证范围；2026-10-26的目录整理只调整资料位置和导航，没有新增算法构建或板端验收结论。

## 历史路径与资料完整性

2026-10-26整理后的路径对应关系：

| 原位置 | 现位置 |
| --- | --- |
| 根目录总体分析、库关系报告 | `docs/` |
| 根目录冰雪、高度限位报告 | `docs/evs_ice/`、`docs/evs_height_limit/` |
| `evs_ice/`、`evs_ice_ui/` | `docs/` 下对应同名目录 |
| 根目录设备核验、重锤模型测试目录 | `docs/validation/` 下对应同名目录 |
| `firmware/` | `releases/`，SDK按提交版本分目录 |
| `edgevision_archive_20261020_231720/` | `archives/edgevision_archive_20261020_231720/` |
| `test/`、`卷扬冰雪库与核心库_核验证据_20261022/` | `archives/` 下对应同名目录 |

整理前，`demand/核验材料/` 已为空，详细设计核验报告引用的四份附件缺失：正文索引、影子系统原文流程图、算法告警原文通用流程图、载荷附近人员原文架构图。原引用保留，便于后续补齐附件。

归档的 `test/` 只有空目录层级，`卷扬冰雪库与核心库_核验证据_20261022/` 也为空，均不能作为现存测试证据。报告中的 `/tmp/` 路径及外部源码路径保留原意，文件是否仍在需按阅读时的实际环境确认。
