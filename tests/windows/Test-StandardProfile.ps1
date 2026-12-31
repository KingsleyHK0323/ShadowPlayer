# OpenAI-Codex_StandardResetAZ
# OpenAI-Codex_ProfilePathBC
# OpenAI-Codex_ProfileTempBD
# OpenAI-Codex_ProfileBE
# OpenAI-Codex_ProfileBG
# OpenAI-Codex_ProfileBH
# OpenAI-Codex_ProfilePolicyBI
# OpenAI-Codex_ProfileBH: Report only approved fixed MSI action stages.
# Hosted-only child verification for a newly created standard account.
# OpenAI-Codex_Issue02_SC05
param([string]$ExpectedSid, [string]$MsiSha256, [string]$EngineSha256, [string]$Commit, [string]$SetupSha256)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-StrictMode -Version 3.0
$script:stage = 'arguments'
$script:engine = $null
$script:owned = $false
$script:clock = [Diagnostics.Stopwatch]::StartNew()
$script:product = '{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}'
$script:upgrade = '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}'
$script:encoding = [Text.UTF8Encoding]::new($false, $true)
$script:nextId = 0
$script:installer = $null
$script:enginePath = $null
$script:msiexec = $null
$script:setupLock = $null

function Assert-Condition([bool]$Condition) {
    if (-not $Condition) { throw 'Verification failed.' }
}

function Assert-PlainPath([string]$Path) {
    Assert-Condition ([IO.Path]::IsPathFullyQualified($Path))
    Assert-Condition ([string]::Equals([IO.Path]::GetFullPath($Path), $Path, [StringComparison]::OrdinalIgnoreCase))
    # Check ancestors before accessing their children.
    $parts = [Collections.Generic.Stack[string]]::new()
    $current = $Path
    while ($current) {
        $parts.Push($current)
        $parent = [IO.Directory]::GetParent($current)
        if ($null -eq $parent) { break }
        $current = $parent.FullName
    }
    while ($parts.Count -gt 0) {
        $attributes = [IO.File]::GetAttributes($parts.Pop())
        Assert-Condition (($attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0)
    }
}

function Assert-LocalSyntax([string]$Path) {
    Assert-Condition (-not [string]::IsNullOrWhiteSpace($Path))
    Assert-Condition ($Path -cmatch '\A[A-Za-z]:\\' -and $Path.Length -gt 3)
    Assert-Condition ($Path.Substring(3) -cnotmatch '[\x00-\x1f<>:"/|?*]')
    foreach ($part in $Path.Substring(3).Split([char]'\')) {
        Assert-Condition ($part.Length -gt 0 -and $part -cne '.' -and $part -cne '..' -and -not $part.EndsWith(' ') -and -not $part.EndsWith('.'))
    }
    Assert-Condition ([string]::Equals([IO.Path]::GetFullPath($Path), $Path, [StringComparison]::OrdinalIgnoreCase))
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($Path))
    Assert-Condition ($drive.DriveType -eq [IO.DriveType]::Fixed)
}

function Resolve-VerifiedLocalPath([string]$Path) {
    Assert-LocalSyntax $Path
    Assert-PlainPath $Path
    $buffer = [Text.StringBuilder]::new(32768)
    $length = [StandardProfilePathNative]::GetLongPathNameW($Path, $buffer, [uint32]$buffer.Capacity)
    Assert-Condition ($length -gt 0 -and $length -lt $buffer.Capacity)
    $resolved = $buffer.ToString()
    Assert-LocalSyntax $resolved
    Assert-PlainPath $resolved
    return $resolved
}

function Assert-TrustedDirectoryOwner([string]$Path, [string]$Sid) {
    Assert-PlainPath $Path
    $owner = (Get-Acl -LiteralPath $Path).GetOwner([Security.Principal.SecurityIdentifier]).Value
    Assert-Condition ($owner -cin @($Sid, 'S-1-5-18', 'S-1-5-32-544'))
}

function Assert-TrustedDirectoryAccess([string]$Path, [string]$Sid, [bool]$RequireCreate) {
    Assert-PlainPath $Path
    $acl = Get-Acl -LiteralPath $Path
    $danger = [Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership -bor [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles
    $canCreate = $false
    foreach ($rule in $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
        # The new directory receives a protected DACL, so inherit-only rules do not apply here.
        if (($rule.PropagationFlags -band [Security.AccessControl.PropagationFlags]::InheritOnly) -ne 0) { continue }
        $rights = $rule.FileSystemRights
        if (($rights -band $danger) -eq 0) { continue }
        Assert-Condition ($rule.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow)
        $ruleSid = $rule.IdentityReference.Value
        Assert-Condition ($ruleSid -cin @($Sid, 'S-1-5-18', 'S-1-5-32-544'))
        if ($ruleSid -ceq $Sid -and ($rights -band [Security.AccessControl.FileSystemRights]::CreateDirectories) -ne 0) {
            $canCreate = $true
        }
    }
    if ($RequireCreate) { Assert-Condition $canCreate }
}

function Assert-PrivateDirectory([string]$Path, [string]$Sid) {
    Assert-PlainPath $Path
    $acl = Get-Acl -LiteralPath $Path
    Assert-Condition ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ceq $Sid -and $acl.AreAccessRulesProtected)
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    Assert-Condition ($rules.Count -eq 3)
    $inherit = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit
    foreach ($allowed in @($Sid, 'S-1-5-18', 'S-1-5-32-544')) {
        $matching = @($rules | Where-Object { $_.IdentityReference.Value -ceq $allowed })
        Assert-Condition ($matching.Count -eq 1)
        $rule = $matching[0]
        Assert-Condition (-not $rule.IsInherited -and $rule.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow)
        Assert-Condition ($rule.FileSystemRights -eq [Security.AccessControl.FileSystemRights]::FullControl -and $rule.InheritanceFlags -eq $inherit -and $rule.PropagationFlags -eq [Security.AccessControl.PropagationFlags]::None)
    }
}

function Assert-DedicatedChild([string]$ScriptPath) {
    # Only the fixed, separately launched child may change its process environment.
    $launch = [Environment]::GetCommandLineArgs()
    Assert-Condition ($launch.Length -eq 16)
    $flags = @('-NoLogo', '-NoProfile', '-NonInteractive', '-File')
    for ($i = 0; $i -lt $flags.Count; $i++) {
        Assert-Condition ($launch[$i + 1] -ceq $flags[$i])
    }
    Assert-Condition ([string]::Equals([IO.Path]::GetFullPath($launch[5]), [IO.Path]::GetFullPath($ScriptPath), [StringComparison]::OrdinalIgnoreCase))
    Assert-Condition ($launch[6] -ceq '-ExpectedSid' -and $launch[7] -ceq $ExpectedSid)
    Assert-Condition ($launch[8] -ceq '-MsiSha256' -and $launch[9] -ceq $MsiSha256)
    Assert-Condition ($launch[10] -ceq '-EngineSha256' -and $launch[11] -ceq $EngineSha256)
    Assert-Condition ($launch[12] -ceq '-Commit' -and $launch[13] -ceq $Commit)
    Assert-Condition ($launch[14] -ceq '-SetupSha256' -and $launch[15] -ceq $SetupSha256)
}

function New-AccountPrivateTemp([string]$Local, [string]$UserProfile, [string]$Sid, [string]$Suffix) {
    $script:stage = 'paths_temp_owner'
    Assert-TrustedDirectoryOwner $UserProfile $Sid
    Assert-TrustedDirectoryOwner $Local $Sid
    $script:stage = 'paths_temp_acl'
    Assert-TrustedDirectoryAccess $UserProfile $Sid $false
    Assert-TrustedDirectoryAccess $Local $Sid $true
    $script:stage = 'paths_temp_create'
    Assert-Condition ($Suffix -cmatch '\A[0-9a-f]{12}\z')
    $temp = Join-Path $Local ('sp-profile-temp-' + $Suffix)
    Assert-LocalSyntax $temp
    Assert-PlainPath $Local
    Assert-TrustedDirectoryOwner $Local $Sid
    Assert-TrustedDirectoryAccess $Local $Sid $true
    $security = [Security.AccessControl.DirectorySecurity]::new()
    $owner = [Security.Principal.SecurityIdentifier]::new($Sid)
    $security.SetOwner($owner)
    $security.SetAccessRuleProtection($true, $false)
    $inherit = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit
    foreach ($allowed in @($Sid, 'S-1-5-18', 'S-1-5-32-544')) {
        $principalSid = [Security.Principal.SecurityIdentifier]::new($allowed)
        $rule = [Security.AccessControl.FileSystemAccessRule]::new($principalSid, [Security.AccessControl.FileSystemRights]::FullControl, $inherit, [Security.AccessControl.PropagationFlags]::None, [Security.AccessControl.AccessControlType]::Allow)
        $security.AddAccessRule($rule)
    }
    # Create exclusively with the protected DACL already present; never change an existing directory.
    Assert-Condition ([StandardProfilePathNative]::CreatePrivateDirectory($temp, $security.GetSecurityDescriptorBinaryForm()))
    $script:stage = 'paths_temp_acl'
    $resolved = Resolve-VerifiedLocalPath $temp
    Assert-Condition ([string]::Equals($resolved, $temp, [StringComparison]::OrdinalIgnoreCase))
    Assert-PrivateDirectory $resolved $Sid
    return $resolved
}

function Get-FileDigest([string]$Path) {
    Assert-PlainPath $Path
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try { return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($stream)).ToLowerInvariant() }
    finally { $stream.Dispose() }
}

function Get-Remaining([int]$Limit) {
    $remaining = [Math]::Min([long]$Limit, 240000L - $script:clock.ElapsedMilliseconds)
    Assert-Condition ($remaining -gt 0)
    return [int]$remaining
}

function Read-BoundedLine([IO.Stream]$Stream, [int]$Limit, [int]$Timeout) {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $bytes = [Collections.Generic.List[byte]]::new()
    $one = [byte[]]::new(1)
    while ($bytes.Count -lt $Limit) {
        $left = [Math]::Min((Get-Remaining $Timeout), $Timeout - [int]$watch.ElapsedMilliseconds)
        Assert-Condition ($left -gt 0)
        $read = $Stream.ReadAsync($one, 0, 1)
        Assert-Condition ($read.Wait($left))
        Assert-Condition ($read.GetAwaiter().GetResult() -eq 1)
        if ($one[0] -eq 10) {
            if ($bytes.Count -gt 0 -and $bytes[$bytes.Count - 1] -eq 13) {
                $bytes.RemoveAt($bytes.Count - 1)
            }
            return $script:encoding.GetString($bytes.ToArray())
        }
        $bytes.Add($one[0])
    }
    throw 'Frame limit exceeded.'
}

function Assert-Keys($Value, [string[]]$Keys) {
    Assert-Condition ($Value -is [Collections.IDictionary] -and $Value.Count -eq $Keys.Count)
    foreach ($key in $Keys) { Assert-Condition (@($Value.Keys) -ccontains $key) }
}

function Write-NewFixture([string]$Path, [string]$Text) {
    Assert-PlainPath ([IO.Path]::GetDirectoryName($Path))
    $data = $script:encoding.GetBytes($Text)
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $stream.Write($data, 0, $data.Length); $stream.Flush() }
    finally { $stream.Dispose() }
    return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($data)).ToLowerInvariant()
}

