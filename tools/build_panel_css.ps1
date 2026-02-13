Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$input = "panel/static/panel.input.css"
$output = "panel/static/panel.css"
$config = "tailwind.panel.config.js"

Write-Host "[panel-css] Building $output from $input ..." -ForegroundColor Cyan
npx tailwindcss@3.4.17 -c $config -i $input -o $output --minify
if ($LASTEXITCODE -ne 0) {
  throw "[panel-css] Build failed with exit code $LASTEXITCODE"
}

Write-Host "[panel-css] Build completed." -ForegroundColor Green
