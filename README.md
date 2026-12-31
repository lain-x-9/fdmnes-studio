# FDMNES Studio

轻量级 XANES 近边谱拟合桌面助手 | Windows x64 / Linux x64

FDMNES Studio 将结构输入、原生 FDMNES 计算和交互式辅助拟合集中在一个桌面窗口。使用已计算的原始理论谱时，可以离线快速调整展宽和搜索参数，无需反复运行 FDMNES。

## 下载与使用

> **Windows 0.7.0 尚未签名。** 如果 SmartScreen 显示「Windows 已保护你的电脑」，请先点「不运行」，按[下载核验说明](SECURITY.md)检查原始 ZIP 和解压目录。请保留系统安全防护。

从 [Releases](https://github.com/lain-x-9/fdmnes-studio/releases) 下载系统对应的软件包并完整解压。Windows 双击 `FDMNES-Studio.exe`，Linux 在图形桌面运行 `./FDMNES-Studio`。两者均使用内置运行环境，不需要安装 Python、浏览器插件或额外数值库。Linux 需要 X11 或 WSLg 以及常规图形系统依赖。

首次进行结构计算或原生复核时，选择本机安装的串行 FDMNES 可执行文件（Windows 常见文件名 `fdmnes_win64.exe`）。FDMNES 本体不包含在此项目内。

## 快速上手

1. **导入实验谱**。优先使用带有能量和归一化吸收强度的两列文件（`Energy_eV,norm`），也可以使用 Athena 工程。
2. **导入结构**。支持 POSCAR、CONTCAR、XYZ 或含完整原子列表的 P1 CIF。确认吸收原子编号和自动识别的吸收边，点击「开始自动拟合」。默认使用 Green，计算半径 6 Å。
3. **查看叠图**。原谱计算完成后，软件在本地搜索并应用误差最低的一组参数。点击「恢复搜索前」比较初始谱，点击「导出 CSV」保存当前曲线。

**已有 FDMNES 原谱时**，直接导入实验谱和带 `E_edge` 头的未卷积理论谱，点「快速拟合」。此过程无需启动 FDMNES。已卷积的 `_conv.txt` 或 `result.txt` 可用于叠图、平移和评分。

## 快速拟合调整哪些参数

| 参数 | 搜索范围 | 到达边界时优先检查 |
| --- | --- | --- |
| ΔE 能量平移 | −10 至 +10 eV | 吸收边、能量单位和实验校准 |
| Gamma_max 末态展宽 | 2 至 18 eV | 峰后起伏与计算模型 |
| 高斯展宽 FWHM | 0 至 3 eV | 实验分辨率、原谱是否已经卷积。零值表示不加高斯展宽 |

这些范围是软件的初筛设置。程序不会自动扩大搜索范围。核空穴宽度 `Gamma_hole` 按**元素和吸收边**确定，先读本次原生日志，缺少有效值时根据原谱头查询[内置表](app/widths.py)。E_cut 沿用原谱，Ecent 和 Elarg 各取 30 eV。取消「自动拟合」即可手动修改。

宽度表覆盖当前能量参考表的 88 个元素、322 组元素与吸收边组合。数值取自 [XrayDB 公开数据](https://github.com/xraypy/XrayDB/tree/5d6cc37680563350c745be84df5daadcc50e6b5b/data_sources)，主要依据 [Krause 与 Oliver 表 1](https://srd.nist.gov/JPCRD/jpcrd137.pdf)，B 至 F 的 K 边采用 Keski-Rahkonen 与 Krause 数据。能量匹配使用 [LBNL 表 1-1](https://xdb.lbl.gov/Section1/Table_1-1.pdf)。边位不匹配或相邻吸收边难以区分时，请先核对实验数据。

### 拟合与导出

软件在共同能窗中比较计算谱与实验谱。目标范围为 E₀ − 15 至 E₀ + 50 eV。对同一吸收边的多组实验谱，程序复用一次结构计算并分别拟合。切换样品前请保存要保留的手动修改。

结果目录中，`summary.csv` 汇总各组参数、误差与宽度来源，`fit-001` 等子目录包含排名和曲线。点击「原生复核」可用本机 FDMNES 对当前参数重新卷积。软件只调整谱线参数，原子坐标保持不变。

详见 [中文使用说明](USAGE.zh-CN.txt)。

## 数值方法

本地计算使用 C 编译模块加速，包含能量相关的 Lorentzian FWHM、E_cut 和 Gaussian FWHM。原生卷积与本地卷积有独立的结果标识。搜索采用固定共同能窗、非负乘法强度缩放和逐轮缩小范围的网格搜索。NRMSE 以评分能窗内实验强度极差归一化；R-factor 为残差平方和除以实验强度平方和。边界参数和多个相近解应结合物理先验判断。搜索结果受提供的范围、采样和结构模型影响，不保证全局最优。更详细的近似和限制见使用说明。

计算目录在用户主目录下的 `FDMNES-Studio-runs`，软件不会改写 FDMNES 安装目录或已导入的实验文件。Athena 工程仅解析数据数组，不执行其中的代码。计算范围、吸收边和实验归一化需要使用者核对。

## 从源码构建

开发者可以在 Linux 上运行 `python3 build.py`。完整打包需 GCC、MinGW-w64、fonttools、Noto CJK 与 DejaVu 字体，构建脚本会下载并校验指定的 Python 运行时。将下载好的运行时归档放到 `.cache/` 可离线构建。仅运行算法测试时执行 `python3 build.py --kernel-only` 以及 `python3 -m unittest discover -s tests -v`。

最终用户只需要下载发布包，不需要上述开发工具。

## 项目状态

0.7.0 为早期科研辅助软件，当前支持一次计算一个吸收位点、单吸收边、多组实验谱和串行 FDMNES，Windows 启动器尚未签名。具体数值核查建议使用与实际计算相同版本的 FDMNES。发现问题欢迎提交 Issue，附软件版本、操作步骤及可公开的最小复现文件，避免附上未发表的实验数据。

FDMNES 与 Athena 属于其各自项目。此仓库仅发布独立助手和合法再分发的运行组件；第三方运行组件许可证见 `packaging/`。
