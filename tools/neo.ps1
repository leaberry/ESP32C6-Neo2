Push-Location "$PSScriptRoot\.."
try {
    & 'C:\Espressif\python_env\idf5.5_py3.11_env\Scripts\python.exe' -m host @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
