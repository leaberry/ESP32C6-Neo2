$ErrorActionPreference = 'Stop'
if (!$env:IDF_TOOLS_PATH) { $env:IDF_TOOLS_PATH = 'C:\Espressif' }
if (!$env:IDF_PATH) { $env:IDF_PATH = "$env:IDF_TOOLS_PATH\frameworks\esp-idf-v5.5.5" }
$env:IDF_COMPONENT_MANAGER = '0'
$bin = "$env:IDF_TOOLS_PATH\python_env\idf5.5_py3.11_env\Scripts"
$env:PATH = "$bin;$env:PATH"
$arguments = $args
$project = 'firmware'
if ($args[0] -eq 'appliance') {
    $env:IDF_COMPONENT_MANAGER = '1'
    $project = 'appliance'
    $arguments = @($args | Select-Object -Skip 1)
}
. "$env:IDF_PATH\export.ps1"
Push-Location "$PSScriptRoot\..\$project"
try {
    & "$bin\python.exe" "$env:IDF_PATH\tools\idf.py" @arguments
    if ($LASTEXITCODE) { throw "idf.py failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
