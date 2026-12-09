$ErrorActionPreference = 'Stop'
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $architecture = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    if ($architecture -notin @('x64', 'arm64', 'x86')) { throw "Unsupported Windows architecture: $architecture" }
    $releases = Invoke-RestMethod -Uri 'https://nodejs.org/dist/index.json'
    $release = $releases | Where-Object {
        $_.lts -and ([version]$_.version.TrimStart('v') -ge [version]'22.12.0') -and
        ($_.files -contains "win-$architecture-msi")
    } | Select-Object -First 1
    if (-not $release) { throw 'No compatible Node.js LTS Windows installer was found.' }
    $version = $release.version
    $filename = "node-$version-$architecture.msi"
    $download = Join-Path ([IO.Path]::GetTempPath()) ('sleep-node-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $download > $null
    $installer = Join-Path $download $filename
    Write-Host "Downloading Node.js $version for $architecture..."
    Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/$version/$filename" -OutFile $installer
    $checksums = (Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/$version/SHASUMS256.txt").Content
    $expected = $null
    foreach ($line in ($checksums -split '\r?\n')) {
        $parts = $line.Trim() -split '\s+', 2
        if ($parts.Count -eq 2 -and $parts[1] -eq $filename) { $expected = $parts[0]; break }
    }
    if (-not $expected -or (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $expected) {
        throw 'The Node.js installer checksum could not be verified.'
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(OpenJS|Node.js) Foundation') {
        throw 'The Node.js installer publisher signature could not be verified.'
    }
    Write-Host 'Installing Node.js and npm. Accept the Windows administrator prompt.'
    $install = Start-Process -FilePath 'msiexec.exe' -ArgumentList @('/i', ('"' + $installer + '"'), '/qn', '/norestart') -Verb RunAs -WindowStyle Hidden -Wait -PassThru
    if ($install.ExitCode -notin @(0, 3010)) { throw "Node.js installation failed with exit code $($install.ExitCode)." }
    if ($install.ExitCode -eq 3010) { Write-Host 'Windows recommends a restart after setup.' }
    Remove-Item -LiteralPath $installer
    exit 0
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