function Assert-StagedPackage([string]$Path = $script:packageMsi) {
    Assert-PlainPath $Path
    # The staged file inherits only the protected parent directory's three rules.
    $acl = Get-Acl -LiteralPath $Path
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    Assert-Condition ($rules.Count -eq 3)
    foreach ($sid in @($ExpectedSid, 'S-1-5-18', 'S-1-5-32-544')) {
        $matching = @($rules | Where-Object { $_.IdentityReference.Value -ceq $sid })
        Assert-Condition ($matching.Count -eq 1)
        $rule = $matching[0]
        Assert-Condition ($rule.IsInherited -and $rule.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow)
        if ($sid -ceq $ExpectedSid) {
            $expected = [Security.AccessControl.FileSystemRights]::ReadAndExecute -bor [Security.AccessControl.FileSystemRights]::Synchronize
        } else {
            $expected = [Security.AccessControl.FileSystemRights]::FullControl
        }
        Assert-Condition ($rule.FileSystemRights -eq $expected)
    }
}

function Read-PrivateMsiLog([string]$Path) {
    # Only the synthetic install's private log may be inspected.
    Assert-Condition ([string]::Equals($Path, (Join-Path $script:privateTemp 'install-diagnostic.log'), [StringComparison]::OrdinalIgnoreCase))
    Assert-PrivateDirectory $script:privateTemp $ExpectedSid
    Assert-PlainPath $Path
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        Assert-Condition ($stream.Length -gt 0 -and $stream.Length -le 16777216)
        $bytes = [byte[]]::new([int]$stream.Length)
        $offset = 0
        while ($offset -lt $bytes.Length) {
            $n = $stream.Read($bytes, $offset, $bytes.Length - $offset)
            Assert-Condition ($n -gt 0)
            $offset += $n
        }
        Assert-Condition ($stream.Position -eq $stream.Length)
    } finally { $stream.Dispose() }
    if ($bytes.Length -ge 2 -and $bytes[0] -eq 255 -and $bytes[1] -eq 254) {
        $lineText = [Text.Encoding]::Unicode.GetString($bytes, 2, $bytes.Length - 2)
    } elseif ($bytes.Length -ge 2 -and $bytes[0] -eq 254 -and $bytes[1] -eq 255) {
        $lineText = [Text.Encoding]::BigEndianUnicode.GetString($bytes, 2, $bytes.Length - 2)
    } else {
        # The action names and MSI markers are ASCII even in an ANSI log.
        $lineText = [Text.Encoding]::ASCII.GetString($bytes)
    }
    return $lineText
}

