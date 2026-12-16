# HTS 板数据分析客户端（HTS Plate Analyzer）

[English](README.md) | **简体中文**

<img src="assets/icon.png" alt="HTS Plate Analyzer 图标" width="96" align="right">

一个离线运行的 Windows 桌面工具：把高通量筛选（HTS）板读数变成经过质控的
命中结果、化学信息学分析和可分享的报告，无需写代码，也不上传数据。

版本 **4.3.0** · 许可证 **GPL-3.0-or-later** · 仅用于科研

## 主要功能

- **纯本地运行**：板文件、化合物库、计算与报告都留在本机，不调用服务器、
  不需要账号、不发送遥测。
- **板导入与布局**：CSV/TXT 的宽表、带仪器元数据的导出文件；自动识别
  96 / 384 / 1536 孔板，支持列区间、孔位表达式、布局文件、按板自动判定四种
  对照方式。
- **质控与归一化**：逐板计算 Z′、Z、SSMD、信号背景比、动态范围、CV；提供常规
  与稳健归一化，以及校正行列系统漂移的 B-score。
- **命中判定**：z-score、B-score、抑制率、相对阴性对照抑制率、MAD 倍数、
  自定义表达式；支持抑制剂 + 激动剂双向判定和双向 z 口径；可做阈值扫描。
- **化学信息学**：RDKit 指纹与 PCA 化学空间、Butina 聚类、Murcko/BRICS
  片段富集、PAINS/BRENK/NIH 告警、2D/3D 结构与 SDF 导出。
- **报告**：单板与汇总交互式 HTML，中英文双语，支持 PDF、PPTX、Excel 和
  自包含单文件报告。

## 环境与安装

**已验证环境**：Windows 11 x64、Python 3.13.0。其他平台未经测试。

```powershell
git clone https://github.com/Hongdaliao/hts-plate-analyzer.git
cd hts-plate-analyzer

py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

[`requirements.txt`](requirements.txt) 固定了 v4.3.0 的直接及传递运行时依赖；
开发与测试请安装 `requirements-dev.txt`。如果你的 `python` 不是 3.13，请改用
`py -3.13` 或对应的 Python 解释器。

## 五步流程

1. **导入**：每块板一个文件，查看原始读数热图。
2. **布局**：确认对照与样品；默认列会随 96/384/1536 板型自动切换。
3. **化合物库**：映射化合物编号、SMILES 与库板。
4. **规则**：选择归一化、命中模式、阈值与可选分析。
5. **运行**：先预演，再生成报告和结果表。

详细说明见 [`docs/USAGE.zh-CN.md`](docs/USAGE.zh-CN.md)（English:
[`docs/USAGE.md`](docs/USAGE.md)）。

## 测试

测试在临时目录中即时生成合成的 96、384、1536 孔板，不依赖任何真实实验室数据。

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

覆盖板型解析、布局默认值、质控与归一化、B-score、自定义表达式、双向命中、
报告生成以及离屏 PySide6 界面冒烟测试。

## 打包 Windows 程序（可选）

```powershell
python -m pip install -r requirements-dev.txt
python build_exe.py --clean
```

脚本使用 PyInstaller onedir 模式，产物位于 `dist\HTS板数据分析_客户端\`。
分发时必须复制**整个文件夹**，不能只复制 exe。构建产物不进入 Git 仓库；如要
分发二进制，请阅读 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

## 目录结构

| 路径 | 用途 |
| --- | --- |
| `main.py` | Qt 程序入口 |
| `client/` | PySide6 界面、状态、后台线程与五步向导 |
| `htscore/` | 与界面无关的计算内核：解析、质控、统计、化学与报告 |
| `htscore/_vendor/` | 报告离线渲染用的未修改第三方 JavaScript |
| `tests/` | 自包含的合成数据测试套件 |
| `docs/` | 中英文使用说明 |
| `assets/` | 图标资源 |
| `tools/` | 可选辅助脚本 |
| `build_exe.py` | PyInstaller 构建脚本 |

## 重要限制

- **仅用于科研**，不是医疗器械或临床诊断软件；命中结果需要结合复筛、
  量效关系与领域专家判断，不能直接作为临床或生产决策依据。
- 板解析取第一个可用数值矩阵；非标准分隔符或复杂表格需先整理。运行完整
  流水线前应先预演并检查对照设置与阈值。
- v4.3.0 的原始板矩阵按分隔文本（CSV/TXT）读取；Excel 工作簿已用于布局文件、
  化合物库和结果导出，但尚不能直接作为原始板文件导入，请先导出为 CSV 或 TXT。
- 自定义公式/规则在本地以表达式求值，面向可信的用户输入，不是安全沙箱，
  不要执行来源不可信的公式。见 [`SECURITY.md`](SECURITY.md)。
- 3D 构象生成耗时较长，大命中集应限制 3D 数量或关闭该选项。

## 作者与版权

本项目由 **廖宏达（Hongda Liao，[@Hongdaliao](https://github.com/Hongdaliao)）**
独立创作，版权归作者所有。原始 Python 源文件带有版权与
`GPL-3.0-or-later` 的 SPDX 声明，详见 [`AUTHORS.md`](AUTHORS.md)。第三方组件
保留各自的版权与许可证。

## 贡献

欢迎提交可复现的缺陷报告、文档修订与聚焦的 Pull Request。开始前请阅读
[`CONTRIBUTING.md`](CONTRIBUTING.md)；安全问题请按 [`SECURITY.md`](SECURITY.md)
反馈。请勿在公开 Issue 中附上真实筛选数据或任何保密信息。

## 许可证与引用

本项目以 **GPL-3.0-or-later** 发布，详见 [`LICENSE`](LICENSE)。第三方组件
遵循各自许可证，声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 与
[`LICENSES/`](LICENSES)。

如在论文、报告或数据集发布中使用本软件，请按 [`CITATION.cff`](CITATION.cff)
引用。建议引用格式：

> 廖宏达（Hongda Liao）. (2026). *HTS Plate Analyzer* (Version 4.3.0)
> [Computer software]. https://github.com/Hongdaliao/hts-plate-analyzer
