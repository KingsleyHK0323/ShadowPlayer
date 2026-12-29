# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode03
# OpenAI-Codex_SourceCode02_VideoPackWindows
Set-StrictMode -Version Latest

function Assert-GitHubHostedWindows {
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_OS -cne 'Windows' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted') {
        throw 'This packaging tool is restricted to a GitHub-hosted Windows runner.'
    }
    if ($env:GITHUB_REPOSITORY -cne 'KingsleyHK0323/ShadowPlayer' -or $env:GITHUB_REF -cne 'refs/heads/Source_Code' -or
        $env:ImageOS -cnotin @('win25','win25-vs2026')) {
        throw 'Packaging is restricted to the public repository Source_Code branch on the windows-2025 GitHub-hosted image.'
    }
    if ([string]::IsNullOrWhiteSpace($env:RUNNER_TEMP) -or -not (Test-Path -LiteralPath $env:RUNNER_TEMP -PathType Container)) {
        throw 'The GitHub-hosted runner temporary directory is unavailable.'
    }
}

function Get-Sha256Hex {
    param([Parameter(Mandatory = $true)][string]$Path)
    $stream = [IO.File]::OpenRead($Path)
    try {
        $sha = [Security.Cryptography.SHA256]::Create()
        try { return [Convert]::ToHexString($sha.ComputeHash($stream)).ToLowerInvariant() }
        finally { $sha.Dispose() }
    }
    finally { $stream.Dispose() }
}

function Get-Sha256TextHex {
    param([Parameter(Mandatory = $true)][string]$Text)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($Text)
        return [Convert]::ToHexString($sha.ComputeHash($bytes)).ToLowerInvariant()
    }
    finally { $sha.Dispose() }
}

function Get-CanonicalPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    return [IO.Path]::GetFullPath($Path).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
}

