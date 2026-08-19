$ErrorActionPreference = "Stop"

$python = "C:\Users\dohyu\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = (Get-Command python -ErrorAction Stop).Source
}

$localTools = Join-Path $PSScriptRoot ".build-tools"
if (Test-Path -LiteralPath $localTools) {
    $env:PYTHONPATH = $localTools
}
$pythonRoot = Split-Path -Parent $python
$env:TCL_LIBRARY = Join-Path $pythonRoot "tcl\tcl8.6"
$env:TK_LIBRARY = Join-Path $pythonRoot "tcl\tk8.6"

$excludedModules = @("numpy", "scipy", "pandas", "matplotlib", "PIL", "lxml", "openpyxl")
$excludeArgs = foreach ($module in $excludedModules) { "--exclude-module"; $module }
& $python scripts\verify_licenses.py
if ($LASTEXITCODE -ne 0) {
    throw "라이선스 검증에 실패했습니다. (종료 코드: $LASTEXITCODE)"
}
$dataArgs = @(
    "--add-data", "THIRD_PARTY_NOTICES.md:.",
    "--add-data", "licenses:licenses",
    "--add-data", "assets\dayblock-icon-256.png:assets"
)
& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name DayBlock --icon "assets\DayBlock.ico" --manifest DayBlock.manifest @dataArgs @excludeArgs app.py
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller 빌드에 실패했습니다. (종료 코드: $LASTEXITCODE)"
}
Copy-Item -LiteralPath "THIRD_PARTY_NOTICES.md" -Destination "dist\THIRD_PARTY_NOTICES.md" -Force
Copy-Item -LiteralPath "licenses" -Destination "dist\licenses" -Recurse -Force
Write-Host "`n완료: dist\DayBlock.exe"
