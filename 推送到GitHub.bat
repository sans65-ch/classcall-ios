@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ================================================
echo   把 iOS 发送端源码推到 GitHub（sans65-ch）
echo ================================================
echo.
echo 前提：先在 GitHub 上建一个空仓库，名字必须是 classcall-ios
echo       建的时候 **不要** 勾选 README / .gitignore / license
echo       地址：https://github.com/new
echo.
pause

git remote remove origin >nul 2>nul
git remote add origin https://github.com/sans65-ch/classcall-ios.git
git branch -M main

echo.
echo 正在推送…… 如果弹出 GitHub 登录窗口，登录你自己的账号即可。
echo.
git push -u origin main

if errorlevel 1 (
  echo.
  echo [失败] 请检查：
  echo   1. 仓库 classcall-ios 是否已经建好（且没有任何初始化文件）
  echo   2. 登录的是不是 sans65-ch 这个账号
  echo.
  pause
  exit /b 1
)

echo.
echo [成功] 已经推上去了。
echo 浏览器打开下面这个地址看编译进度：
echo   https://github.com/sans65-ch/classcall-ios/actions
echo.
start "" https://github.com/sans65-ch/classcall-ios/actions
pause