function Test-PathWithin {
    param(
        [Parameter(Mandatory = $true)][string]$Parent,
        [Parameter(Mandatory = $true)][string]$Child
    )
    $parentPath = Get-CanonicalPath $Parent
    $childPath = Get-CanonicalPath $Child
    if ($childPath.Equals($parentPath, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    $prefix = $parentPath + [IO.Path]::DirectorySeparatorChar
    return $childPath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)
}

function Assert-NoReparseAncestors {
    param([Parameter(Mandatory = $true)][string]$Path)
    $fullPath = [IO.Path]::GetFullPath($Path)
    $leafExists = $true
    $leafAttributes = [IO.FileAttributes]::Normal
    try { $leafAttributes = [IO.File]::GetAttributes($fullPath) }
    catch [IO.FileNotFoundException] { $leafExists = $false }
    catch [IO.DirectoryNotFoundException] { $leafExists = $false }
    if ($leafExists) {
        if (($leafAttributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Reparse points are not allowed in an input path.'
        }
        if (($leafAttributes -band [IO.FileAttributes]::Directory) -ne 0) { $cursor = [IO.DirectoryInfo]::new($fullPath) }
        else { $cursor = [IO.DirectoryInfo]::new([IO.Path]::GetDirectoryName($fullPath)) }
    }
    else {
        $parentPath = [IO.Path]::GetDirectoryName($fullPath)
        if ([string]::IsNullOrWhiteSpace($parentPath)) { throw 'The input path has no inspectable parent directory.' }
        $cursor = [IO.DirectoryInfo]::new($parentPath)
    }
    while ($null -ne $cursor) {
        try { $attributes = [IO.File]::GetAttributes($cursor.FullName) }
        catch [IO.FileNotFoundException] { $cursor = $cursor.Parent; continue }
        catch [IO.DirectoryNotFoundException] { $cursor = $cursor.Parent; continue }
        if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Reparse points are not allowed in an input path: $($cursor.FullName)"
        }
        $cursor = $cursor.Parent
    }
}

# OpenAI-Codex_SourceCode05: immutable MSI bytes from the two published release assets.
function Get-ShadowPlayerRecoveryMsiPins {
    [pscustomobject]@{
        Version = '1.0.0'
        ProductCode = '{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}'
        ProductName = 'ShadowPlayer 1.0.0 Public Beta'
        FileName = 'ShadowPlayer_1.0.0_x64_en-US.msi'
        ResourceName = 'ShadowPlayer.Legacy100.msi'
        Length = [long]27602944
        Sha256 = 'bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35'
    }
    [pscustomobject]@{
        Version = '1.0.1'
        ProductCode = '{88286D65-1B19-4DE5-9623-CD172180311A}'
        ProductName = 'ShadowPlayer'
        FileName = 'ShadowPlayer_1.0.1_x64_en-US.msi'
        ResourceName = 'ShadowPlayer.Legacy101.msi'
        Length = [long]27680768
        Sha256 = '9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8'
    }
    [pscustomobject]@{
        Version = '1.1.0'
        ProductCode = '{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}'
        ProductName = 'ShadowPlayer'
        FileName = 'ShadowPlayer_1.1.0_x64_en-US.msi'
        ResourceName = 'ShadowPlayer.Legacy110.msi'
        Length = [long]28753920
        Sha256 = 'a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9'
    }
}

function Read-ShadowPlayerManifest {
    param(
        [Parameter(Mandatory = $true)][string]$ManifestPath,
        [Parameter(Mandatory = $true)][string]$ExpectedSha256
    )
    if ($ExpectedSha256 -cnotmatch '^[0-9A-Fa-f]{64}$') { throw 'ExpectedManifestSha256 must be exactly 64 hexadecimal characters.' }
    $manifestFull = [IO.Path]::GetFullPath($ManifestPath)
    if (-not (Test-Path -LiteralPath $manifestFull -PathType Leaf)) { throw 'The external payload manifest does not exist.' }
    Assert-NoReparseAncestors -Path $manifestFull
    $raw = [IO.File]::ReadAllBytes($manifestFull)
    if ($raw.Length -ge 3 -and $raw[0] -eq 0xEF -and $raw[1] -eq 0xBB -and $raw[2] -eq 0xBF) {
        throw 'The payload manifest must be UTF-8 without a byte-order mark.'
    }
    $utf8 = [Text.UTF8Encoding]::new($false, $true)
    $manifestHash = [Convert]::ToHexString(([Security.Cryptography.SHA256]::HashData($raw))).ToLowerInvariant()
    if (-not $manifestHash.Equals($ExpectedSha256.ToLowerInvariant(), [StringComparison]::Ordinal)) {
        throw 'The external payload manifest SHA-256 does not match ExpectedManifestSha256.'
    }
    try { $json = $utf8.GetString($raw) }
    catch { throw 'The payload manifest is not valid UTF-8.' }
    try { $manifest = ConvertFrom-Json -InputObject $json -AsHashtable -Depth 16 -ErrorAction Stop }
    catch { throw "The payload manifest is not valid JSON: $($_.Exception.Message)" }

    if ($manifest -isnot [System.Collections.IDictionary]) { throw 'The payload manifest root must be a JSON object.' }
    $topKeys = @($manifest.Keys | ForEach-Object { [string]$_ })
    $allowedTop = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($key in @('schema','version','architecture','files')) { [void]$allowedTop.Add($key) }
    if ($topKeys.Count -ne 4 -or @($topKeys | Where-Object { -not $allowedTop.Contains($_) }).Count -ne 0) {
        throw 'The payload manifest must contain only schema, version, architecture, and files.'
    }
    foreach ($requiredKey in @('schema','version','architecture','files')) {
        if (@($topKeys | Where-Object { $_ -ceq $requiredKey }).Count -ne 1) { throw 'The payload manifest uses incorrect field casing or omits a required field.' }
    }
    if ([string]$manifest.schema -cne 'shadowplayer-windows-payload/1' -or [string]$manifest.version -cne '1.1.1' -or [string]$manifest.architecture -cne 'x64') {
        throw 'The payload manifest must identify schema shadowplayer-windows-payload/1, version 1.1.1, and x64.'
    }
    if ($manifest.files -isnot [System.Collections.IList] -or $manifest.files -is [string] -or $manifest.files -is [System.Collections.IDictionary]) {
        throw 'The payload manifest files field must be a JSON array.'
    }
    $entries = @($manifest.files)
    if ($entries.Count -eq 0 -or $entries.Count -gt 30000) { throw 'The payload manifest must contain 1 through 30000 files.' }
    $seenPaths = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $seenWindowsPaths = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $paths = [Collections.Generic.List[string]]::new()
    [long]$totalBytes = 0
    foreach ($entry in $entries) {
        if ($entry -isnot [System.Collections.IDictionary]) { throw 'Each payload file entry must be a JSON object.' }
        $entryKeys = @($entry.Keys | ForEach-Object { [string]$_ })
        $allowedEntryKeys = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        foreach ($key in @('path','size','sha256')) { [void]$allowedEntryKeys.Add($key) }
        if ($entryKeys.Count -ne 3 -or @($entryKeys | Where-Object { -not $allowedEntryKeys.Contains($_) }).Count -ne 0) {
            throw 'Each payload file entry must contain only path, size, and sha256.'
        }
        foreach ($requiredKey in @('path','size','sha256')) {
            if (@($entryKeys | Where-Object { $_ -ceq $requiredKey }).Count -ne 1) { throw 'A payload file entry uses incorrect field casing or omits a required field.' }
        }
        if ($entry.path -isnot [string] -or $entry.sha256 -isnot [string]) { throw 'Payload path and SHA-256 values must be JSON strings.' }
        $relativePath = [string]$entry.path
        Assert-SafeRelativePayloadPath -RelativePath $relativePath
        if (-not $seenPaths.Add($relativePath)) { throw "Duplicate payload path: $relativePath" }
        $normalizedWindowsPath = $relativePath.Normalize([Text.NormalizationForm]::FormC)
        if (-not $seenWindowsPaths.Add($normalizedWindowsPath)) { throw "Case-insensitive or Unicode-normalized path collision: $relativePath" }
        if ($relativePath -cne $normalizedWindowsPath) { throw "Payload paths must use Unicode NFC normalization: $relativePath" }
        if ([string]$entry.sha256 -cnotmatch '^[0-9a-f]{64}$') { throw "Payload SHA-256 must be lowercase hexadecimal: $relativePath" }
        if (($entry.size -isnot [int] -and $entry.size -isnot [long]) -or [long]$entry.size -lt 0) { throw "Payload size must be a non-negative integer: $relativePath" }
        [long]$totalBytes += [long]$entry.size
        if ($totalBytes -gt 1500000000) { throw 'The payload exceeds the single embedded-cabinet safety limit of 1.5 GB.' }
        [void]$paths.Add($relativePath)
    }
    $sortedPaths = [string[]]$paths.ToArray()
    [Array]::Sort($sortedPaths, [StringComparer]::Ordinal)
    for ($index = 0; $index -lt $sortedPaths.Length; $index++) {
        if ($sortedPaths[$index] -cne [string]$entries[$index].path) { throw 'Manifest files must be sorted by ordinal path.' }
    }
    return [pscustomobject]@{ Data = $manifest; FullPath = $manifestFull; Sha256 = $manifestHash; TotalBytes = $totalBytes; FileCount = $entries.Count }
}

function Assert-SafeRelativePayloadPath {
    param([Parameter(Mandatory = $true)][string]$RelativePath)
    if ([string]::IsNullOrWhiteSpace($RelativePath) -or $RelativePath.Contains('\') -or $RelativePath.StartsWith('/') -or $RelativePath -match '^[A-Za-z]:' -or $RelativePath.Contains(':')) {
        throw "Payload path must be a relative slash-separated path without drive or stream syntax: $RelativePath"
    }
    $segments = $RelativePath.Split('/')
    foreach ($segment in $segments) {
        if ([string]::IsNullOrWhiteSpace($segment) -or $segment -in @('.', '..') -or $segment.Length -gt 245 -or $segment.EndsWith('.') -or $segment.EndsWith(' ')) {
            throw "Unsafe or overlong Windows payload path segment: $RelativePath"
        }
        if ($segment -match '[<>:"|?*\x00-\x1F]' -or $segment -match '^(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?$') {
            throw "Payload path contains a Windows-reserved name or character: $RelativePath"
        }
        if ($segment -ceq '.git' -or $segment -match '^(?i:\.git)$') { throw "Git metadata is not allowed in the payload: $RelativePath" }
        if ($segment.Length + 10 -gt 255) { throw "Payload name cannot fit the MSI short|long filename representation: $RelativePath" }
    }
    if ($RelativePath.Length -gt 180) { throw "Payload relative path exceeds the conservative Windows Installer path limit: $RelativePath" }
}

function Get-PhysicalPayloadFiles {
    param([Parameter(Mandatory = $true)][string]$PayloadRoot)
    $root = Get-CanonicalPath $PayloadRoot
    if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw 'PayloadRoot must be an existing directory.' }
    Assert-NoReparseAncestors -Path $root
    $stack = [Collections.Generic.Stack[string]]::new()
    $stack.Push($root)
    $files = [Collections.Generic.List[object]]::new()
    while ($stack.Count -gt 0) {
        $directory = $stack.Pop()
        foreach ($entryPath in [IO.Directory]::EnumerateFileSystemEntries($directory)) {
            $attributes = [IO.File]::GetAttributes($entryPath)
            if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Reparse points are not allowed in the payload: $entryPath" }
            if (($attributes -band [IO.FileAttributes]::Directory) -ne 0) {
                $stack.Push($entryPath)
                continue
            }
            $relative = $entryPath.Substring($root.Length).TrimStart([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar).Replace('\','/')
            Assert-SafeRelativePayloadPath -RelativePath $relative
            try { $streams = @(Get-Item -LiteralPath $entryPath -Stream * -ErrorAction Stop) }
            catch { throw "The runner cannot enumerate NTFS streams for payload file: $relative" }
            $namedStreams = @($streams | Where-Object { $_.Stream -notin @('::$DATA', ':$DATA', '$DATA') })
            if ($namedStreams.Count -gt 0) { throw "Alternate data streams are not allowed in the payload: $relative" }
            [void]$files.Add([pscustomobject]@{ RelativePath = $relative; FullPath = $entryPath; Size = ([IO.FileInfo]::new($entryPath)).Length })
        }
    }
    $array = [object[]]$files.ToArray()
    [Array]::Sort($array, [Comparison[object]]{ param($left,$right) [StringComparer]::Ordinal.Compare([string]$left.RelativePath,[string]$right.RelativePath) })
    return $array
}

function Assert-PayloadMatchesManifest {
    param([Parameter(Mandatory = $true)]$Manifest, [Parameter(Mandatory = $true)][string]$PayloadRoot)
    $root = Get-CanonicalPath $PayloadRoot
    if (Test-PathWithin -Parent $root -Child $Manifest.FullPath) { throw 'The manifest must be external to PayloadRoot.' }
    $physical = @(Get-PhysicalPayloadFiles -PayloadRoot $root)
    $entries = @($Manifest.Data.files)
    if ($physical.Count -ne $entries.Count) { throw 'Payload file count does not exactly match the external manifest.' }
    $rootEntries = @(Get-ChildItem -LiteralPath $root -Force)
    $expectedRootEntries = @('ShadowPlayer.exe','ShadowPlayerEngine.exe','ShadowPlayerPractice.exe','LICENSE','_internal','ThirdPartyNotices','VideoTools')
    if ($rootEntries.Count -ne $expectedRootEntries.Count) { throw 'Payload root must contain exactly the three executables, LICENSE, _internal, ThirdPartyNotices, and VideoTools.' }
    foreach ($requiredName in $expectedRootEntries) {
        if (-not (@($rootEntries | Where-Object { $_.Name -ceq $requiredName }).Count -eq 1)) { throw "Required payload root entry is missing or has incorrect casing: $requiredName" }
    }
    foreach ($expectedType in @(@('ShadowPlayer.exe','File'),@('ShadowPlayerEngine.exe','File'),@('ShadowPlayerPractice.exe','File'),@('LICENSE','File'),@('_internal','Directory'),@('ThirdPartyNotices','Directory'),@('VideoTools','Directory'))) {
        $item = Get-Item -LiteralPath (Join-Path $root $expectedType[0]) -Force
        if ($expectedType[1] -eq 'File' -and $item.PSIsContainer) { throw "Payload root entry must be a file: $($expectedType[0])" }
        if ($expectedType[1] -eq 'Directory' -and -not $item.PSIsContainer) { throw "Payload root entry must be a directory: $($expectedType[0])" }
    }
    if (-not (@($entries | Where-Object { $_.path -cmatch '^_internal/' }).Count -gt 0)) { throw '_internal must contain at least one payload file.' }
    if (-not (@($entries | Where-Object { $_.path -cmatch '^ThirdPartyNotices/' }).Count -gt 0)) { throw 'ThirdPartyNotices must contain at least one payload file.' }
    # OpenAI-Codex_VideoManifestAU: constrain only the VideoTools directory tree.
    $expectedDirectories = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($entry in $entries) {
        $parent = [string]$entry['path']
        if (-not $parent.StartsWith('VideoTools/', [StringComparison]::OrdinalIgnoreCase)) { continue }
        while (($separator = $parent.LastIndexOf('/')) -ge 0) {
            $parent = $parent.Substring(0, $separator)
            [void]$expectedDirectories.Add($parent)
        }
    }
    $seenDirectories = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    if (-not $expectedDirectories.Contains('VideoTools')) { throw 'VideoTools is missing from the manifest.' }
    [void]$seenDirectories.Add('VideoTools')
    $directories = [Collections.Generic.Stack[string]]::new()
    $directories.Push((Join-Path $root 'VideoTools'))
    while ($directories.Count -gt 0) {
        $directory = $directories.Pop()
        foreach ($child in [IO.Directory]::EnumerateDirectories($directory)) {
            if (([IO.File]::GetAttributes($child) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Payload directories must not be reparse points.' }
            $relative = $child.Substring($root.Length).TrimStart([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar).Replace('\','/')
            if (-not $expectedDirectories.Contains($relative) -or -not $seenDirectories.Add($relative)) { throw 'VideoTools contains an unlisted or incorrectly cased directory.' }
            $directories.Push($child)
        }
    }
    if ($seenDirectories.Count -ne $expectedDirectories.Count) { throw 'VideoTools manifest directories are missing.' }
    # OpenAI-Codex_SourceCode03: only the native notice has a larger dedicated limit.
    $nativeNotices = @($entries | Where-Object { $_.path -ceq 'ThirdPartyNotices/shadowplayer-native-notices.txt' })
    if ($nativeNotices.Count -ne 1 -or [long]$nativeNotices[0].size -lt 1 -or [long]$nativeNotices[0].size -gt 33554432) {
        throw 'The native desktop notice must be present and no larger than 32 MiB.'
    }
    for ($index = 0; $index -lt $entries.Count; $index++) {
        $entry = $entries[$index]
        $actual = $physical[$index]
        if ([string]$entry.path -cne [string]$actual.RelativePath) { throw "Payload path differs from the manifest: $($entry.path)" }
        if ([long]$entry.size -ne [long]$actual.Size) { throw "Payload byte count differs from the manifest: $($entry.path)" }
        if ((Get-Sha256Hex -Path $actual.FullPath) -cne [string]$entry.sha256) { throw "Payload SHA-256 differs from the manifest: $($entry.path)" }
        $installRelative = [string]$entry.path
        if ($installRelative.Length + 75 -gt 240) { throw "Installed path exceeds the conservative Windows path limit: $installRelative" }
    }
    Assert-VideoToolsPayloadRecords -Entries $entries -BuildInfoPath (Join-Path $root 'VideoTools\build-info.json')
    return $physical
}

# OpenAI-Codex_VideoPackWindows: require the complete pinned tool payload in both MSI checks.
function Assert-VideoToolsPayloadRecords {
    param(
        [Parameter(Mandatory = $true)][object[]]$Entries,
        [string]$BuildInfoPath
    )
    $required = @(
        'VideoTools/ffmpeg.exe', 'VideoTools/ffprobe.exe', 'VideoTools/build-info.json',
        'VideoTools/source/ffmpeg-8.0.4.tar.xz', 'VideoTools/source/ffmpeg-8.0.4.tar.xz.asc',
        'VideoTools/source/release-key.asc', 'VideoTools/source/COPYING.LGPLv2.1',
        'VideoTools/source/LICENSE.md', 'VideoTools/source/CREDITS'
    )
    $records = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($entry in $Entries) {
        # OpenAI-Codex_VideoManifestAU: normalize manifest dictionaries and installed MSI objects here.
        if ($entry -is [System.Collections.IDictionary]) {
            $keys = @($entry.Keys)
            if (@('path','size','sha256' | Where-Object { $keys -cnotcontains $_ }).Count -ne 0) {
                throw 'The video tools payload contains an invalid record shape.'
            }
            $pathValue = $entry['path']
            $sizeValue = $entry['size']
            $hashValue = $entry['sha256']
        } else {
            $properties = @($entry.PSObject.Properties.Name)
            if (@('Path','Size','Sha256' | Where-Object { $properties -cnotcontains $_ }).Count -ne 0) {
                throw 'The video tools payload contains an invalid record shape.'
            }
            $pathValue = $entry.Path
            $sizeValue = $entry.Size
            $hashValue = $entry.Sha256
        }
        if ($pathValue -isnot [string]) { throw 'The video tools payload contains an invalid path.' }
        $path = [string]$pathValue
        if (-not $path.StartsWith('VideoTools/', [StringComparison]::OrdinalIgnoreCase)) { continue }
        if ($required -cnotcontains $path -or $records.ContainsKey($path) -or
            $hashValue -isnot [string] -or $hashValue -cnotmatch '^[0-9a-f]{64}$' -or
            ($sizeValue -isnot [int] -and $sizeValue -isnot [long]) -or [long]$sizeValue -le 0) {
            throw 'The video tools payload contains an unexpected or invalid record.'
        }
        $records.Add($path, [pscustomobject]@{ Path = $path; Size = [long]$sizeValue; Sha256 = [string]$hashValue })
    }
    if ($records.Count -ne $required.Count -or
        [string]$records['VideoTools/source/ffmpeg-8.0.4.tar.xz'].Sha256 -cne '4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a') {
        throw 'The pinned video tools payload is incomplete or has an invalid source archive.'
    }
    if ([string]::IsNullOrEmpty($BuildInfoPath)) { return }
    Assert-NoReparseAncestors -Path $BuildInfoPath
    $infoFile = Get-Item -LiteralPath $BuildInfoPath
    if ($infoFile.Length -le 0 -or $infoFile.Length -gt 1MB -or
        (Get-Sha256Hex -Path $BuildInfoPath) -cne [string]$records['VideoTools/build-info.json'].Sha256) {
        throw 'The video tools build information does not match the payload.'
    }
    $info = Get-Content -LiteralPath $BuildInfoPath -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
    if ($info.schema -ne 1 -or $info.version -cne '8.0.4' -or $info.source_modified -isnot [bool] -or
        $info.source_modified -or $info.source_sha256 -cne '4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a' -or
        $info.source_url -cne 'https://ffmpeg.org/releases/ffmpeg-8.0.4.tar.xz' -or
        $info.signing_fingerprint -cne 'FCF986EA15E6E293A5644F10B4322F04D67658D8' -or
        $info.license -cne 'LGPL-2.1-or-later' -or $info.build.platform -cne 'win32') {
        throw 'The video tools build identity is invalid.'
    }
    foreach ($name in @('ffmpeg', 'ffprobe')) {
        if ([string]$info.binary_sha256[$name] -cne [string]$records["VideoTools/$name.exe"].Sha256) {
            throw 'The video tools binary identity does not match the payload.'
        }
    }
}

function New-DeterministicGuid {
    param([Parameter(Mandatory = $true)][string]$Seed)
    $hash = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($Seed))
    $bytes = [byte[]]$hash[0..15]
    $bytes[7] = [byte](($bytes[7] -band 0x0F) -bor 0x50)
    $bytes[8] = [byte](($bytes[8] -band 0x3F) -bor 0x80)
    return ([Guid]::new($bytes)).ToString('B').ToUpperInvariant()
}

function New-MsiPayloadPlan {
    param([Parameter(Mandatory = $true)][object[]]$PayloadFiles)
    $directoryIds = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    $directoryRows = [Collections.Generic.List[object]]::new()
    $directoryRows.Add([pscustomobject]@{ Id = 'TARGETDIR'; ParentId = $null; DefaultDir = 'SourceDir'; RelativePath = '' })
    $directoryRows.Add([pscustomobject]@{ Id = 'LocalAppDataFolder'; ParentId = 'TARGETDIR'; DefaultDir = '.'; RelativePath = '' })
    $directoryRows.Add([pscustomobject]@{ Id = 'ProgramMenuFolder'; ParentId = 'TARGETDIR'; DefaultDir = '.'; RelativePath = '' })
    $directoryRows.Add([pscustomobject]@{ Id = 'USERPROGRAMS'; ParentId = 'LocalAppDataFolder'; DefaultDir = 'PROGRA~1|Programs'; RelativePath = '' })
    $directoryRows.Add([pscustomobject]@{ Id = 'APPROOT'; ParentId = 'USERPROGRAMS'; DefaultDir = 'SHADOW~1|ShadowPlayer'; RelativePath = '' })
    $directoryRows.Add([pscustomobject]@{ Id = 'STARTMENUDIR'; ParentId = 'ProgramMenuFolder'; DefaultDir = 'SHAD1~1|ShadowPlayer'; RelativePath = '' })
    $directoryIds.Add('', 'APPROOT')
    $allDirectories = [Collections.Generic.SortedSet[string]]::new([StringComparer]::Ordinal)
    foreach ($file in $PayloadFiles) {
        $segments = ([string]$file.RelativePath).Split('/')
        $current = ''
        for ($index = 0; $index -lt ($segments.Length - 1); $index++) {
            $current = if ($current.Length -eq 0) { $segments[$index] } else { $current + '/' + $segments[$index] }
            [void]$allDirectories.Add($current)
        }
    }
    $directoryAliases = [Collections.Generic.Dictionary[string,Collections.Generic.HashSet[string]]]::new([StringComparer]::Ordinal)
    $directoryLongNames = [Collections.Generic.Dictionary[string,Collections.Generic.HashSet[string]]]::new([StringComparer]::Ordinal)
    foreach ($relativeDirectory in $allDirectories) {
        $separator = $relativeDirectory.LastIndexOf('/')
        $parentRelative = if ($separator -lt 0) { '' } else { $relativeDirectory.Substring(0, $separator) }
        $name = $relativeDirectory.Substring($separator + 1)
        $parentKey = $parentRelative.ToUpperInvariant()
        if (-not $directoryLongNames.ContainsKey($parentKey)) { $directoryLongNames.Add($parentKey, [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)) }
        if (-not $directoryLongNames[$parentKey].Add($name)) { throw "Payload directories collide case-insensitively: $relativeDirectory" }
    }
    foreach ($relativeDirectory in $allDirectories) {
        $parentRelative = Split-Path -Path $relativeDirectory -Parent
        $parentRelative = $parentRelative.Replace('\','/')
        $name = [IO.Path]::GetFileName($relativeDirectory)
        if (-not $directoryIds.ContainsKey($parentRelative)) { throw "Payload directory parent is missing: $parentRelative" }
        $directoryId = 'D_' + (Get-Sha256TextHex -Text ('dir|' + $relativeDirectory)).Substring(0, 32).ToUpperInvariant()
        $short = 'D' + (Get-Sha256TextHex -Text ('short-dir|' + $relativeDirectory)).Substring(0, 7).ToUpperInvariant()
        $parentKey = $parentRelative.ToUpperInvariant()
        if (-not $directoryAliases.ContainsKey($parentKey)) { $directoryAliases.Add($parentKey, [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)) }
        if (-not $directoryAliases[$parentKey].Add($short) -or $directoryLongNames[$parentKey].Contains($short)) { throw "Generated MSI directory short-name collision: $relativeDirectory" }
        $directoryRows.Add([pscustomobject]@{ Id = $directoryId; ParentId = $directoryIds[$parentRelative]; DefaultDir = $short + '|' + $name; RelativePath = $relativeDirectory })
        $directoryIds.Add($relativeDirectory, $directoryId)
    }

    $fileAliases = [Collections.Generic.Dictionary[string,Collections.Generic.HashSet[string]]]::new([StringComparer]::Ordinal)
    $fileLongNames = [Collections.Generic.Dictionary[string,Collections.Generic.HashSet[string]]]::new([StringComparer]::Ordinal)
    foreach ($file in $PayloadFiles) {
        $relativePath = [string]$file.RelativePath
        $separator = $relativePath.LastIndexOf('/')
        $parentRelative = if ($separator -lt 0) { '' } else { $relativePath.Substring(0, $separator) }
        $name = $relativePath.Substring($separator + 1)
        $parentKey = $parentRelative.ToUpperInvariant()
        if (-not $fileLongNames.ContainsKey($parentKey)) { $fileLongNames.Add($parentKey, [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)) }
        if (-not $fileLongNames[$parentKey].Add($name)) { throw "Payload files collide case-insensitively: $relativePath" }
    }
    $plannedFiles = [Collections.Generic.List[object]]::new()
    $fileIds = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $componentKeys = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $registryIds = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $sequence = 0
    foreach ($file in $PayloadFiles) {
        $sequence++
        $separator = ([string]$file.RelativePath).LastIndexOf('/')
        $parentRelative = if ($separator -lt 0) { '' } else { ([string]$file.RelativePath).Substring(0, $separator) }
        $name = if ($separator -lt 0) { [string]$file.RelativePath } else { ([string]$file.RelativePath).Substring($separator + 1) }
        if (-not $directoryIds.ContainsKey($parentRelative)) { throw "Payload directory is missing for file: $($file.RelativePath)" }
        $fileId = 'F_' + (Get-Sha256TextHex -Text ('file|' + $file.RelativePath)).Substring(0, 32).ToUpperInvariant()
        $componentId = New-DeterministicGuid -Seed ('component|' + $file.RelativePath)
        $shortBase = 'F' + (Get-Sha256TextHex -Text ('short-file|' + $file.RelativePath)).Substring(0, 7).ToUpperInvariant()
        $extension = [IO.Path]::GetExtension($name).TrimStart('.').ToUpperInvariant()
        if ($extension -notmatch '^[A-Z0-9]{1,3}$') { $extension = 'DAT' }
        $shortFile = if ($extension.Length -gt 0) { $shortBase + '.' + $extension } else { $shortBase }
        $parentKey = $parentRelative.ToUpperInvariant()
        if (-not $fileAliases.ContainsKey($parentKey)) { $fileAliases.Add($parentKey, [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)) }
        if (-not $fileAliases[$parentKey].Add($shortFile) -or $fileLongNames[$parentKey].Contains($shortFile)) { throw "Generated MSI file short-name collision: $($file.RelativePath)" }
        $componentKey = 'C_' + (Get-Sha256TextHex -Text ('component-key|' + $file.RelativePath)).Substring(0, 32).ToUpperInvariant()
        $registryId = 'R_' + (Get-Sha256TextHex -Text ('component-registry|' + $file.RelativePath)).Substring(0, 32).ToUpperInvariant()
        if (-not $fileIds.Add($fileId) -or -not $componentKeys.Add($componentKey) -or -not $registryIds.Add($registryId)) {
            throw "Generated MSI identifiers collide for payload path: $($file.RelativePath)"
        }
        $plannedFiles.Add([pscustomobject]@{
            RelativePath = [string]$file.RelativePath
            SourcePath = [string]$file.FullPath
            Size = [long]$file.Size
            Sha256 = (Get-Sha256Hex -Path $file.FullPath)
            FileId = $fileId
            ComponentKey = $componentKey
            ComponentId = $componentId
            RegistryId = $registryId
            DirectoryId = $directoryIds[$parentRelative]
            FileName = $shortFile + '|' + $name
            Sequence = $sequence
            CabinetStageName = ('P{0:D5}.bin' -f $sequence)
        })
    }
    if ($plannedFiles.Count -gt 30000) { throw 'Payload exceeds the Windows Installer file sequence safety limit.' }
    return [pscustomobject]@{ Directories = $directoryRows.ToArray(); Files = $plannedFiles.ToArray() }
}

function New-WindowsInstallerCom {
    return New-Object -ComObject WindowsInstaller.Installer
}

function Release-ComReference {
    param([AllowNull()]$Value)
    if ($null -ne $Value -and [Runtime.InteropServices.Marshal]::IsComObject($Value)) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($Value)
    }
}

function Add-MsiTable {
    param([Parameter(Mandatory = $true)]$Database, [Parameter(Mandatory = $true)][string]$Definition)
    $view = $Database.OpenView($Definition)
    try { [void]$view.Execute() }
    finally { [void]$view.Close(); Release-ComReference $view }
}

function Add-MsiRow {
    param(
        [Parameter(Mandatory = $true)]$Installer,
        [Parameter(Mandatory = $true)]$Database,
        [Parameter(Mandatory = $true)][string]$Table,
        [Parameter(Mandatory = $true)][string[]]$Columns,
        [Parameter(Mandatory = $true)][AllowNull()][AllowEmptyCollection()][object[]]$Values
    )
    if ($null -eq $Values -or $Columns.Count -ne $Values.Count) { throw "MSI row column mismatch for $Table." }
    $columnSql = ($Columns | ForEach-Object { '`' + $_ + '`' }) -join ', '
    $placeholders = (1..$Columns.Count | ForEach-Object { '?' }) -join ', '
    $view = $Database.OpenView("INSERT INTO ``$Table`` ($columnSql) VALUES ($placeholders)")
    $record = $Installer.CreateRecord($Values.Count)
    try {
        for ($index = 0; $index -lt $Values.Count; $index++) {
            $value = $Values[$index]
            if ($null -eq $value) { continue }
            $field = $index + 1
            if ($value -is [byte] -or $value -is [int16] -or $value -is [int32] -or $value -is [int64]) { $record.IntegerData($field) = [int]$value }
            else { $record.StringData($field) = [string]$value }
        }
        [void]$view.Execute($record)
    }
    finally { Release-ComReference $record; [void]$view.Close(); Release-ComReference $view }
}

function Add-MsiStream {
    param([Parameter(Mandatory = $true)]$Installer, [Parameter(Mandatory = $true)]$Database, [Parameter(Mandatory = $true)][string]$Name, [Parameter(Mandatory = $true)][string]$Path)
    $view = $Database.OpenView('SELECT `Name`, `Data` FROM `_Streams`')
    $record = $Installer.CreateRecord(2)
    try {
        [void]$view.Execute()
        $record.StringData(1) = $Name
        $record.SetStream(2, $Path)
        [void]$view.Modify(1, $record)
    }
    finally { Release-ComReference $record; [void]$view.Close(); Release-ComReference $view }
}

function Read-MsiRows {
    param([Parameter(Mandatory = $true)]$Database, [Parameter(Mandatory = $true)][string]$Table, [Parameter(Mandatory = $true)][string[]]$Columns)
    $columnSql = ($Columns | ForEach-Object { '`' + $_ + '`' }) -join ', '
    $view = $Database.OpenView("SELECT $columnSql FROM ``$Table``")
    $rows = [Collections.Generic.List[object]]::new()
    try {
        [void]$view.Execute()
        while ($null -ne ($record = $view.Fetch())) {
            try {
                $row = [ordered]@{}
                for ($index = 0; $index -lt $Columns.Count; $index++) {
                    $field = $index + 1
                    $row[$Columns[$index]] = if ($record.IsNull($field)) { $null } else { $record.StringData($field) }
                }
                $rows.Add([pscustomobject]$row)
            }
            finally { Release-ComReference $record }
        }
    }
    finally { [void]$view.Close(); Release-ComReference $view }
    return $rows.ToArray()
}

function Export-MsiStream {
    param([Parameter(Mandatory = $true)]$Installer, [Parameter(Mandatory = $true)]$Database, [Parameter(Mandatory = $true)][string]$Name, [Parameter(Mandatory = $true)][string]$Destination)
    $view = $Database.OpenView('SELECT `Name`, `Data` FROM `_Streams` WHERE `Name` = ?')
    $query = $Installer.CreateRecord(1)
    $record = $null
    $output = $null
    try {
        $query.StringData(1) = $Name
        [void]$view.Execute($query)
        $record = $view.Fetch()
        if ($null -eq $record) { throw "MSI cabinet stream is missing: $Name" }
        [long]$length = $record.DataSize(2)
        if ($length -le 0 -or $length -gt 1500000000) { throw 'Embedded MSI cabinet has an invalid byte length.' }
        $output = [IO.File]::Open($Destination, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        [long]$offset = 0
        while ($offset -lt $length) {
            $requested = [int][Math]::Min(32768, $length - $offset)
            $chunk = $record.ReadStream(2, $requested, 1)
            if ([string]::IsNullOrEmpty($chunk) -or $chunk.Length -gt $requested) { throw 'Embedded MSI cabinet stream ended unexpectedly.' }
            $bytes = [byte[]]::new($chunk.Length)
            for ($index = 0; $index -lt $chunk.Length; $index++) { $bytes[$index] = [byte][char]$chunk[$index] }
            $output.Write($bytes, 0, $bytes.Length)
            $offset += $bytes.Length
        }
        $output.Flush($true)
    }
    finally {
        if ($null -ne $output) { $output.Dispose() }
        Release-ComReference $record
        Release-ComReference $query
        [void]$view.Close()
        Release-ComReference $view
    }
}

Export-ModuleMember -Function Assert-VideoToolsPayloadRecords,Assert-GitHubHostedWindows,Get-Sha256Hex,Get-Sha256TextHex,Get-CanonicalPath,Test-PathWithin,Assert-NoReparseAncestors,Get-ShadowPlayerRecoveryMsiPins,Read-ShadowPlayerManifest,Assert-SafeRelativePayloadPath,Get-PhysicalPayloadFiles,Assert-PayloadMatchesManifest,New-DeterministicGuid,New-MsiPayloadPlan,New-WindowsInstallerCom,Release-ComReference,Add-MsiTable,Add-MsiRow,Add-MsiStream,Read-MsiRows,Export-MsiStream
# OpenAI-Codex_SourceCode01
