$ErrorActionPreference = 'Stop'
try {
    $wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
    if (-not (Test-Path -LiteralPath $wsl)) {
        throw 'WSL requires a supported Windows 10/11 installation. Update Windows, then rerun setup.bat.'
    }
    function Test-Ubuntu {
        $savedPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = 'Continue'
            & $wsl --distribution Ubuntu --exec /bin/true *> $null
            return ($LASTEXITCODE -eq 0)
        } finally {
            $ErrorActionPreference = $savedPreference
        }
    }
    if (-not (Test-Ubuntu)) {
        Write-Host 'Installing WSL and Ubuntu. Accept the Windows administrator prompt.'
        $install = Start-Process -FilePath $wsl -ArgumentList @('--install', '--distribution', 'Ubuntu', '--no-launch') -Verb RunAs -WindowStyle Hidden -Wait -PassThru
        if ($install.ExitCode -notin @(0, 3010)) {
            throw 'WSL/Ubuntu installation failed. Enable virtualization in firmware and check Windows Update, then rerun setup.bat.'
        }
        if ($install.ExitCode -eq 3010) {
            throw 'Windows needs a restart to finish enabling WSL. Restart your PC, then rerun setup.bat.'
        }
        if (-not (Test-Ubuntu)) {
            throw 'Restart Windows, open Ubuntu once to finish its first-run setup, then rerun setup.bat.'
        }
    }
    $script = Join-Path $PSScriptRoot 'setup-wsl.sh'
    $linuxScript = & $wsl --distribution Ubuntu --exec wslpath -u $script
    if ($LASTEXITCODE -ne 0) { throw 'Could not locate the Linux setup script from WSL.' }
    # bash reads the script from the Windows mount; the file is kept with LF endings.
    & $wsl --distribution Ubuntu --exec bash $linuxScript.Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Linux dependency setup failed. Check the output above and rerun setup.bat.' }
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
