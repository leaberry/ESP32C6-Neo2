Push-Location "$PSScriptRoot\.."
try {
    $python = $env:NEOLAB_PYTHON
    if (!$python) {
        $python = 'C:\Espressif\python_env\idf5.5_py3.11_env\Scripts\python.exe'
        if (!(Test-Path -LiteralPath $python)) { $python = 'python' }
    }
    if ($args[0] -eq 'board') {
        $options = @($args | Select-Object -Skip 1)
        & $python -m host.board @options
    } else {
        & $python -m host @args
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
