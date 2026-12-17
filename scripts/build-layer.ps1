# Builds the pipeline dependency layer for Lambda (Python 3.12, Linux arm64) from any OS.
# Run from the repo root before `sam build`:  .\scripts\build-layer.ps1
# uv reports progress on stderr, which Windows PowerShell 5.1 would treat as an error: judge success by exit code only.
$out = Join-Path $PSScriptRoot '..\.build\pipeline-layer'
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force (Join-Path $out 'python') | Out-Null
$env:UV_NO_PROGRESS = '1'
& (Join-Path $PSScriptRoot '..\.venv-tools\Scripts\uv.exe') pip install --quiet `
  --target (Join-Path $out 'python') `
  --python-platform aarch64-manylinux2014 --python-version 3.12 --only-binary :all: `
  -r (Join-Path $PSScriptRoot '..\backend\requirements-lambda.txt')
if ($LASTEXITCODE -ne 0) { throw 'layer dependency install failed' }
$mb = [math]::Round(((Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 1)
"pipeline layer ready: $mb MB (Lambda limit: 250 MB unzipped, function + layers)"
