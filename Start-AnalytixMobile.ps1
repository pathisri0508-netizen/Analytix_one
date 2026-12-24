param(
    [switch]$RegenerateCertificate,
    [switch]$CertificateOnly
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$certDir = Join-Path $root '.mobile-certs'
$certPath = Join-Path $certDir 'server.pem'
$keyPath = Join-Path $certDir 'server-key.pem'
$caPath = Join-Path $certDir 'analytix-phone-ca.cer'
$pythonPath = Join-Path $root '.venv/Scripts/python.exe'
if (!(Test-Path $pythonPath)) {
    throw 'Create a Python virtual environment and install requirements.txt first. See MOBILE_SETUP.md.'
}
if (!(Test-Path $certDir)) { New-Item -ItemType Directory -Path $certDir | Out-Null }
if ($RegenerateCertificate -or !(Test-Path $certPath) -or !(Test-Path $keyPath) -or !(Test-Path $caPath)) {
    if ($PSVersionTable.PSVersion.Major -lt 7) { throw 'Certificate setup requires PowerShell 7 or later.' }
    $rsaCa = [System.Security.Cryptography.RSA]::Create(3072)
    $rsaServer = [System.Security.Cryptography.RSA]::Create(2048)
    try {
        $hash = [System.Security.Cryptography.HashAlgorithmName]::SHA256
        $padding = [System.Security.Cryptography.RSASignaturePadding]::Pkcs1
        $caRequest = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Analytix Mobile Local CA', $rsaCa, $hash, $padding)
        $caRequest.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($true, $false, 0, $true))
        $caRequest.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyCertSign, $true))
        $caId = [System.Security.Cryptography.X509Certificates.X509SubjectKeyIdentifierExtension]::new($caRequest.PublicKey, $false)
        $caRequest.CertificateExtensions.Add($caId)
        $ca = $caRequest.CreateSelfSigned([DateTimeOffset]::UtcNow.AddMinutes(-5), [DateTimeOffset]::UtcNow.AddYears(2))
        try {
            $request = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Analytix Mobile', $rsaServer, $hash, $padding)
            $san = [System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
            $san.AddDnsName('localhost')
            $san.AddIpAddress([System.Net.IPAddress]::Loopback)
            $addresses = [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) |
                Where-Object { $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and ![System.Net.IPAddress]::IsLoopback($_) }
            foreach ($address in $addresses) { $san.AddIpAddress($address) }
            $request.CertificateExtensions.Add($san.Build())
            $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false, $false, 0, $true))
            $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509SubjectKeyIdentifierExtension]::new($request.PublicKey, $false))
            $authorityId = [Convert]::FromHexString($caId.SubjectKeyIdentifier)
            $authorityDer = [byte[]](@(0x30, 0x16, 0x80, 0x14) + $authorityId)
            $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509Extension]::new('2.5.29.35', $authorityDer, $false))
            $usage = [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature -bor [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyEncipherment
            $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new($usage, $true))
            $eku = [System.Security.Cryptography.OidCollection]::new()
            $eku.Add([System.Security.Cryptography.Oid]::new('1.3.6.1.5.5.7.3.1')) | Out-Null
            $request.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($eku, $false))
            $serial = [byte[]]::new(16)
            [System.Security.Cryptography.RandomNumberGenerator]::Fill($serial)
            $serial[0] = $serial[0] -band 127
            $serverCert = $request.Create($ca, [DateTimeOffset]::UtcNow.AddMinutes(-5), [DateTimeOffset]::UtcNow.AddYears(1), $serial)
            try {
                [IO.File]::WriteAllText($certPath, $serverCert.ExportCertificatePem(), [Text.Encoding]::ASCII)
                [IO.File]::WriteAllText($keyPath, $rsaServer.ExportPkcs8PrivateKeyPem(), [Text.Encoding]::ASCII)
                [IO.File]::WriteAllBytes($caPath, $ca.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Cert))
            } finally { $serverCert.Dispose() }
        } finally { $ca.Dispose() }
    } finally {
        $rsaCa.Dispose()
        $rsaServer.Dispose()
    }
    Write-Host "Phone trust certificate: $caPath"
    Write-Host 'Install and trust this certificate on your phone before opening the dashboard. See MOBILE_SETUP.md.'
}
if (!$CertificateOnly) {
    & $pythonPath (Join-Path $root 'mobile_server.py') --lan --cert $certPath --key $keyPath
}
