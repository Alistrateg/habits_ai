# Manga Asistent — Windows uchun avtomatik o'rnatuvchi
# Ishlatish: o'ng tugma -> "Run with PowerShell"

$ErrorActionPreference = 'Stop'
$InstallDir = 'C:\habits_ai'
$Branch     = 'claude/shu-buyicha-manga-skill-81piaj'
$ZipUrl     = "https://github.com/Alistrateg/habits_ai/archive/refs/heads/$Branch.zip"

function Step($n, $text) {
    Write-Host ""
    Write-Host "[$n/5] $text" -ForegroundColor Cyan
}
function Ok($text)   { Write-Host "  OK: $text" -ForegroundColor Green }
function Fail($text) { Write-Host ""; Write-Host "XATO: $text" -ForegroundColor Red }

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Find-Python {
    Refresh-Path
    foreach ($cmd in @('python', 'python3', 'py')) {
        $exe = (Get-Command $cmd -ErrorAction SilentlyContinue)
        if (-not $exe) { continue }
        try {
            # Windows'dagi soxta "python" yorliqlari Store'ni ochadi — ularni chetlab o'tamiz
            $v = & $cmd -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $v -match '^3\.(\d+)$' -and [int]$Matches[1] -ge 10) {
                return @{ Cmd = $cmd; Version = $v }
            }
        } catch { }
    }
    return $null
}

Write-Host ""
Write-Host "===============================================" -ForegroundColor Magenta
Write-Host "   Manga Asistent — o'rnatish" -ForegroundColor Magenta
Write-Host "===============================================" -ForegroundColor Magenta

# --- 1. Python -------------------------------------------------------------
Step 1 "Python tekshirilmoqda..."
$py = Find-Python
if ($py) {
    Ok "Python $($py.Version) allaqachon o'rnatilgan"
} else {
    Write-Host "  Python topilmadi. winget orqali o'rnatilmoqda (bir necha daqiqa)..."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail @"
winget topilmadi (Windows 10 eski versiyasi bo'lishi mumkin).
Python'ni qo'lda o'rnating: https://www.python.org/downloads/
O'rnatishda "Add python.exe to PATH" katagiga BELGI QO'YING,
keyin shu skriptni qaytadan ishga tushiring.
"@
        Read-Host "`nYopish uchun Enter"; exit 1
    }
    winget install --id Python.Python.3.12 --source winget `
        --accept-package-agreements --accept-source-agreements --silent
    $py = Find-Python
    if (-not $py) {
        Fail @"
Python o'rnatildi, lekin PATH'da topilmadi.
Shu PowerShell oynasini YOPING, yangisini oching va skriptni qayta ishga tushiring.
"@
        Read-Host "`nYopish uchun Enter"; exit 1
    }
    Ok "Python $($py.Version) o'rnatildi"
}
$Python = $py.Cmd

# --- 2. Kodni yuklab olish -------------------------------------------------
Step 2 "Bot kodi yuklab olinmoqda..."
if (Test-Path $InstallDir) {
    Write-Host "  $InstallDir allaqachon mavjud."
    $ans = Read-Host "  Ustiga yozilsinmi? Saqlangan ma'lumot (data.json) qoladi [ha/yo'q]"
    if ($ans -notmatch '^(ha|h|y|yes)$') {
        Write-Host "  O'tkazib yuborildi — mavjud kod ishlatiladi."
    } else {
        $keep = @()
        foreach ($f in @('data.json', '.env')) {
            $p = Join-Path $InstallDir $f
            if (Test-Path $p) { $keep += ,@($f, (Get-Content $p -Raw)) }
        }
        Remove-Item $InstallDir -Recurse -Force
        $fresh = $true
    }
} else { $fresh = $true }

if ($fresh) {
    $tmpZip = Join-Path $env:TEMP 'habits_ai.zip'
    $tmpDir = Join-Path $env:TEMP 'habits_ai_x'
    if (Test-Path $tmpDir) { Remove-Item $tmpDir -Recurse -Force }

    $ProgressPreference = 'SilentlyContinue'   # yuklashni sezilarli tezlashtiradi
    Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
    Expand-Archive -Path $tmpZip -DestinationPath $tmpDir -Force

    $inner = Get-ChildItem $tmpDir -Directory | Select-Object -First 1
    Move-Item $inner.FullName $InstallDir
    Remove-Item $tmpZip, $tmpDir -Recurse -Force -ErrorAction SilentlyContinue

    foreach ($pair in $keep) {
        Set-Content -Path (Join-Path $InstallDir $pair[0]) -Value $pair[1] -NoNewline
        Ok "$($pair[0]) saqlab qolindi"
    }
    Ok "Kod joylandi: $InstallDir"
}

