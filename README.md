# 七圣召唤助手 · live14

Windows 上的 NPC 对局助手扩展。通过前台截图、模板匹配和 OCR 识别牌面，按当前状态选择出牌、换人、调和或结束回合。当前适配简体中文和 1440 × 900 客户区，队伍从左到右为雷电将军、刻晴、柯莱。

## 代码范围

本仓库包含 live14 策略、界面扩展、9 张识别模板、构建脚本和回归测试。基础客户端 live12 提供窗口输入、OCR、基础技能和手牌规则。它的原始源码不在本仓库中，构建 Windows 程序需要自行持有对应的原版文件。程序不会自动下载客户端。

- `src/live14.py` 处理元素附着、冻结、角色切换、料理使用、窗口恢复与分局日志。
- `src/build_live14.py` 校验原版 SHA-256，将扩展和测试写入新的可执行文件，并拒绝覆盖已有文件。
- `src/test_live14.py` 提供随程序运行的自检和本地场景回放。
- `scripts/ci.py` 在独立环境中测试扩展、模板及构建流程。

## 持续集成

推送、拉取请求和手动触发都会运行 GitHub Actions。Windows 和 Linux 使用 Python 3.13 检查源码与 PNG 文件，利用合成归档测试打包流程，并用最小的 live12 接口替身测试真实的 live14 决策分支。Linux 作业生成源码压缩包，保留 14 天。云端任务无须额外密钥，不运行游戏，不上传本地数据。

本地执行同样的检查，只需要 Python 3.13 标准库。

```sh
python -B -X utf8 scripts/ci.py
```

## Windows 本地构建和自检

将原版文件放在仓库外部，按实际位置修改下方第一行。在项目根目录使用 PowerShell 执行。

```powershell
$base = '..\live12\SevenSaintsSolo.exe'
New-Item -ItemType Directory -Force dist | Out-Null
py -3.13 src/build_live14.py $base dist/SevenSaintsSolo.exe
if ($LASTEXITCODE -ne 0) { throw '构建失败' }
$p = Start-Process .\dist\SevenSaintsSolo.exe -ArgumentList '--self-test' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw '自检失败' }
Get-Content "$env:LOCALAPPDATA\SevenSaintsSolo\live14-test.txt" -Encoding UTF8
```

完整回放还需要本地私有样本。将环境变量 `SOLO_REPLAY_DIR` 指向包含 `jean`、`fire`、`electro`、`kaeya`、`roll` 和 `settlement` 六个子目录的样本根目录，再使用 `--replay-local`。帧编号与预期状态见测试脚本。请勿提交截图、运行日志、统计表、本地路径或账号信息。

## 使用限制

仅用于 NPC 对局测试。保持游戏在前台，按 F8 可停止。使用自动操作前请自行核对游戏规则。角色识别受动画和遮挡影响，伤害估计没有覆盖全部护盾与特殊状态。中途接管无法还原此前的所有进食、支援和充能记录。

## 许可和来源

随附原版的 GNU GPL v3 许可文本，见 [LICENSE](LICENSE)。原版说明注明部分基础识别模板来自 BetterGI 0.68.0。游戏名称和图像归相应权利人所有。本项目为非官方工具。
