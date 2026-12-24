$ErrorActionPreference = 'Stop'
$env:IDF_TOOLS_PATH = 'C:\Espressif'
$env:IDF_PATH = "$env:IDF_TOOLS_PATH\frameworks\esp-idf-v5.5.5"
$env:IDF_COMPONENT_MANAGER = '0'
$bin = "$env:IDF_TOOLS_PATH\python_env\idf5.5_py3.11_env\Scripts"
$env:PATH = "$bin;$env:PATH"
$arguments = $args
. "$env:IDF_PATH\export.ps1"
Push-Location "$PSScriptRoot\..\firmware"
try {
    & "$bin\python.exe" "$env:IDF_PATH\tools\idf.py" @arguments
    if ($LASTEXITCODE) { throw "idf.py failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