function Read-FixedMsiFailureAction([string]$Path) {
    # Never emit the log or an unrecognized action.
    $lineText = Read-PrivateMsiLog $Path
    $match = [regex]::Match($lineText, '(?m)^Action ended [0-9:]{1,16}: (ShadowPlayerPreflight|LaunchConditions|InstallValidate|InstallInitialize|ProcessComponents|InstallFiles|WriteRegistryValues|CreateShortcuts|RegisterProduct|PublishProduct|InstallFinalize|RemoveExistingProducts)\. Return value 3\.\r?$')
    if ($match.Success) { return $match.Groups[1].Value }
    return $null
}

function Read-FixedMsiFailurePolicy([string]$Path) {
    # A policy value alone does not establish the reason for error 1625.
    $lineText = Read-PrivateMsiLog $Path
    $pattern = [regex]::new('(?im)^MSI \([cs]\) \([0-9a-f]{2}:[0-9a-f]{2}\) \[[0-9:]{8,12}\]: ([^\r\n]{0,512}(?:DisableMsi|DisableUserInstalls|Software Restriction Policy)[^\r\n]{0,512})\r?$', [Text.RegularExpressions.RegexOptions]::CultureInvariant, [TimeSpan]::FromSeconds(1))
    $reasons = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $ambiguous = $false
    foreach ($entry in $pattern.Matches($lineText)) {
        $message = $entry.Groups[1].Value.ToLowerInvariant()
        if ($message -cin @(
            'installation is forbidden by the disablemsi policy.',
            'installation is blocked by the disablemsi policy.',
            'windows installer is disabled by the disablemsi policy.'
        )) {
            [void]$reasons.Add('install_policy_disable_msi')
        } elseif ($message -cin @(
            'installation is forbidden by the disableuserinstalls policy.',
            'per-user installations are disabled by the disableuserinstalls policy.',
            'per-user installation is blocked by the disableuserinstalls policy.'
        )) {
            [void]$reasons.Add('install_policy_user')
        } else {
            # Bind an explicit restriction to this exact verified synthetic package.
            $matched = $false
            foreach ($suffix in @(
                ' is not allowed to run at the current user authorization level.',
                ' has been disallowed by the previous policy entry.'
            )) {
                foreach ($name in @($script:packageMsi, ('"' + $script:packageMsi + '"'))) {
                    if ([string]::Equals($entry.Groups[1].Value, ('Software Restriction Policy: ' + $name + $suffix), [StringComparison]::OrdinalIgnoreCase)) {
                        $matched = $true
                    }
                }
            }
            if ($matched) {
                [void]$reasons.Add('install_policy_srp')
            } elseif ($message -cmatch 'forbidden|blocked|disabled|disallowed|not allowed|rejected|prevent') {
                $ambiguous = $true
            }
        }
    }
    if (-not $ambiguous -and $reasons.Count -eq 1) {
        foreach ($reason in $reasons) { return $reason }
    }
    return 'install_1625'
}

function Invoke-Msi([string[]]$Arguments, [bool]$Installing = $false) {
    if ($Installing) {
        $script:stage = 'install_launch'
        Assert-Condition ($Arguments.Count -eq 5 -and $Arguments[0] -ceq '/i' -and $Arguments[1] -ceq $script:packageMsi)
    } else {
        Assert-Condition ($Arguments.Count -eq 5 -and $Arguments[0] -ceq '/x' -and $Arguments[1] -ceq $script:product)
    }
    Assert-Condition ($Arguments[2] -ceq '/qn' -and $Arguments[3] -ceq '/norestart' -and $Arguments[4] -ceq 'REBOOT=ReallySuppress')
    Assert-PlainPath $script:msiexec
    Assert-PrivateDirectory $script:privateTemp $ExpectedSid
    $null = Get-Remaining 90000
    $info = [Diagnostics.ProcessStartInfo]::new($script:msiexec)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WorkingDirectory = $script:privateTemp
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    foreach ($arg in $Arguments) { $info.ArgumentList.Add($arg) }
    $proc = [Diagnostics.Process]::new()
    $proc.StartInfo = $info
    $packageLock = $null
    $logPath = $null
    try {
        if ($Installing) {
            $script:stage = 'install_hash'
            # Lock the exact pinned package through the install; never stage another copy.
            Assert-StagedPackage
            $packageLock = [IO.File]::Open($script:packageMsi, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
            Assert-Condition ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($packageLock)).ToLowerInvariant() -ceq $MsiSha256)
            $logPath = Join-Path $script:privateTemp 'install-diagnostic.log'
            $log = [IO.File]::Open($logPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            $log.Dispose()
            Assert-PlainPath $logPath
            $info.ArgumentList.Add('/L*v')
            $info.ArgumentList.Add($logPath)
            # Canonicalize only verified locations in this MSI child process.
            $info.Environment['LOCALAPPDATA'] = $script:verifiedLocal
            $info.Environment['APPDATA'] = $script:verifiedRoaming
            $info.Environment['TEMP'] = $script:privateTemp
            $info.Environment['TMP'] = $script:privateTemp
        }
        if ($Installing) { $script:stage = 'install_launch' }
        Assert-Condition ($proc.Start())
        if ($Installing) { $script:stage = 'install_exit' }
        $stdout = $proc.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
        $stderr = $proc.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $remaining = [Math]::Min(90000L, 240000L - $script:clock.ElapsedMilliseconds)
        if ($remaining -le 0 -or -not $proc.WaitForExit([int]$remaining)) {
            if ($Installing) { $script:stage = 'install_timeout' }
            throw 'Verification failed.'
        }
        Assert-Condition ($stdout.Wait((Get-Remaining 5000)) -and $stderr.Wait((Get-Remaining 5000)))
        if ($Installing -and $proc.ExitCode -notin @(0, 3010)) {
            switch ($proc.ExitCode) {
                1603 {
                    $script:stage = 'install_1603'
                    try {
                        Assert-PrivateDirectory $script:privateTemp $ExpectedSid
                        $action = Read-FixedMsiFailureAction $logPath
                        # Only exact, predeclared MSI actions receive a specific stage.
                        switch -CaseSensitive ($action) {
                            'ShadowPlayerPreflight' { $script:stage = 'install_preflight' }
                            'LaunchConditions' { $script:stage = 'install_conditions' }
                            'InstallValidate' { $script:stage = 'install_validate' }
                            'InstallInitialize' { $script:stage = 'install_initialize' }
                            'ProcessComponents' { $script:stage = 'install_components' }
                            'InstallFiles' { $script:stage = 'install_files' }
                            'WriteRegistryValues' { $script:stage = 'install_registry' }
                            'CreateShortcuts' { $script:stage = 'install_shortcuts' }
                            'RegisterProduct' { $script:stage = 'install_register' }
                            'PublishProduct' { $script:stage = 'install_publish' }
                            'InstallFinalize' { $script:stage = 'install_finalize' }
                            'RemoveExistingProducts' { $script:stage = 'install_remove' }
                        }
                    } catch { $script:stage = 'install_1603' }
                }
                1619 { $script:stage = 'install_1619' }
                1625 {
                    $script:stage = 'install_1625'
                    try { $script:stage = Read-FixedMsiFailurePolicy $logPath }
                    catch { $script:stage = 'install_1625' }
                }
                default { $script:stage = 'install_other' }
            }
        }
        Assert-Condition ($proc.ExitCode -in @(0, 3010))
    } finally {
        # Never terminate Windows Installer or another account's processes.
        if ($null -ne $packageLock) { $packageLock.Dispose() }
        $proc.Dispose()
    }
}

