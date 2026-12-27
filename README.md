# FDMNES Studio

轻量级 XANES 近边谱拟合桌面助手 | Windows x64 / Linux x64

FDMNES Studio 将结构输入、原生 FDMNES 计算和交互式辅助拟合集中在一个桌面窗口。使用已计算的原始理论谱时，可以离线快速调整展宽和搜索参数，无需反复运行 FDMNES。

## 下载与使用

从 [Releases](https://github.com/lain-x-9/fdmnes-studio/releases) 下载系统对应的软件包并完整解压。Windows 双击 `FDMNES-Studio.exe`，Linux 在图形桌面运行 `./FDMNES-Studio`。两者均使用内置运行环境，不需要安装 Python、浏览器插件或额外数值库。Linux 需要 X11 或 WSLg 以及常规图形系统依赖。

首次进行结构计算或原生复核时，选择本机安装的串行 FDMNES 可执行文件（Windows 常见文件名 `fdmnes_win64.exe`）。FDMNES 本体不包含在此项目内。

## 三项核心功能

| 功能 | 内容 |
| --- | --- |
| 结构输入 | POSCAR、CONTCAR、XYZ、完整原子列表的 P1 CIF；选择吸收原子、吸收边与计算选项，查看输入文件 |
| 原生计算 | 调用本机 FDMNES，在独立目录中生成输入、原谱、日志；兼容不支持 No_Check_Digit 的旧版 |
| 辅助拟合 | 导入 Athena .prj、.norm、CSV、FDMNES 原谱与已卷积谱；实时调整 7 个参数，固定能区快速搜索、比较搜索前后、导出 CSV 与方案 ZIP |

### 推荐工作流程

1. 选择实验谱和理论谱，确认能量列、强度列及能量单位。已有结构也可以先提交 FDMNES 计算。
2. 选择拟合能区，调整能量平移 ΔE、Gamma_hole、Gamma_max、Ecent、Elarg、E_cut 和 Gaussian（单位 eV）。
3. 点击“搜索卷积”，勾选需要优化的参数和搜索边界。默认搜索 ΔE、Gamma_max 与 Gaussian。
4. 点击“采用最优”，随后可点击“恢复搜索前”比较两组参数在同一能窗中的 NRMSE 和 R-factor。
5. 可选地用“原生复核”执行当前参数的一次 FDMNES 独立卷积。导出对比 CSV 或保存方案 ZIP 供复查。

已卷积 `_conv.txt` 和 `result.txt` 可以直接对比、平移及评分。要调节展宽或搜索卷积，需导入带 `E_edge` 文件头的未卷积、单一吸收边双列原谱。

详见 [中文使用说明](USAGE.zh-CN.txt)。

## 数值方法

本地计算使用 C 编译模块加速，包含能量相关的 Lorentzian FWHM、E_cut 和 Gaussian FWHM。原生卷积与本地卷积有独立的结果标识。搜索采用固定共同能窗、非负乘法强度缩放和逐轮缩小范围的网格搜索。NRMSE 以评分能窗内实验强度极差归一化；R-factor 为残差平方和除以实验强度平方和。边界参数和多个相近解应结合物理先验判断。搜索结果受提供的范围、采样和结构模型影响，不保证全局最优。更详细的近似和限制见使用说明。

计算目录在用户主目录下的 `FDMNES-Studio-runs`，软件不会改写 FDMNES 安装目录或已导入的实验文件。Athena 工程仅解析数据数组，不执行其中的代码。计算范围、吸收边和实验归一化需要使用者核对。

## 从源码构建

开发者可以在 Linux 上运行 `python3 build.py`。完整打包需 GCC、MinGW-w64、fonttools、Noto CJK 与 DejaVu 字体，构建脚本会下载并校验指定的 Python 运行时。将下载好的运行时归档放到 `.cache/` 可离线构建。仅运行算法测试时执行 `python3 build.py --kernel-only` 以及 `python3 -m unittest discover -s tests -v`。

最终用户只需要下载发布包，不需要上述开发工具。

## 项目状态

0.4.2 为早期科研辅助软件，当前支持单吸收边、单谱、串行 FDMNES，Windows 启动器尚未签名。具体数值核查建议使用与实际计算相同版本的 FDMNES。发现问题欢迎提交 Issue，附软件版本、操作步骤及可公开的最小复现文件，避免附上未发表的实验数据。

FDMNES 与 Athena 属于其各自项目。此仓库仅发布独立助手和合法再分发的运行组件；第三方运行组件许可证见 `packaging/`。
