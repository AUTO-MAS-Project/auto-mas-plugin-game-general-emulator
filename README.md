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

# 通用模拟器适配

添加设备连接并填写 ADB 地址。可选启动程序及参数；不填写时直接连接已运行的模拟器或原生 Android 设备。

默认保留设备原有的分辨率和 DPI。如需按任务要求临时调整，请在对应设备的「连接设置」中开启「自动调整分辨率和 DPI」。托管结束后会尝试恢复原设置。

## 安装与发布

发行包为 `auto-mas-general-emulator-adapter`，插件 ID 为 `general_emulator_adapter`。
适用于 Python 3.12，宿主 SDK 版本须与 [pyproject.toml](pyproject.toml) 中的 `auto-mas-core` 依赖一致。
通过插件市场安装时由宿主提供 core，独立安装时需要提供兼容的 SDK wheel。

在 [PyPI 项目设置](https://pypi.org/manage/project/auto-mas-general-emulator-adapter/settings/publishing/) 核对可信发布者。
项目名填 `auto-mas-general-emulator-adapter`，仓库所有者填 `AUTO-MAS-Project`，仓库名填 `auto-mas-plugin-game-general-emulator`，工作流文件名填 `publish.yml`，环境名填 `pypi`。

默认分支和 PR 按插件声明匹配主仓的 `sdk/v*` 标签，验证构建和安装。手动运行 `publish.yml` 进行双平台严格验收，不上传。发布时，在默认分支的提交上打与 `pyproject.toml` 版本一致的 `v` 标签并推送；GitHub Actions 通过 Trusted Publishing 上传分发包。