# OpenAI-Codex_Issue02_SC05: Accept only the fixed, read-only setup protocol.
function Invoke-SetupCheck {
    Assert-StagedPackage $script:packageSetup
    Assert-Condition ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($script:setupLock)).ToLowerInvariant() -ceq $SetupSha256)
    $script:setupLock.Position = 0
    $start = [Diagnostics.ProcessStartInfo]::new($script:packageSetup)
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.WorkingDirectory = $script:privateTemp
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.ArgumentList.Add('--check-only')
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $start
    $started = $false
    try {
        $started = $process.Start()
        Assert-Condition $started
        $out = [char[]]::new(129)
        $err = [char[]]::new(1)
        $outTask = $process.StandardOutput.ReadBlockAsync($out, 0, $out.Length)
        $errTask = $process.StandardError.ReadBlockAsync($err, 0, 1)
        Assert-Condition ([Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($outTask, $errTask), (Get-Remaining 15000)))
        Assert-Condition ($process.WaitForExit((Get-Remaining 5000)) -and $outTask.Result -lt $out.Length -and $errTask.Result -eq 0)
        $line = [string]::new($out, 0, $outTask.Result)
        if ($process.ExitCode -eq 0 -and $line -cmatch '\ASP_SETUP_CHECK_ONLY_V1:(new|current|legacy)\r?\n\z') {
            return $Matches[1]
        }
        if ($process.ExitCode -eq 2 -and $line -cmatch '\ASP_SETUP_CHECK_ONLY_V1:failed:SP-(30|32)-5\r?\n\z') {
            return ('denied' + $Matches[1])
        }
        throw 'Verification failed.'
    } finally {
        try {
            if ($started -and -not $process.HasExited) {
                $process.Kill()
                Assert-Condition ($process.WaitForExit(5000))
            }
        } finally { $process.Dispose() }
    }
}

function Test-ExactMachineMirror {
    $count = 0
    foreach ($view in @([Microsoft.Win32.RegistryView]::Registry64, [Microsoft.Win32.RegistryView]::Registry32)) {
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, $view)
        $key = $null
        try {
            $key = $base.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\' + $script:product, $false)
            if ($null -eq $key) { continue }
            $count++
            Assert-Condition ($count -eq 1)
            foreach ($entry in @(@('DisplayName', 'ShadowPlayer'), @('DisplayVersion', '1.1.1'), @('Publisher', 'KingsleyHK0323'))) {
                Assert-Condition ($key.GetValueKind($entry[0]) -eq [Microsoft.Win32.RegistryValueKind]::String)
                $value = $key.GetValue($entry[0], $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                Assert-Condition ($value -is [string] -and $value -ceq $entry[1])
            }
            Assert-Condition ($key.GetValueKind('WindowsInstaller') -eq [Microsoft.Win32.RegistryValueKind]::DWord)
            $installer = $key.GetValue('WindowsInstaller')
            Assert-Condition ($installer -is [int] -and $installer -eq 1)
        } finally {
            if ($null -ne $key) { $key.Dispose() }
            $base.Dispose()
        }
    }
    return ($count -eq 1)
}

function Get-InstalledSnapshot([string]$Root) {
    # Hash only the verified installation tree. Reject links and bound traversal.
    $entries = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    $pending = [Collections.Generic.Stack[string]]::new()
    $pending.Push($Root)
    [long]$total = 0
    while ($pending.Count -gt 0) {
        $null = Get-Remaining 5000
        $path = $pending.Pop()
        Assert-PlainPath $path
        Assert-Condition ($entries.Count -lt 8192 -and -not $entries.ContainsKey($path))
        $item = [IO.FileInfo]::new($path)
        $attributes = [IO.File]::GetAttributes($path)
        if (($attributes -band [IO.FileAttributes]::Directory) -ne 0) {
            $entries.Add($path, 'directory')
            foreach ($entry in [IO.Directory]::GetFileSystemEntries($path)) {
                Assert-Condition ([string]::Equals([IO.Path]::GetDirectoryName($entry), $path, [StringComparison]::OrdinalIgnoreCase))
                $pending.Push($entry)
                Assert-Condition (($pending.Count + $entries.Count) -le 8192)
            }
        } else {
            $item.Refresh()
            $length = $item.Length
            $time = $item.LastWriteTimeUtc.Ticks
            Assert-Condition ($length -ge 0 -and $length -le 1073741824L -and $total -le (1073741824L - $length))
            $total += $length
            $digest = Get-FileDigest $path
            $item.Refresh()
            Assert-Condition ($item.Exists -and $item.Length -eq $length -and $item.LastWriteTimeUtc.Ticks -eq $time)
            $entries.Add($path, ('{0}:{1}:{2}' -f $length, $time, $digest))
        }
    }
    return ,$entries
}

