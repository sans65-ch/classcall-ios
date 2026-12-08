# 班级远程点名 ClassCall

> 老师在电脑上开着接收端，学生在手机上点一下，电脑立刻全屏显示并用语音播报
> 「请 张三 同学 到办公室」。

一套能直接用在教室里的远程叫号系统：**一个 Windows 接收端 + 三个发送端**（安卓 / iOS / 网页）。

## 下载直接用

不想自己编译的话，直接在 [Releases](../../releases) 里下成品：

| 文件 | 说明 |
|---|---|
| `ClassCall-Receiver.exe` | Windows 接收端（免安装单文件，双击就能跑） |
| `ClassCall-Sender.apk` | 安卓发送端，装上就能用 |

（下载下来想改名成「班级点名-接收端.exe」之类的中文名也没问题，不影响运行。）

这两个包由 GitHub Actions 自动编译（见 `.github/workflows/release.yml`：Windows 上打 exe、
Linux 上打 apk，然后一起发到 Releases），不需要任何私人密钥。

注意：CI 编译用的是每次临时生成的签名密钥（仓库里不存私钥），所以覆盖升级安装时
Android 可能会要求先卸载旧版。要长期维护就按下面「安卓」那节用自己的 keystore 重新编译。

## 它解决什么问题

教室里想叫某个学生出来，要么让同学传话，要么打电话。这个项目让「叫号」变成点一下的事：

- 学生在手机上输入姓名和目的（打一个字就弹名单候选，避免打错）；
- 电脑先核对名单 —— **名字不在名单里直接屏蔽**，不出声也不全屏；
- 名字对得上就**全屏大字 + 语音连播**，播报期间音量自动拉到 100%，播完还原；
- 播完自动关闭全屏，程序继续在后台等下一次呼叫；
- 手机和电脑不在同一个网络也能用（公网中继 + 6 位通道码）。

## 功能

| 功能 | 说明 |
|---|---|
| 语音播报 | Windows 自带中文语音（SAPI），语速、遍数、间隔可调 |
| 名单校验 | 一字不差匹配；对不上就静默屏蔽 |
| 全屏提示 | 播报时全屏大字，触屏点右上角红色 X 立即停止并关闭 |
| 音量托管 | 播报时强制 100%，结束后恢复原来的音量和静音状态 |
| 局域网直连 | UDP 广播自动发现电脑，TCP 一行 JSON 提交，延迟极低 |
| 跨网络 | 走公开中继 ntfy.sh，手机填 6 位通道码即可，不用自己架服务器 |
| 免安装网页版 | 接收端内置 HTTP 服务，手机浏览器打开就能叫号，可加到主屏幕 |
| 多台电脑 | 发送端可保存多台电脑（名称自填 + 固定 IP），发送前先选设备 |
| 自适应分辨率 | 接收端界面按屏幕缩放，小屏 / 大屏 / 高分屏都不溢出 |

## 目录结构

    receiver/            Windows 接收端（Python 3 + tkinter）
      main.py            入口（DPI 感知）
      ui.py              界面（自适应分辨率、全屏播报、触屏关闭）
      core.py            名单解析与维护
      net.py             UDP 发现 + TCP 叫号服务
      call.py            语音引擎（SAPI、音量托管、队列）
      relay.py           公网中继（ntfy.sh）
      websend.py         内置网页发送端（HTTP 45680）
      assets/            图标 + assets/web/（网页版页面）
      ClassCallReceiver.spec   PyInstaller 打包配置

    android/             安卓发送端（纯 framework Java，无 AndroidX）
      src/  res/  AndroidManifest.xml
      build_apk.ps1      命令行打包（aapt2 + javac + d8 + apksigner）
      merge_dex.py
      make_icons.py      生成各尺寸启动图标

    ios/                 iOS 发送端（SwiftUI）
      ClassCall.xcodeproj
      ClassCall/         源码 + Assets.xcassets
      iOS打包说明.txt
      iOS云编译说明.txt

    docs/                使用说明 / 源码说明

## 快速开始

### 1. 电脑端

需要 Windows + Python 3.8+（只用标准库）。

    cd receiver
    python main.py

第一次运行 Windows 会问是否允许通过防火墙，**记得勾选专用网络和公用网络**，
否则手机连不上。

打包成单文件 exe（需要 pyinstaller + comtypes）：

    cd receiver
    python make_icon.py
    python -m PyInstaller ClassCallReceiver.spec --distpath ..\dist_raw --workpath ..\build --noconfirm

### 2. 手机端

**安卓**：用 Android SDK（build-tools 34 / platform 34）打包

    cd android
    powershell -ExecutionPolicy Bypass -File build_apk.ps1

签名用的密钥放在 android/keystore.properties（已在 .gitignore 里，不要提交）：

    keystore=C:/path/to/your.jks
    alias=youralias
    storepass=yourpassword

没有这个文件时会用默认路径自动生成一个新密钥。仓库里**不包含任何签名文件**。

第一次打包会自动下载 R8（约 18MB，用于生成 dex；JDK 较新时 SDK 自带的 d8 会崩），
之后走本地缓存 `android/tools/r8.jar`（已在 .gitignore 里）。

**iOS**：需要 macOS + Xcode，打开 ios/ClassCall.xcodeproj，把 Bundle Identifier
改成自己的，选 Apple ID 签名后运行。没有 Mac 可以用 GitHub Actions 云编译
（.github/workflows/build-ios.yml），详见 ios/iOS云编译说明.txt。

**网页版**：什么都不用装。接收端启动后，手机连同一个 WiFi，浏览器打开
http://电脑IP:45680 （地址显示在接收端界面上）。

## 通信协议

    发现      UDP 45678   客户端发 {"t":"ping"}
                           服务端回 {"t":"pong","app":"class-call","tcp":45679,"total":55}

    叫号      TCP 45679   一行 JSON + 换行符，服务端回一行 JSON
                           {"t":"call","name":"张三","purpose":"到办公室"}
                        -> {"t":"ack","ok":true,"code":"queued","name":"张三"}
                        -> {"t":"ack","ok":false,"code":"blocked","msg":"..."}

    网页版    HTTP 45680  GET /   /api/ping   /api/roster    POST /api/call
    跨网络    HTTPS       POST https://ntfy.sh/classcall-<通道码>，body 是上面的 call JSON

完整字段说明见 docs/源码说明.txt。

## 已知限制

- **名字必须一字不差**：名单里没有的姓名会被静默屏蔽，这是故意的。
- **跨网络依赖 ntfy.sh**：公共免费通道，极端情况下可能不稳定；通道码相当于房间口令，不要公开。
- **iOS 必须在 Mac 上编译**：苹果的限制，Windows 无法打包 ipa。
- **网页版需要同一 WiFi**：它是电脑提供的页面，出了这个网络就打不开。
- **图标素材**：assets/ 和 res/mipmap-* 里的卡通图标来自网络（搜索引擎图片），
  仅供学习交流使用。要商用请自行替换 —— 接收端跑 receiver/make_icon.py、
  安卓跑 android/make_icons.py、iOS 换 AppIcon.appiconset/icon-1024.png 即可。

## 许可

MIT，见 LICENSE。