Set-Location $InstallDir

# --- 3. Kutubxonalar -------------------------------------------------------
Step 3 "Kutubxonalar o'rnatilmoqda (bir-ikki daqiqa)..."
$VenvPy = Join-Path $InstallDir '.venv\Scripts\python.exe'
if (-not (Test-Path $VenvPy)) { & $Python -m venv .venv }
& $VenvPy -m pip install --quiet --upgrade pip
& $VenvPy -m pip install --quiet -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Fail "Kutubxonalarni o'rnatib bo'lmadi. Internet ulanishini tekshiring."
    Read-Host "`nYopish uchun Enter"; exit 1
}
Ok "Kutubxonalar tayyor"

# --- 4. Sozlamalar ---------------------------------------------------------
Step 4 "Sozlamalar"
$EnvFile = Join-Path $InstallDir '.env'

if (Test-Path $EnvFile) {
    $ans = Read-Host "  .env allaqachon bor. Qayta to'ldirilsinmi? [ha/yo'q]"
    $doEnv = $ans -match '^(ha|h|y|yes)$'
} else { $doEnv = $true }

if ($doEnv) {
    Write-Host ""
    Write-Host "  Uchta narsa kerak. Yozganingiz faqat shu kompyuterda qoladi." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  1) Telegram bot token — @BotFather -> /mybots -> API Token"
    do { $tg = (Read-Host "     Token").Trim() } while (-not $tg)

    Write-Host ""
    Write-Host "  2) Anthropic API kalit — console.anthropic.com -> API keys"
    Write-Host "     (yozayotganda ekranda ko'rinmaydi — bu normal)"
    $sec = Read-Host "     Kalit" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    $key  = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim()
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)

    Write-Host ""
    Write-Host "  3) Telegram ID'ingiz — @userinfobot ga /start yozing"
    do { $uid = (Read-Host "     ID").Trim() } while ($uid -notmatch '^\d+$')

    $envBody = @"
TELEGRAM_BOT_TOKEN=$tg
ANTHROPIC_API_KEY=$key
DATA_FILE=data.json
DEFAULT_TZ=Asia/Tashkent
ALLOWED_USER_IDS=$uid
CLAUDE_MODEL=claude-sonnet-5
CLAUDE_EFFORT=low
CLAUDE_MAX_TOKENS=4096
ENABLE_FALLBACKS=true
HISTORY_LIMIT=40
"@
    # BOM'siz UTF-8: Set-Content -Encoding UTF8 (PS 5.1) BOM qo'shadi va
    # python-dotenv birinchi kalitni "﻿TELEGRAM_BOT_TOKEN" deb o'qiydi.
    [IO.File]::WriteAllText($EnvFile, $envBody, (New-Object Text.UTF8Encoding $false))

    Ok ".env yozildi"
}

# --- 5. Ishga tushirish yorlig'i -------------------------------------------
Step 5 "Ishga tushirish yorlig'i yaratilmoqda..."
$Runner = Join-Path $InstallDir 'botni-yoqish.cmd'
@"
@echo off
title Manga Asistent
cd /d "$InstallDir"
"$VenvPy" -m bot.main
echo.
echo Bot to'xtadi. Yopish uchun istalgan tugmani bosing.
pause >nul
"@ | Set-Content -Path $Runner -Encoding ASCII

$Desktop = [Environment]::GetFolderPath('Desktop')
$sc = (New-Object -ComObject WScript.Shell).CreateShortcut(
        (Join-Path $Desktop 'Manga Asistent.lnk'))
$sc.TargetPath       = $Runner
$sc.WorkingDirectory = $InstallDir
$sc.Save()
Ok "Ish stolida 'Manga Asistent' yorlig'i paydo bo'ldi"

Write-Host ""
Write-Host "===============================================" -ForegroundColor Green
Write-Host "   Tayyor!" -ForegroundColor Green
Write-Host "===============================================" -ForegroundColor Green
Write-Host ""
Write-Host "Bot hozir ishga tushadi. Telegram'da botingizga /start yozing."
Write-Host ""
Write-Host "MUHIM: bu oyna yopilsa bot to'xtaydi va eslatmalar kelmaydi." -ForegroundColor Yellow
Write-Host "Keyingi safar ish stolidagi 'Manga Asistent' yorlig'idan yoqasiz." -ForegroundColor Yellow
Write-Host ""
Read-Host "Botni yoqish uchun Enter bosing"

& $VenvPy -m bot.main
Write-Host ""
Read-Host "Bot to'xtadi. Yopish uchun Enter"