function Assert-SameInstalledSnapshot($Before, $After) {
    Assert-Condition ($Before.Count -eq $After.Count)
    foreach ($path in $Before.Keys) {
        Assert-Condition ($After.ContainsKey($path) -and $After[$path] -ceq $Before[$path])
    }
}

function Assert-Related([bool]$Installed) {
    $count = 0
    foreach ($code in $script:installer.RelatedProducts($script:upgrade)) {
        $count++
        Assert-Condition ($Installed -and $count -eq 1 -and [string]$code -ceq $script:product)
    }
    Assert-Condition ($count -eq [int]$Installed)
}

function Assert-ProductRegistration([bool]$Installed) {
    Assert-Related $Installed
    $state = [int]$script:installer.ProductState($script:product)
    $userState = [StandardProfileMsiRegistration]::Query($script:product, 'State')
    if (-not $Installed) { Assert-Condition ($state -eq -1 -and $null -eq $userState); return }
    Assert-Condition ($state -eq 5 -and $userState -ceq '5')
    Assert-Condition ([StandardProfileMsiRegistration]::Query($script:product, 'InstalledProductName') -ceq 'ShadowPlayer')
    Assert-Condition ([StandardProfileMsiRegistration]::Query($script:product, 'VersionString') -ceq '1.1.1')
    Assert-Condition ([StandardProfileMsiRegistration]::Query($script:product, 'Publisher') -ceq 'KingsleyHK0323')
    Assert-Condition ([string]$script:installer.ProductInfo($script:product, 'InstalledProductName') -ceq 'ShadowPlayer')
    Assert-Condition ([string]$script:installer.ProductInfo($script:product, 'VersionString') -ceq '1.1.1')
    Assert-Condition ([string]$script:installer.ProductInfo($script:product, 'Publisher') -ceq 'KingsleyHK0323')
}

function Assert-InstalledEngine {
    $resolved = Resolve-VerifiedLocalPath $script:enginePath
    Assert-Condition ([string]::Equals($resolved, $script:enginePath, [StringComparison]::OrdinalIgnoreCase))
    Assert-Condition ((Get-FileDigest $resolved) -ceq $EngineSha256)
}

function Assert-Product([bool]$Installed) {
    Assert-ProductRegistration $Installed
    if ($Installed) { Assert-InstalledEngine }
}

function Start-Engine {
    $null = Get-Remaining 15000
    Assert-Product $true
    $info = [Diagnostics.ProcessStartInfo]::new($script:enginePath)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardInputEncoding = $script:encoding
    $info.StandardOutputEncoding = $script:encoding
    $info.Environment['LOCALAPPDATA'] = $script:verifiedLocal
    $info.ArgumentList.Add('--native-engine')
    $proc = [Diagnostics.Process]::new()
    $proc.StartInfo = $info
    Assert-Condition ($proc.Start())
    $script:engine = $proc
    $script:engineError = $proc.StandardError.BaseStream.ReadAsync([byte[]]::new(1), 0, 1)
    $script:nextId = 0
}

function Invoke-Engine([string]$Operation, [hashtable]$Parameters, [bool]$Refused = $false) {
    $script:nextId++
    $request = @{ id = $script:nextId; op = $Operation; params = $Parameters }
    $script:engine.StandardInput.WriteLine(($request | ConvertTo-Json -Compress -Depth 8))
    $script:engine.StandardInput.Flush()
    $line = Read-BoundedLine $script:engine.StandardOutput.BaseStream 8192 15000
    $reply = ConvertFrom-Json -InputObject $line -AsHashtable -Depth 16
    Assert-Condition ($reply -is [Collections.IDictionary] -and ($reply.id -is [int] -or $reply.id -is [long]) -and $reply.id -eq $script:nextId)
    if ($Refused) {
        Assert-Keys $reply @('id', 'ok', 'error')
        Assert-Condition ($reply.ok -is [bool] -and -not $reply.ok -and $reply.error -is [string] -and $reply.error -ceq 'delegate_error')
        return
    }
    Assert-Keys $reply @('id', 'ok', 'result')
    Assert-Condition ($reply.ok -is [bool] -and $reply.ok -and $reply.result -is [Collections.IDictionary])
    return $reply.result
}

function Assert-ProfileView($View, [bool]$Reset) {
    Assert-Keys $View @('reset', 'accepted', 'updates', 'lang', 'remember', 'stamp')
    foreach ($key in @('reset', 'accepted', 'updates', 'remember')) {
        Assert-Condition ($View[$key] -is [bool])
    }
    Assert-Condition ($View.reset -eq $Reset -and -not $View.accepted -and -not $View.updates -and -not $View.remember)
    Assert-Condition (($View.lang -is [int] -or $View.lang -is [long]) -and $View.lang -eq 0)
    Assert-Condition ($View.stamp -is [string] -and $View.stamp -cmatch '\A[0-9a-f]{64}\z')
}

function Stop-Engine {
    $result = Invoke-Engine 'stop' @{}
    Assert-Keys $result @()
    $script:engine.StandardInput.Close()
    Assert-Condition ($script:engine.WaitForExit((Get-Remaining 15000)))
    Assert-Condition ($script:engine.ExitCode -eq 0)
    Assert-Condition ($script:engineError.Wait((Get-Remaining 5000)) -and $script:engineError.GetAwaiter().GetResult() -eq 0)
    $extra = [byte[]]::new(1)
    $read = $script:engine.StandardOutput.BaseStream.ReadAsync($extra, 0, 1)
    Assert-Condition ($read.Wait((Get-Remaining 5000)) -and $read.GetAwaiter().GetResult() -eq 0)
    $script:engine.Dispose()
    $script:engine = $null
}

function Assert-Fixtures {
    Assert-Condition ((Get-FileDigest $script:workspaceFile) -ceq $script:workspaceHash)
    Assert-Condition ((Get-FileDigest $script:exportFile) -ceq $script:exportHash)
}

