# 用项目内置运行时启动应用（不依赖系统 Python / conda）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$py = Join-Path $root 'runtime\python\python.exe'
if (-not (Test-Path $py)) {
    Write-Error "未找到内置运行时：$py`n请按 docs/05-runtime.md §3.1 构建。"
}

& $py -m app.main @args
