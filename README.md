<!-- auto-mas:i18n
{
  "display_name_i18n": {
    "de_DE": "Allgemeiner Emulatoradapter",
    "sv_SE": "Allmän emulatoradapter",
    "zh_TW": "通用模擬器適配",
    "zh_CN": "通用模拟器适配",
    "en": "General Emulator Adapter",
    "ja": "汎用エミュレーター"
  },
  "description_i18n": {
    "de_DE": "Emulatoren und physische Android-Geräte über ADB anbinden.",
    "sv_SE": "Anslut emulatorer och fysiska Android-enheter via ADB.",
    "zh_TW": "透過啟動程式及 ADB 連線模擬器或原生 Android 裝置",
    "zh_CN": "通过启动程序及 ADB 连接模拟器或原生 Android 设备",
    "en": "Emulators and native Android devices through ADB",
    "ja": "ADB による Android デバイス管理"
  },
  "tags_i18n": {
    "de_DE": ["Emulator"],
    "sv_SE": ["Emulator"],
    "zh_TW": ["模擬器"],
    "zh_CN": [
      "模拟器"
    ],
    "en": [
      "emulator"
    ],
    "ja": [
      "エミュレーター"
    ]
  }
}
-->

<h1 align="center">AUTO-MAS · 通用模拟器适配</h1>

<p align="center">用 ADB 连接正在运行的安卓设备，也可让 AUTO-MAS 先启动模拟器。</p>

<p align="center">
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/forks"><img alt="Forks" src="https://img.shields.io/github/forks/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/commits/main"><img alt="最近提交" src="https://img.shields.io/github/last-commit/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/graphs/contributors"><img alt="贡献人数" src="https://img.shields.io/github/contributors/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/ci.yml?style=flat-square"></a>
  <a href="https://pypi.org/project/auto-mas-general-emulator-adapter/"><img alt="PyPI" src="https://img.shields.io/pypi/v/auto-mas-general-emulator-adapter?style=flat-square"></a>
  <a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/blob/main/LICENSE"><img alt="许可证" src="https://img.shields.io/github/license/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator?style=flat-square"></a>
</p>

<!-- maintainers:start -->
**主要负责人**　[@DLmaster361](https://github.com/DLmaster361)
<!-- maintainers:end -->

## 功能介绍

通过 ADB 把模拟器或安卓真机绑定到托管。设备已经启动时可以直接连接，需要自动启动模拟器时也可以指定启动程序和参数。默认保留设备原有的分辨率和 DPI。

## 首次使用

1. 在插件中心启用通用模拟器适配，在游戏管理中添加设备连接。
2. 填写 ADB 地址。使用真机或已启动的模拟器时，留空启动程序。
3. 在托管中选择这个设备，确认脚本能连接到目标实例。

如需临时调整画面，在设备的「连接设置」中开启「自动调整分辨率和 DPI」。托管结束后会尝试恢复原设置。

## 问题反馈

遇到问题或有功能建议，请前往 [AUTO-MAS 主仓 Issues](https://github.com/AUTO-MAS-Project/AUTO-MAS/issues) 反馈。

## 参与贡献

先阅读[插件开发与调试](https://doc.auto-mas.top/developer/plugins/fundamentals/develop.html)。设备发现、绑定与控制见[游戏适配指南](https://doc.auto-mas.top/developer/plugins/game-adapters.html)。插件源码位于 [src](https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/tree/main/src)，SDK 和第三方依赖见 [pyproject.toml](https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/blob/main/pyproject.toml)。历次更新见[更新日志](https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/blob/main/CHANGELOG.md)。

<details>
<summary>开发、测试与发布说明</summary>

### 发行与安装

发行包为 `auto-mas-general-emulator-adapter`，插件 ID 为 `general_emulator_adapter`。
适用于 Python 3.12，宿主 SDK 版本须与 [pyproject.toml](pyproject.toml) 中的 `auto-mas-core` 依赖一致。
通过插件市场安装时由宿主提供 core，独立安装时需要提供兼容的 SDK wheel。

在 [PyPI 项目设置](https://pypi.org/manage/project/auto-mas-general-emulator-adapter/settings/publishing/) 核对可信发布者。
项目名填 `auto-mas-general-emulator-adapter`，仓库所有者填 `AUTO-MAS-Project`，仓库名填 `auto-mas-plugin-game-general-emulator`，工作流文件名填 `publish.yml`，环境名填 `pypi`。

默认分支和 PR 按插件声明匹配主仓的 `sdk/v*` 标签，验证构建和安装。手动运行 `publish.yml` 进行双平台严格验收，不上传。发布时，在默认分支的提交上打与 `pyproject.toml` 版本一致的 `v` 标签并推送；GitHub Actions 通过 Trusted Publishing 上传分发包。

</details>

## 关于

### 特别鸣谢

- 感谢 [Android 开发者工具团队](https://developer.android.com/tools/adb) 提供 ADB 设备连接和调试工具。

### 贡献者

感谢以下贡献者对本项目做出的贡献

<a href="https://github.com/AUTO-MAS-Project/auto-mas-plugin-game-general-emulator/graphs/contributors">

  <img src="https://contrib.rocks/image?repo=AUTO-MAS-Project/auto-mas-plugin-game-general-emulator" />

</a>

### Star History

[![仓库 Star 趋势](https://api.star-history.com/chart?repos=AUTO-MAS-Project/auto-mas-plugin-game-general-emulator&type=date)](https://www.star-history.com/?repos=AUTO-MAS-Project/auto-mas-plugin-game-general-emulator&type=date)

### 官方社区

欢迎加入 AUTO-MAS 项目组官方社群！

- QQ 交流群：[957750551](https://qm.qq.com/q/bd9fISNoME)
- QQ 开发者交流群：[1094208135](https://qm.qq.com/q/MJYbfjwScM)
- Telegram：[@AUTO_MAS_top](https://t.me/AUTO_MAS_top)