function Assert-OriginalState {
    Assert-PlainPath $script:stateDir
    Assert-Condition ((Get-FileDigest $script:preferences) -ceq $script:preferencesHash)
    Assert-Condition ((Get-FileDigest $script:notice) -ceq $script:noticeHash)
    $entries = [IO.Directory]::GetFileSystemEntries($script:stateDir)
    Assert-Condition ($entries.Length -eq 2)
    Assert-Fixtures
}

function Assert-ResetState {
    Assert-PlainPath $script:stateDir
    $entries = [IO.Directory]::GetFileSystemEntries($script:stateDir)
    Assert-Condition ($entries.Length -eq 1 -and [IO.Path]::GetFileName($entries[0]) -ceq 'upgrade-reset-1.1.1.json')
    $expected = [Text.Encoding]::ASCII.GetBytes('{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}')
    $digest = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($expected)).ToLowerInvariant()
    Assert-Condition ((Get-FileDigest $entries[0]) -ceq $digest)
    Assert-Fixtures
}

try {
    Assert-Condition ($PSVersionTable.PSVersion.Major -eq 7 -and [Environment]::Is64BitProcess)
    Assert-Condition ($args.Count -eq 0 -and $ExpectedSid -cmatch '\AS-1-5-21-[0-9]+-[0-9]+-[0-9]+-[0-9]+\z')
    Assert-Condition ($MsiSha256 -cmatch '\A[0-9a-f]{64}\z' -and $EngineSha256 -cmatch '\A[0-9a-f]{64}\z' -and $Commit -cmatch '\A[0-9a-f]{40}\z' -and $SetupSha256 -cmatch '\A[0-9a-f]{64}\z')
    $script:stage = 'identity'
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    Assert-Condition ($identity.User.Value -ceq $ExpectedSid -and $identity.ImpersonationLevel -eq [Security.Principal.TokenImpersonationLevel]::None)
    Assert-Condition (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))
    $groups = @($identity.Groups | ForEach-Object { $_.Value })
    Assert-Condition ($groups -ccontains 'S-1-5-32-545' -and $groups -cnotcontains 'S-1-5-32-544' -and $groups -cnotcontains 'S-1-5-32-547')
    $name = $identity.Name
    Assert-Condition ($name -cmatch '\A([^\\]+)\\(SPQA([0-9a-f]{12}))\z')
    $computer = $Matches[1]
    $account = $Matches[2]
    $suffix = $Matches[3]
    Assert-Condition ([string]::Equals($computer, $env:COMPUTERNAME, [StringComparison]::OrdinalIgnoreCase))
    $script:stage = 'paths_profile'
    # Fixed system calls resolve aliases without accepting a different location.
    Add-Type -TypeDefinition 'using System;
