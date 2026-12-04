@echo off
cd /d "%~dp0"
title 推送 iOS 源码到 GitHub

echo ================================================
echo   把 iOS 发送端源码推到 GitHub (sans65-ch)
echo ================================================
echo.

where git >nul 2>nul
if errorlevel 1 (
  echo [错误] 这台电脑没找到 git，请先安装 Git for Windows。
  pause
  exit /b 1
)

git remote get-url origin >nul 2>nul
if errorlevel 1 (
  git remote add origin https://github.com/sans65-ch/classcall-ios.git
)
git branch -M main

echo 正在推送…… 如果弹出 GitHub 登录窗口，请用 sans65-ch 登录并授权。
echo.
git push -u origin main
if errorlevel 1 (
  echo.
  echo [失败] 常见原因：
  echo   1. 仓库 classcall-ios 建的时候勾了 README / .gitignore，需要删掉仓库重建成空的
  echo   2. 登录的不是 sans65-ch 账号
  echo   3. 网络问题，重新双击一次这个文件即可
  echo.
  pause
  exit /b 1
)

echo.
echo [成功] 已经推上去了，Actions 会自动开始编译。
echo 打开： https://github.com/sans65-ch/classcall-ios/actions
start "" https://github.com/sans65-ch/classcall-ios/actions
pause
