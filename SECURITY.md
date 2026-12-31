# Windows 下载核验

## 看到「Windows 已保护你的电脑」时

先点「不运行」。保留原始 ZIP，暂缓转发。不要关闭 SmartScreen、添加排除项，或用管理员权限强行启动。

SmartScreen 会参考下载文件和发布者的信誉。0.7.0 和 0.7.1 的 Windows 启动器和卷积 DLL 均未签名。这个提示本身不能确定文件是否含恶意代码。如果 Windows 安全中心的「保护历史记录」有具体威胁名称，请保留隔离状态并记录名称与文件路径。

## 核对 0.7.1

从 [0.7.1 发布页](https://github.com/lain-x-9/fdmnes-studio/releases/tag/v0.7.1) 下载 Windows ZIP 和 SHA256SUMS.txt。在同一目录的 PowerShell 中执行以下只读检查。

```powershell
$file = 'FDMNES-Studio-0.7.1-Windows-x64.zip'
$line = @(Get-Content -LiteralPath .\SHA256SUMS.txt | Where-Object { $_.EndsWith("  $file") })
if ($line.Count -ne 1) { throw '找不到唯一对应的校验值' }
(Get-FileHash -LiteralPath $file -Algorithm SHA256 -ErrorAction Stop).Hash -eq ($line[0] -split ' ')[0]
```

仅当结果为 True 时文件与发布清单一致。校验不能代替发布者签名。请用本机 Defender 扫描解压目录，遇到具体威胁请保持隔离。

## 核对 0.7.0 的原始 ZIP

在下载目录打开 PowerShell，执行以下命令。命令只读取文件，不启动软件。

```powershell
$zip = Get-FileHash -Algorithm SHA256 -LiteralPath '.\FDMNES-Studio-0.7.0-Windows-x64.zip'
$zip.Hash -eq '36D357988FE2F65CDA14448D24BB30A0DCB4750F15566FA0325EEE5704FAB0A8'
```

- 返回 `False` 或报错时先停止。检查文件名、版本和下载来源，勿使用不一致的副本。
- 返回 `True` 仅说明 ZIP 与[该次构建](https://github.com/lain-x-9/fdmnes-studio/actions/runs/53002095127)的对应产物逐字节一致。它不能证明发布者身份、排除恶意代码或保证已解压目录没有变化。
- 在全新空目录中解压。右键解压目录，选择「显示更多选项」和「使用 Microsoft Defender 扫描」。如果组织要求使用已签名软件，等符合要求的版本发布。

### 文件校验值

以下 SHA-256 仅对应 [v0.7.0](https://github.com/lain-x-9/fdmnes-studio/releases/tag/v0.7.0)。其他版本请核对各自发布页的 `SHA256SUMS.txt`。

| 文件 | SHA-256 |
| --- | --- |
| FDMNES-Studio-0.7.0-Windows-x64.zip | `36d357988fe2f65cda14448d24bb30a0dcb4750f15566fa0325eee5704fab0a8` |
| FDMNES-Studio.exe | `cca525f23d4fb87dbec848651723cb84b9e9410890ddc01911bf46354f345fb3` |
| app/quickconv_core.dll | `568798590b564f17fc83209fe48ad5bdc15ae6c18835ae45433d18a2115ce274` |

在解压后的启动器所在目录，可以只读查看关键文件的哈希和签名状态。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\FDMNES-Studio.exe', '.\app\quickconv_core.dll'
Get-AuthenticodeSignature -LiteralPath '.\FDMNES-Studio.exe', '.\app\quickconv_core.dll' |
    Select-Object Path, Status, SignerCertificate
```

报告问题时请提供版本、原始下载地址、校验结果和脱敏后的提示文字。请勿公开未发表的实验数据、结构文件、用户名或本机路径。

参考微软的 [SmartScreen 信誉说明](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)、[Windows 安全中心扫描说明](https://support.microsoft.com/windows/experience/scan-an-item-with-windows-security)和 [Get-FileHash 文档](https://learn.microsoft.com/powershell/module/microsoft.powershell.utility/get-filehash)。
