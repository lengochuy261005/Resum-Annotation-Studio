# Run once on your own Windows PC. Downloads official language data only; CVs never leave machine.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Find-Tesseract {
    if ($env:TESSERACT_CMD -and (Test-Path $env:TESSERACT_CMD)) { return $env:TESSERACT_CMD }
    $cmd = Get-Command tesseract.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @("$env:ProgramFiles\Tesseract-OCR\tesseract.exe", "${env:ProgramFiles(x86)}\Tesseract-OCR\tesseract.exe", "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe")
    foreach ($p in $candidates) { if (Test-Path $p) { return $p } }
    return $null
}
$exe = Find-Tesseract
if (!$exe) {
    if (!(Get-Command winget -ErrorAction SilentlyContinue)) { throw "Install Tesseract from https://tesseract-ocr.github.io/tessdoc/Installation.html then rerun this script." }
    winget install --id UB-Mannheim.TesseractOCR --exact --accept-package-agreements --accept-source-agreements
    $exe = Find-Tesseract
    if (!$exe) { throw "Tesseract not detected. Reopen PowerShell, verify installation, rerun script." }
}
$folder = Join-Path $PSScriptRoot 'tessdata'
New-Item -ItemType Directory -Force $folder | Out-Null
foreach ($lang in @('eng','vie','osd')) {
    $target = Join-Path $folder "$lang.traineddata"
    if (!(Test-Path $target) -or (Get-Item $target).Length -lt 10000) {
        $tmp = "$target.download"
        Invoke-WebRequest -Uri "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/$lang.traineddata" -OutFile $tmp
        if ((Get-Item $tmp).Length -lt 10000) { throw "Download failed: $lang" }
        Move-Item -Force $tmp $target
    }
}
$installed = & $exe --list-langs --tessdata-dir $folder
$installed
if ($LASTEXITCODE -ne 0 -or !($installed -contains 'vie') -or !($installed -contains 'eng')) { throw "OCR language validation failed." }
Write-Host "OK: Vietnamese and English are available. Open Studio and click Kiem tra lai." -ForegroundColor Green
