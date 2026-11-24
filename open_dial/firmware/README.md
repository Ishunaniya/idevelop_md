# EC200A 固件资料与交付物

| 交付 | 内容与验证状态 |
| --- | --- |
| [2026-06-30 R03A02 CP 升级包](fota_out_R03A02CP_20260630/README.md) | 基于 R02A04 底座，包含完整线刷集与 A/B FOTA。交付说明记录离线验证和真机待测项。 |
| [2026-07-31 旧框架 R03A02 完整 A/B FOTA](fota_out_R03A02_OLD_FRAMEWORK_20260731/README.md) | 包含 OTA、OBM 和升级工具，并附构建、校验和真机验收说明。 |

## 原始镜像 ZIP

- [2026-06-12 R02A04 出货底座](image_ec200a_ytl_Vbox_HT_eletric_B0608014916_SY0007751CV_20260612.zip)包含原出货镜像，`root.squashfs` 含当时的拨号程序。
- [2026-07-30 R03A02 源镜像](IMAGE_EC200ACNTAR03A02M2G_202607301530.zip)。
- [2026-07-31 R03A02 旧框架源镜像](IMAGE_EC200ACNTAR03A02M2G_OCPU_OLD_FRAMEWORK_20260731.zip)用于对应的完整 A/B FOTA 交付。

需要检查源包内部文件时，将对应 ZIP 解压到临时工作目录。交付目录内的镜像、线刷配置和校验清单按各批次一起使用。制作过程见 [固件升级案例](../cases/README.md)。
