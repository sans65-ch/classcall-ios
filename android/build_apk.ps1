# 打包发送端 APK：aapt2 -> javac -> d8 -> zipalign -> apksigner
$ErrorActionPreference = "Stop"
$SDK   = "C:\Android\Sdk"
$BT    = Join-Path $SDK "build-tools\34.0.0"
$AJAR  = Join-Path $SDK "platforms\android-34\android.jar"
$AAPT2 = Join-Path $BT "aapt2.exe"
$D8    = Join-Path $BT "d8.bat"
$ALIGN = Join-Path $BT "zipalign.exe"
$SIGN  = Join-Path $BT "apksigner.bat"
$proj  = $PSScriptRoot
$R8JAR = Join-Path $proj "tools\r8.jar"
$work  = Join-Path $proj "build"
$dist  = Join-Path $proj "..\dist_raw"
$ks    = Join-Path $proj "classcall.jks"
$alias = "classcall"
$pass  = "classcall2024"

# 签名配置：同目录下建一个 keystore.properties（已在 .gitignore 里，不会进仓库）
#   keystore=C:\path\to\my.jks
#   alias=myalias
#   storepass=你的密码
# 没有这个文件时用下面的默认值，并在第一次打包时自动生成 classcall.jks。
$props = Join-Path $proj "keystore.properties"
if (Test-Path $props) {
    Get-Content $props | ForEach-Object {
        $t = $_.Trim()
        if ($t -and -not $t.StartsWith("#") -and $t.Contains("=")) {
            $k, $v = $t.Split("=", 2)
            switch ($k.Trim().ToLower()) {
                "keystore"  { $ks    = $v.Trim() }
                "alias"     { $alias = $v.Trim() }
                "storepass" { $pass  = $v.Trim() }
            }
        }
    }
    Write-Host "签名配置：keystore.properties"
} else {
    Write-Warning "未找到 keystore.properties，使用默认测试签名（正式发布请自己生成一个）"
}

if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force $work, $dist, (Join-Path $work "classes"), (Join-Path $work "gen"), (Join-Path $work "dex") | Out-Null
$resZip = Join-Path $work "res.zip"
$baseApk = Join-Path $work "base.apk"
$unsigned = Join-Path $work "unsigned.apk"
$aligned = Join-Path $work "aligned.apk"

Write-Host "[1/6] aapt2 compile"
& $AAPT2 compile --dir (Join-Path $proj "res") -o $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "[2/6] aapt2 link"
& $AAPT2 link -o $baseApk -I $AJAR --manifest (Join-Path $proj "AndroidManifest.xml") --java (Join-Path $work "gen") --min-sdk-version 21 --target-sdk-version 34 --version-code 1 --version-name 1.0 $resZip
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[3/6] javac"
$sources = @()
$sources += (Get-ChildItem -Recurse -Path (Join-Path $proj "src") -Filter *.java | ForEach-Object { $_.FullName })
$sources += (Get-ChildItem -Recurse -Path (Join-Path $work "gen") -Filter *.java | ForEach-Object { $_.FullName })
& javac --release 11 -nowarn -encoding UTF-8 -classpath $AJAR -d (Join-Path $work "classes") $sources
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[4/6] d8"
$classes = @(Get-ChildItem -Recurse -Path (Join-Path $work "classes") -Filter *.class | ForEach-Object { $_.FullName })
# build-tools 34 自带的 d8（R8 8.2）遇到新版 javac（JDK 17+）生成的
# MethodParameters 属性会抛 NullPointerException，所以优先用新版 R8。
# 仓库里不带这个 18MB 的 jar，缺失时自动下载一次。
$R8URL = "https://dl.google.com/dl/android/maven2/com/android/tools/r8/8.13.25/r8-8.13.25.jar"
if (-not (Test-Path $R8JAR)) {
    New-Item -ItemType Directory -Force (Split-Path $R8JAR) | Out-Null
    Write-Host "    (下载 R8 8.13.25，约 18MB，只需一次)"
    try {
        Invoke-WebRequest -Uri $R8URL -OutFile $R8JAR -UseBasicParsing -TimeoutSec 300
    } catch {
        Write-Warning "R8 下载失败，退回 build-tools 自带的 d8（JDK 太新时可能报错）"
        Remove-Item $R8JAR -ErrorAction SilentlyContinue
    }
}
if (Test-Path $R8JAR) {
    & java -cp $R8JAR com.android.tools.r8.D8 --release --min-api 21 --lib $AJAR --output (Join-Path $work "dex") $classes
} else {
    & $D8 --release --min-api 21 --lib $AJAR --output (Join-Path $work "dex") $classes
}
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[5/6] package + align"
python (Join-Path $proj "merge_dex.py") $baseApk (Join-Path $work "dex\classes.dex") $unsigned
if ($LASTEXITCODE -ne 0) { throw "merge dex failed" }
& $ALIGN -f -p 4 $unsigned $aligned
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "[6/6] sign"
if (-not (Test-Path $ks)) {
    & keytool -genkeypair -v -keystore $ks -alias $alias -keyalg RSA -keysize 2048 -validity 10000 -storepass $pass -keypass $pass -dname "CN=ClassCall, OU=Class, O=ClassCall, L=Beijing, C=CN"
    if ($LASTEXITCODE -ne 0) { throw "keytool failed" }
}
$apk = Join-Path $dist "ClassCallSender.apk"
& $SIGN sign --ks $ks --ks-key-alias $alias --ks-pass "pass:$pass" --key-pass "pass:$pass" --v1-signing-enabled true --v2-signing-enabled true --out $apk $aligned
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }
& $SIGN verify --print-certs $apk
Write-Host "APK: $apk"
