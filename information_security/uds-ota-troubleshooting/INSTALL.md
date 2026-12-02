# 安装与外发

本目录是可独立分发的 Cursor Agent Skill：`uds-ota-troubleshooting`。

## 目录结构

```text
uds-ota-troubleshooting/
├── SKILL.md                          # 主流程（必读）
├── reference.md                      # 地址 / NRC / 错误码速查
├── INSTALL.md                        # 本说明
└── scripts/
    └── decode_j1939_ota_trace.py     # PCAN .trc 显示屏 OTA 解码
```

## 接收方怎么用

任选其一：

### 方式 A：个人 Skill（推荐，全项目可用）

把整个 `uds-ota-troubleshooting` 文件夹复制到个人 Agent Store 的 skills 目录，例如：

```text
%LOCALAPPDATA%\Cursor\AgentStores\cursor_agent_stores\<你的store-id>\files\skills\uds-ota-troubleshooting\
```

或 Cursor 文档说明的个人 skills 路径（以本机 Cursor 版本为准）。复制后新开对话即可。

### 方式 B：项目 Skill

复制到目标仓库：

```text
<项目根>/.cursor/skills/uds-ota-troubleshooting/
```

与该仓库一起给协作者用。

### 方式 C：对话里点名

即使未自动命中，也可说：

> 按 uds-ota-troubleshooting skill 排查这份 `.trc`

## 解码脚本依赖

- Python 3.10+（使用标准库即可，无第三方依赖）
- 输入：PCAN-Explorer 风格 `.trc`（文本；脚本按 GBK 容错读入）

```bash
python scripts/decode_j1939_ota_trace.py "抓包.trc" --output ./output/decoded.json
```

## 外发打包

在上级目录打包整夹即可，例如 zip：

```text
uds-ota-troubleshooting.zip
└── uds-ota-troubleshooting/   # 保持这一层文件夹名
    ├── SKILL.md
    ├── reference.md
    ├── INSTALL.md
    └── scripts/...
```

**注意**

- 本 skill 不含须保密的 PDF 规范原文；接收方若需规范全文，请另行合规分发。
- 地址约定（如 HMI=`0x28`、TBOX 通知=`0x4A`、VCU 帧）来自实车/搅拌车基线；其他车型以抓包与项目协议为准。