using System.Text;
using System.Runtime.InteropServices;
public static class StandardProfilePathNative {
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    public static extern uint GetLongPathNameW(string path, StringBuilder buffer, uint capacity);
    [StructLayout(LayoutKind.Sequential)]
    private struct SecurityAttributes {
        public int Length;
        public IntPtr Descriptor;
        [MarshalAs(UnmanagedType.Bool)]
        public bool InheritHandle;
    }
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("kernel32.dll", EntryPoint = "CreateDirectoryW", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateDirectoryWithSecurity(string path, ref SecurityAttributes attributes);
    public static bool CreatePrivateDirectory(string path, byte[] descriptor) {
        var pinned = GCHandle.Alloc(descriptor, GCHandleType.Pinned);
        try {
            var attributes = new SecurityAttributes {
                Length = Marshal.SizeOf(typeof(SecurityAttributes)),
                Descriptor = pinned.AddrOfPinnedObject(),
                InheritHandle = false
            };
            return CreateDirectoryWithSecurity(path, ref attributes);
        } finally {
            pinned.Free();
        }
    }
}
public static class StandardProfileMsiRegistration {
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("msi.dll", EntryPoint = "MsiGetProductInfoExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern uint GetProductInfo(string productCode, string userSid, uint context,
        string property, StringBuilder value, ref uint length);
    public static string Query(string productCode, string property) {
        if (productCode != "{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}" ||
            (property != "State" && property != "InstalledProductName" &&
             property != "VersionString" && property != "Publisher"))
            throw new InvalidOperationException();
        var value = new StringBuilder(32768);
        uint length = (uint)value.Capacity;
        uint result = GetProductInfo(productCode, null, 2, property, value, ref length);
        if (result == 1605) return null;
        if (result != 0 || length >= value.Capacity || length != value.Length)
            throw new InvalidOperationException();
        return value.ToString();
    }
}' -ErrorAction Stop
    $userProfile = Resolve-VerifiedLocalPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile))
    $local = Resolve-VerifiedLocalPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData))
    $roaming = Resolve-VerifiedLocalPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::ApplicationData))
    foreach ($pair in @(@($userProfile, $env:USERPROFILE), @($local, $env:LOCALAPPDATA), @($roaming, $env:APPDATA))) {
        Assert-LocalSyntax ($pair[1])
        Assert-Condition ([string]::Equals([IO.Path]::GetPathRoot($pair[0]), [IO.Path]::GetPathRoot($pair[1]), [StringComparison]::OrdinalIgnoreCase))
        $configured = Resolve-VerifiedLocalPath ($pair[1])
        Assert-Condition ([string]::Equals($pair[0], $configured, [StringComparison]::OrdinalIgnoreCase))
        Assert-Condition ([IO.Directory]::Exists($pair[0]))
    }
    Assert-Condition ([string]::Equals([IO.Path]::GetFileName($userProfile), $account, [StringComparison]::OrdinalIgnoreCase))
    Assert-Condition ([string]::Equals($local, (Join-Path $userProfile 'AppData\Local'), [StringComparison]::OrdinalIgnoreCase))
    Assert-Condition ([string]::Equals($roaming, (Join-Path $userProfile 'AppData\Roaming'), [StringComparison]::OrdinalIgnoreCase))
    $script:stage = 'paths_temp'
    Assert-DedicatedChild $PSCommandPath
    $temp = New-AccountPrivateTemp $local $userProfile $ExpectedSid $suffix
    # Ignore inherited temporary paths; change only this verified child process.
    $script:stage = 'paths_temp_env'
    $env:TEMP = $temp
    $env:TMP = $temp
    $script:stage = 'paths_temp_verify'
    $reportedTemp = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetTempPath())
    Assert-Condition ([string]::Equals($reportedTemp, $temp, [StringComparison]::OrdinalIgnoreCase))
    Assert-PrivateDirectory $reportedTemp $ExpectedSid
    $script:verifiedLocal = $local
    $script:verifiedRoaming = $roaming
    $script:privateTemp = $temp
    $script:stage = 'paths_stage'
    $root = [IO.Path]::GetFullPath($PSScriptRoot)
    Assert-Condition ($root -cmatch ('\A[A-Za-z]:\\a\\_temp\\sp-profile-' + $suffix + '\z'))
    Assert-Condition ([IO.Path]::GetFullPath($PSCommandPath) -ceq (Join-Path $root 'Test-StandardProfile.ps1'))
    $root = Resolve-VerifiedLocalPath $root
    Assert-Condition ($root -cmatch ('\A[A-Za-z]:\\a\\_temp\\sp-profile-' + $suffix + '\z'))
    $scriptPath = Resolve-VerifiedLocalPath $PSCommandPath
    Assert-Condition ($scriptPath -ceq (Join-Path $root 'Test-StandardProfile.ps1'))
    $script:stage = 'paths_acl'
    $acl = Get-Acl -LiteralPath $root
    Assert-Condition ($acl.AreAccessRulesProtected)
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    Assert-Condition ($rules.Count -eq 3)
    $allowedSids = @($ExpectedSid, 'S-1-5-18', 'S-1-5-32-544')
    foreach ($sid in $allowedSids) {
        $matching = @($rules | Where-Object { $_.IdentityReference.Value -ceq $sid })
        Assert-Condition ($matching.Count -eq 1 -and $matching[0].AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow)
        $rights = $matching[0].FileSystemRights
        if ($sid -ceq $ExpectedSid) {
            $danger = [Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership -bor [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles
            Assert-Condition (($rights -band $danger) -eq 0)
            $rx = [Security.AccessControl.FileSystemRights]::ReadAndExecute
            Assert-Condition (($rights -band $rx) -eq $rx)
        } else {
            $full = [Security.AccessControl.FileSystemRights]::FullControl
            Assert-Condition (($rights -band $full) -eq $full)
        }
    }
    $script:stage = 'paths_entries'
    $msi = Join-Path $root 'ShadowPlayer_1.1.1_x64_en-US.msi'
    $setup = Join-Path $root 'ShadowPlayer_1.1.1_x64-setup.exe'
    $entries = [IO.Directory]::GetFileSystemEntries($root)
    Assert-Condition ($entries.Length -eq 3)
    foreach ($entry in $entries) {
        Assert-PlainPath $entry
        Assert-Condition ($entry -ceq $msi -or $entry -ceq $setup -or $entry -ceq $scriptPath)
        Assert-Condition (-not [IO.Directory]::Exists($entry))
    }
    $script:stage = 'paths_digest'
    Assert-Condition ((Get-FileDigest $msi) -ceq $MsiSha256 -and (Get-FileDigest $setup) -ceq $SetupSha256)
    $script:packageMsi = $msi
    $script:packageSetup = $setup
    Assert-StagedPackage $setup
    $script:setupLock = [IO.File]::Open($setup, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    Assert-Condition ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($script:setupLock)).ToLowerInvariant() -ceq $SetupSha256)
    $script:setupLock.Position = 0
    $script:stage = 'handshake'
    $stdin = [Console]::OpenStandardInput()
    Assert-Condition ((Read-BoundedLine $stdin 160 10000) -ceq ('SPQA1|' + $Commit + '|' + $ExpectedSid))
    $script:stage = 'package'
    $database = $null
    $query = $null
    $record = $null
    $com = New-Object -ComObject WindowsInstaller.Installer
    try {
        $database = $com.OpenDatabase($msi, 0)
        $query = $database.OpenView('SELECT * FROM Property')
        [void]$query.Execute()
        $props = @{}
        for ($i = 0; $i -lt 2048; $i++) {
            $record = $query.Fetch()
            if ($null -eq $record) { break }
            $key = [string]$record.StringData(1)
            if ($key -cin @('ALLUSERS', 'MSIINSTALLPERUSER')) {
                Assert-Condition ([string]::IsNullOrEmpty([string]$record.StringData(2)))
            }
            if ($key -cin @('ProductCode', 'ProductVersion', 'UpgradeCode', 'ProductName', 'Manufacturer')) {
                Assert-Condition (-not $props.ContainsKey($key))
                $props[$key] = [string]$record.StringData(2)
            }
        }
        Assert-Condition ($i -lt 2048)
        Assert-Condition ($props.Count -eq 5 -and $props.ProductCode -ceq $script:product -and $props.ProductVersion -ceq '1.1.1' -and $props.UpgradeCode -ceq '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}' -and $props.ProductName -ceq 'ShadowPlayer' -and $props.Manufacturer -ceq 'KingsleyHK0323')
    } finally {
        if ($null -ne $record) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($record) }
        if ($null -ne $query) {
            try { [void]$query.Close() }
            finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($query) }
        }
        if ($null -ne $database) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($database) }
    }
    $script:installer = $com
    $installRoot = Join-Path $local 'Programs\ShadowPlayer'
    $script:enginePath = Join-Path $installRoot 'ShadowPlayerEngine.exe'
    $script:stateDir = Join-Path $local 'ShadowPlayer'
    $script:msiexec = Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::System)) 'msiexec.exe'
    $fixtureRoot = Join-Path $userProfile ('sp-profile-fixture-' + $suffix)
    $script:stage = 'install_product'
    Assert-Product $false
    $script:stage = 'install_path'
    $programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
    Assert-PlainPath $programs
    $shortcutRoot = Join-Path $programs 'ShadowPlayer'
    Assert-Condition (-not [IO.Directory]::Exists($shortcutRoot) -and -not [IO.File]::Exists($shortcutRoot))
    Assert-Condition (-not [IO.Directory]::Exists($installRoot) -and -not [IO.File]::Exists($installRoot))
    Assert-Condition (-not [IO.Directory]::Exists($script:stateDir) -and -not [IO.File]::Exists($script:stateDir))
    Assert-Condition (-not [IO.Directory]::Exists($fixtureRoot) -and -not [IO.File]::Exists($fixtureRoot))
    # Open no UI and require the exact fresh result before the real MSI install.
    $script:stage = 'install_product'
    Assert-Condition ((Invoke-SetupCheck) -ceq 'new')
    Assert-Product $false
    Assert-Condition (-not [IO.Directory]::Exists($installRoot) -and -not [IO.File]::Exists($installRoot))
    Assert-Condition (-not [IO.Directory]::Exists($script:stateDir) -and -not [IO.File]::Exists($script:stateDir))
    Assert-Condition (-not [IO.Directory]::Exists($shortcutRoot) -and -not [IO.File]::Exists($shortcutRoot))
    $script:stage = 'install_hash'
    Assert-Condition ((Get-FileDigest $msi) -ceq $MsiSha256)
    Invoke-Msi -Arguments @('/i', $msi, '/qn', '/norestart', 'REBOOT=ReallySuppress') -Installing $true
    $script:stage = 'install_product'
    Assert-ProductRegistration $true
    $script:stage = 'install_path'
    Assert-InstalledEngine
    $script:owned = $true
    # The installed MSI must remain intact even when cross-account inspection is denied.
    $script:stage = 'install_product'
    Assert-Product $true
    $guiPath = Join-Path $installRoot 'ShadowPlayer.exe'
    Assert-PlainPath $guiPath
    $guiInfo = [IO.FileInfo]::new($guiPath)
    Assert-Condition ($guiInfo.Exists -and $guiInfo.Length -gt 0)
    $beforeCheck = Get-InstalledSnapshot $installRoot
    $mirrorBefore = Test-ExactMachineMirror
    $check = Invoke-SetupCheck
    Assert-Condition ($check -ceq 'current' -or ($mirrorBefore -and $check -cin @('denied30', 'denied32')))
    Assert-Product $true
    Assert-Condition ((Test-ExactMachineMirror) -eq $mirrorBefore)
    $afterCheck = Get-InstalledSnapshot $installRoot
    Assert-SameInstalledSnapshot $beforeCheck $afterCheck
    $script:stage = 'fixtures'
    # Create only new, account-owned synthetic files. Never remove them manually.
    Assert-Condition (-not [IO.Directory]::Exists($script:stateDir) -and -not [IO.File]::Exists($script:stateDir))
    [void](New-Item -ItemType Directory -Path $script:stateDir -ErrorAction Stop)
    [void](New-Item -ItemType Directory -Path $fixtureRoot -ErrorAction Stop)
    $script:preferences = Join-Path $script:stateDir 'app-preferences.json'
    $script:notice = Join-Path $script:stateDir 'notice-acceptance.json'
    $script:workspaceFile = Join-Path $fixtureRoot 'workspace.json'
    $script:exportFile = Join-Path $fixtureRoot 'export.json'
    $script:preferencesHash = Write-NewFixture $script:preferences '{"schema":"shadowplayer-app-preferences/1","storage_consent":false,"update_check_permission":false}'
    $script:noticeHash = Write-NewFixture $script:notice '{"version":"2026-12-16-r1"}'
    $script:workspaceHash = Write-NewFixture $script:workspaceFile '{"synthetic":"workspace"}'
    $script:exportHash = Write-NewFixture $script:exportFile '{"synthetic":"export"}'
    Assert-OriginalState
    $script:stage = 'cancel'
    Start-Engine
    $view = Invoke-Engine 'profile_check' @{}
    Assert-ProfileView $view $true
    $initialStamp = $view.stamp
    Invoke-Engine 'profile_reset' @{ confirmed = $false } $true
    Assert-OriginalState
    $script:stage = 'stale'
    Invoke-Engine 'profile_reset' @{ confirmed = $true } $true
    Assert-OriginalState
    $script:stage = 'reset'
    $view = Invoke-Engine 'profile_check' @{}
    Assert-ProfileView $view $true
    Assert-Condition ($view.stamp -ceq $initialStamp)
    $view = Invoke-Engine 'profile_reset' @{ confirmed = $true }
    Assert-ProfileView $view $false
    Assert-ResetState
    Stop-Engine
    $script:stage = 'reopen'
    Start-Engine
    $view = Invoke-Engine 'profile_check' @{}
    Assert-ProfileView $view $false
    Assert-ResetState
    Stop-Engine
    $script:stage = 'uninstall'
    Assert-Product $true
    # An uncertain uninstall must never be retried automatically.
    $script:owned = $false
    Invoke-Msi -Arguments @('/x', $script:product, '/qn', '/norestart', 'REBOOT=ReallySuppress')
    Assert-Product $false
    Assert-Condition (-not [IO.File]::Exists($script:enginePath))
    Assert-ResetState
    [Console]::Out.WriteLine('STANDARD_PROFILE_OK cancel=1 stale=1 reset=1 preserved=1 reopened=1 removed=1')
    exit 0
} catch {
    # Report only a fixed stage; keep the first failure if cleanup also fails.
    $failedStage = $script:stage
    if ($null -ne $script:engine) {
        try {
            if (-not $script:engine.HasExited) {
                $script:engine.Kill()
                [void]$script:engine.WaitForExit(2000)
            }
            $script:engine.Dispose()
        } catch {}
    }
    if ($script:owned) {
        try {
            Assert-Product $true
            Invoke-Msi -Arguments @('/x', $script:product, '/qn', '/norestart', 'REBOOT=ReallySuppress')
            Assert-Product $false
        } catch {}
    }
    if ($failedStage -cnotin @('arguments', 'identity', 'paths', 'paths_profile', 'paths_temp', 'paths_temp_owner', 'paths_temp_acl', 'paths_temp_create', 'paths_temp_env', 'paths_temp_verify', 'paths_stage', 'paths_acl', 'paths_entries', 'paths_digest', 'handshake', 'package', 'install', 'install_hash', 'install_launch', 'install_exit', 'install_timeout', 'install_1603', 'install_1619', 'install_1625', 'install_policy_disable_msi', 'install_policy_user', 'install_policy_srp', 'install_other', 'install_preflight', 'install_conditions', 'install_validate', 'install_initialize', 'install_components', 'install_files', 'install_registry', 'install_shortcuts', 'install_register', 'install_publish', 'install_finalize', 'install_remove', 'install_product', 'install_path', 'fixtures', 'cancel', 'stale', 'reset', 'reopen', 'uninstall', 'internal')) { $failedStage = 'internal' }
    [Console]::Out.WriteLine('STANDARD_PROFILE_FAIL ' + $failedStage)
    exit 1
} finally {
    if ($null -ne $script:setupLock) { $script:setupLock.Dispose() }
}
