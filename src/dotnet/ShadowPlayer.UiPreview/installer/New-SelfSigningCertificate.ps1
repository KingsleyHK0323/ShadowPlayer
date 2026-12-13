$ErrorActionPreference = 'Stop'

$subject = 'CN=KingsleyHK0323'
$storePath = 'Cert:\CurrentUser\My'
$existing = @(Get-ChildItem -Path $storePath | Where-Object { $_.Subject -eq $subject })

if ($existing.Count -gt 1) {
    throw 'More than one project signing certificate matches the configured subject.'
}

if ($existing.Count -eq 1) {
    throw 'A certificate with the project signing subject already exists. Review it explicitly before creating another certificate.'
}

$certificate = New-SelfSignedCertificate `
    -Type CodeSigningCert `
    -Subject $subject `
    -CertStoreLocation $storePath `
    -KeyAlgorithm RSA `
    -KeyLength 3072 `
    -HashAlgorithm SHA256 `
    -KeyExportPolicy NonExportable `
    -KeyUsage DigitalSignature `
    -NotAfter (Get-Date).AddYears(2)

$rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($certificate)
if ($null -eq $rsa) {
    throw 'The project signing certificate does not expose an RSA private key.'
}

try {
    if ($rsa -is [System.Security.Cryptography.RSACng]) {
        if ($rsa.Key.ExportPolicy -ne [System.Security.Cryptography.CngExportPolicies]::None) {
            throw 'The project signing private key is exportable.'
        }
    }
    elseif ($rsa -is [System.Security.Cryptography.RSACryptoServiceProvider]) {
        if ($rsa.CspKeyContainerInfo.Exportable) {
            throw 'The project signing private key is exportable.'
        }
    }
    else {
        throw 'The project signing provider cannot be verified as non-exportable.'
    }
}
finally {
    $rsa.Dispose()
}

$sha256 = [System.Security.Cryptography.SHA256]::Create()
try {
    $fingerprint = ([BitConverter]::ToString($sha256.ComputeHash($certificate.RawData))).Replace('-', '')
}
finally {
    $sha256.Dispose()
}

[PSCustomObject]@{
    Store = 'CurrentUser\My'
    Subject = $certificate.Subject
    Sha256Fingerprint = $fingerprint
    KeyAlgorithm = 'RSA'
    KeyLength = 3072
    PrivateKeyExportable = $false
    AddedToTrustStore = $false
    Timestamped = $false
}

# OpenAI-Codex
