# OpenAI-Codex_StandardHostAZ
# OpenAI-Codex_ProfileHostBC
# OpenAI-Codex_Issue02_SC05
# Hosted Windows-only parent for the isolated standard-profile acceptance case.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$WarningPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Assert-Condition([bool]$Condition) {
    if (-not $Condition) { throw 'Rejected' }
}

function Get-PlainPath([string]$Path, [bool]$Directory) {
    Assert-Condition ($Path -cmatch '^[A-Za-z]:\\' -and $Path -notmatch '(^|\\)\.{1,2}(\\|$)')
    $full = [IO.Path]::GetFullPath($Path)
    Assert-Condition ([string]::Equals($full.TrimEnd('\'), $Path.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase))
    $parts = [Collections.Generic.Stack[string]]::new()
    $part = $full
    while ($part) {
        $parts.Push($part)
        $parent = [IO.Directory]::GetParent($part)
        if ($null -eq $parent) { break }
        $part = $parent.FullName
    }
    while ($parts.Count -gt 0) {
        $item = Get-Item -LiteralPath ($parts.Pop()) -Force
        Assert-Condition (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -eq 0)
    }
    $last = Get-Item -LiteralPath $full -Force
    Assert-Condition ([bool]$last.PSIsContainer -eq $Directory)
    return $full
}

function Get-StreamSha256([IO.Stream]$Stream) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $Stream.Position = 0
        $value = [Convert]::ToHexString($hash.ComputeHash($Stream)).ToLowerInvariant()
        $Stream.Position = 0
        return $value
    } finally { $hash.Dispose() }
}

function Get-BlobId([byte[]]$Bytes) {
    $hash = [Security.Cryptography.IncrementalHash]::CreateHash([Security.Cryptography.HashAlgorithmName]::SHA1)
    try {
        $header = [Text.Encoding]::ASCII.GetBytes('blob ' + $Bytes.Length.ToString([Globalization.CultureInfo]::InvariantCulture) + [char]0)
        $hash.AppendData($header)
        $hash.AppendData($Bytes)
        return [Convert]::ToHexString($hash.GetHashAndReset()).ToLowerInvariant()
    } finally { $hash.Dispose() }
}

# Git may check out text with CRLF. Compare both the exact bytes and the
# canonical LF form against the committed blob, without invoking clean filters.
function Assert-ScriptBlob([byte[]]$Bytes, [string]$Expected) {
    Assert-Condition ($Bytes.Length -gt 0 -and $Bytes.Length -le 1048576)
    if ((Get-BlobId $Bytes) -ceq $Expected) { return }
    $utf8 = [Text.UTF8Encoding]::new($false, $true)
    $text = $utf8.GetString($Bytes)
    $crlf = ([string][char]13) + ([string][char]10)
    $lf = [string][char]10
    $normalized = $utf8.GetBytes($text.Replace($crlf, $lf))
    Assert-Condition ((Get-BlobId $normalized) -ceq $Expected)
}

function Read-CapturedProcess([Diagnostics.Process]$Process, [int]$Seconds) {
    # Read both pipes concurrently. A single stderr byte or excess stdout fails.
    $out = [byte[]]::new(257)
    $err = [byte[]]::new(1)
    $used = 0
    $outDone = $false
    $errDone = $false
    $outRead = $Process.StandardOutput.BaseStream.ReadAsync($out, 0, $out.Length)
    $errRead = $Process.StandardError.BaseStream.ReadAsync($err, 0, 1)
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while (-not ($outDone -and $errDone -and $Process.HasExited)) {
        Assert-Condition ($watch.Elapsed.TotalSeconds -lt $Seconds)
        if (-not $outDone -and $outRead.IsCompleted) {
            $n = $outRead.GetAwaiter().GetResult()
            if ($n -eq 0) { $outDone = $true }
            else {
                $used += $n
                Assert-Condition ($used -le 256)
                $outRead = $Process.StandardOutput.BaseStream.ReadAsync($out, $used, $out.Length - $used)
            }
        }
        if (-not $errDone -and $errRead.IsCompleted) {
            Assert-Condition ($errRead.GetAwaiter().GetResult() -eq 0)
            $errDone = $true
        }
        if (-not ($outDone -and $errDone -and $Process.HasExited)) { Start-Sleep -Milliseconds 25 }
    }
    for ($i = 0; $i -lt $used; $i++) { Assert-Condition ($out[$i] -le 127) }
    return [pscustomobject]@{ Text = [Text.Encoding]::ASCII.GetString($out, 0, $used); Exit = $Process.ExitCode }
}

function Close-OwnedProcess([Diagnostics.Process]$Process) {
    if ($null -eq $Process) { return }
    try {
        if (-not $Process.HasExited) {
            $Process.Kill()
            Assert-Condition ($Process.WaitForExit(5000))
        }
    } finally { $Process.Dispose() }
}

function Get-CommitValue([string]$Git, [string]$Root, [string]$Value) {
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Git
    $info.WorkingDirectory = $Root
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    # This read-only Git process receives no workflow environment or credentials.
    $info.Environment.Clear()
    $info.Environment['SystemRoot'] = [Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)
    $info.Environment['GIT_CONFIG_NOSYSTEM'] = '1'
    $info.Environment['GIT_CONFIG_GLOBAL'] = 'NUL'
    $info.Environment['GIT_OPTIONAL_LOCKS'] = '0'
    $info.Environment['GIT_TERMINAL_PROMPT'] = '0'
    foreach ($arg in @('--no-optional-locks', 'rev-parse', '--verify', $Value)) { $info.ArgumentList.Add($arg) }
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $info
    $started = $false
    try {
        $started = $process.Start()
        Assert-Condition $started
        $process.StandardInput.Close()
        $reply = Read-CapturedProcess $process 30
        Assert-Condition ($reply.Exit -eq 0 -and $reply.Text -cmatch '\A([0-9a-f]{40})\r?\n\z')
        return $Matches[1]
    } finally {
        if ($started) { Close-OwnedProcess $process } else { $process.Dispose() }
    }
}

# OpenAI-Codex_StandardHostAZ: Verify membership by the newly created SID only.
function Test-ExactUsersMembership([Security.Principal.SecurityIdentifier]$Sid) {
    $users = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')
    $members = @(Get-LocalGroupMember -SID $users -ErrorAction Stop |
        Where-Object { $null -ne $_.SID -and $_.SID.Value -ceq $Sid.Value })
    Assert-Condition ($members.Count -le 1)
    if ($members.Count -eq 1) {
        Assert-Condition ($members[0].ObjectClass -eq 'User')
        return $true
    }
    return $false
}

function New-PrivatePassword {
    $sets = @('ABCDEFGHJKLMNPQRSTUVWXYZ', 'abcdefghijkmnopqrstuvwxyz', '23456789', '!@#%+-_')
    $all = $sets -join ''
    $secret = [Security.SecureString]::new()
    try {
        foreach ($set in $sets) {
            $secret.AppendChar($set[[Security.Cryptography.RandomNumberGenerator]::GetInt32($set.Length)])
        }
        for ($i = 0; $i -lt 28; $i++) {
            $secret.AppendChar($all[[Security.Cryptography.RandomNumberGenerator]::GetInt32($all.Length)])
        }
        $secret.MakeReadOnly()
        return $secret
    } catch { $secret.Dispose(); throw }
}

function New-PrivateDirectory([string]$Path, [Security.Principal.SecurityIdentifier]$Sid) {
    $system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
    $admins = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($admins)
    $acl.SetAccessRuleProtection($true, $false)
    $inherit = [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
    $propagate = [Security.AccessControl.PropagationFlags]::None
    foreach ($entry in @(
        @($system, [Security.AccessControl.FileSystemRights]::FullControl),
        @($admins, [Security.AccessControl.FileSystemRights]::FullControl),
        @($Sid, [Security.AccessControl.FileSystemRights]::ReadAndExecute)
    )) {
        $rule = [Security.AccessControl.FileSystemAccessRule]::new($entry[0], $entry[1], $inherit, $propagate, [Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule)
    }
    Assert-Condition (-not (Test-Path -LiteralPath $Path))
    $directory = [IO.DirectoryInfo]::new($Path)
    [IO.FileSystemAclExtensions]::Create($directory, $acl)
    [void](Get-PlainPath $Path $true)
    Assert-PrivateAcl $Path $Sid $true
    Assert-Condition ([IO.Directory]::GetFileSystemEntries($Path).Length -eq 0)
}

function Assert-PrivateAcl([string]$Path, [Security.Principal.SecurityIdentifier]$Sid, [bool]$Directory) {
    $acl = Get-Acl -LiteralPath $Path
    if ($Directory) {
        Assert-Condition ($acl.AreAccessRulesProtected -and $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ceq 'S-1-5-32-544')
    }
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    Assert-Condition ($rules.Count -eq 3)
    $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($rule in $rules) {
        $id = $rule.IdentityReference.Value
        Assert-Condition ($seen.Add($id) -and $rule.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow)
        if ($id -ceq $Sid.Value) { $expected = [int]([Security.AccessControl.FileSystemRights]::ReadAndExecute -bor [Security.AccessControl.FileSystemRights]::Synchronize) }
        elseif ($id -ceq 'S-1-5-18' -or $id -ceq 'S-1-5-32-544') { $expected = [int][Security.AccessControl.FileSystemRights]::FullControl }
        else { throw 'Rejected' }
        Assert-Condition ([int]$rule.FileSystemRights -eq $expected)
        Assert-Condition ([bool]$rule.IsInherited -eq (-not $Directory))
    }
    Assert-Condition ($seen.Contains($Sid.Value) -and $seen.Contains('S-1-5-18') -and $seen.Contains('S-1-5-32-544'))
}

function Copy-VerifiedFile([string]$Source, [string]$Destination, [string]$ExpectedSha, [string]$ExpectedBlob) {
    [void](Get-PlainPath $Source $false)
    $sourceStream = [IO.File]::Open($Source, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        if ($ExpectedSha) { Assert-Condition ((Get-StreamSha256 $sourceStream) -ceq $ExpectedSha) }
        if ($ExpectedBlob) {
            Assert-Condition ($sourceStream.Length -gt 0 -and $sourceStream.Length -le 1048576)
            $bytes = [byte[]]::new([int]$sourceStream.Length)
            $offset = 0
            while ($offset -lt $bytes.Length) {
                $n = $sourceStream.Read($bytes, $offset, $bytes.Length - $offset)
                Assert-Condition ($n -gt 0)
                $offset += $n
            }
            Assert-ScriptBlob $bytes $ExpectedBlob
            $sourceStream.Position = 0
        }
        $output = [IO.File]::Open($Destination, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $sourceStream.CopyTo($output) } finally { $output.Dispose() }
        [void](Get-PlainPath $Destination $false)
        $check = [IO.File]::Open($Destination, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try {
            Assert-Condition ((Get-StreamSha256 $check) -ceq (Get-StreamSha256 $sourceStream))
        } finally { $check.Dispose() }
    } finally { $sourceStream.Dispose() }
}

$accountSid = $null
$accountName = $null
$secret = $null
$child = $null
$childStarted = $false
$success = $false
$phase = 'parent_gate'
$failure = 'parent_gate'
try {
    Assert-Condition ($args.Count -eq 0 -and $IsWindows -and [Environment]::Is64BitProcess)
    Assert-Condition ($env:GITHUB_ACTIONS -ceq 'true' -and $env:RUNNER_ENVIRONMENT -ceq 'github-hosted' -and
        $env:RUNNER_OS -ceq 'Windows' -and $env:RUNNER_ARCH -ceq 'X64' -and $env:ImageOS -cin @('win25', 'win25-vs2026') -and
        $env:GITHUB_JOB -ceq 'standard-profile' -and $env:GITHUB_EVENT_NAME -ceq 'push' -and
        $env:GITHUB_REF -ceq 'refs/heads/Source_Code' -and
        $env:GITHUB_REPOSITORY -ceq 'KingsleyHK0323/ShadowPlayer' -and $env:SP_STANDARD_PROFILE_QA -ceq '1')
    Assert-Condition ($env:SP_PROFILE_MSI_SHA256 -cmatch '\A[0-9a-f]{64}\z' -and
        $env:SP_PROFILE_SETUP_SHA256 -cmatch '\A[0-9a-f]{64}\z' -and
        $env:SP_PROFILE_ENGINE_SHA256 -cmatch '\A[0-9a-f]{64}\z' -and
        $env:SP_PROFILE_COMMIT -cmatch '\A[0-9a-f]{40}\z' -and $env:SP_PROFILE_COMMIT -ceq $env:GITHUB_SHA)
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    try {
        $principal = [Security.Principal.WindowsPrincipal]::new($identity)
        Assert-Condition ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))
    } finally { $identity.Dispose() }

    $phase = 'parent_source'
    $root = Get-PlainPath $env:GITHUB_WORKSPACE $true
    $temp = Get-PlainPath $env:RUNNER_TEMP $true
    $expectedParent = [IO.Path]::Combine($root, 'tests', 'windows', 'Invoke-StandardProfileTest.ps1')
    Assert-Condition ([string]::Equals((Get-PlainPath $PSCommandPath $false), $expectedParent, [StringComparison]::OrdinalIgnoreCase))
    [void](Get-PlainPath ([IO.Path]::Combine($root, '.git')) $true)
    $programFiles = [Environment]::GetFolderPath([Environment+SpecialFolder]::ProgramFiles)
    $git = Get-PlainPath ([IO.Path]::Combine($programFiles, 'Git', 'cmd', 'git.exe')) $false
    $pwsh = Get-PlainPath ([IO.Path]::Combine($programFiles, 'PowerShell', '7', 'pwsh.exe')) $false
    Assert-Condition ((Get-CommitValue $git $root 'HEAD') -ceq $env:SP_PROFILE_COMMIT)
    $parentBlob = Get-CommitValue $git $root ($env:SP_PROFILE_COMMIT + ':tests/windows/Invoke-StandardProfileTest.ps1')
    $childBlob = Get-CommitValue $git $root ($env:SP_PROFILE_COMMIT + ':tests/windows/Test-StandardProfile.ps1')
    $parentStream = [IO.File]::Open($expectedParent, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        Assert-Condition ($parentStream.Length -gt 0 -and $parentStream.Length -le 1048576)
        $parentBytes = [byte[]]::new([int]$parentStream.Length)
        $offset = 0
        while ($offset -lt $parentBytes.Length) {
            $n = $parentStream.Read($parentBytes, $offset, $parentBytes.Length - $offset)
            Assert-Condition ($n -gt 0)
            $offset += $n
        }
        Assert-ScriptBlob $parentBytes $parentBlob
    } finally { $parentStream.Dispose() }
    $childSource = Get-PlainPath ([IO.Path]::Combine($root, 'tests', 'windows', 'Test-StandardProfile.ps1')) $false
    $package = Get-PlainPath ([IO.Path]::Combine($temp, 'standard-profile-package')) $true
    $msiName = 'ShadowPlayer_1.1.1_x64_en-US.msi'
    $setupName = 'ShadowPlayer_1.1.1_x64-setup.exe'
    $items = @(Get-ChildItem -LiteralPath $package -Force)
    Assert-Condition ($items.Count -eq 3)
    foreach ($name in @($msiName, $setupName, 'SHA256SUMS.txt')) {
        $matchesName = @($items | Where-Object { $_.Name -ceq $name -and -not $_.PSIsContainer })
        Assert-Condition ($matchesName.Count -eq 1)
        [void](Get-PlainPath ([IO.Path]::Combine($package, $name)) $false)
    }
    $sumPath = [IO.Path]::Combine($package, 'SHA256SUMS.txt')
    $sumInfo = [IO.FileInfo]::new($sumPath)
    Assert-Condition ($sumInfo.Length -gt 0 -and $sumInfo.Length -le 512)
    $sums = [IO.File]::ReadAllLines($sumPath, [Text.UTF8Encoding]::new($false, $true))
    Assert-Condition ($sums.Length -eq 2 -and $sums[0] -ceq ($env:SP_PROFILE_MSI_SHA256 + '  ' + $msiName))
    $setupPattern = '\A([0-9a-f]{64})  ' + [regex]::Escape($setupName) + '\z'
    Assert-Condition ($sums[1] -cmatch $setupPattern)
    $setupSha = $Matches[1]
    Assert-Condition ($setupSha -ceq $env:SP_PROFILE_SETUP_SHA256)
    foreach ($pair in @(@($msiName, $env:SP_PROFILE_MSI_SHA256), @($setupName, $setupSha))) {
        $file = [IO.File]::Open([IO.Path]::Combine($package, $pair[0]), [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try { Assert-Condition ((Get-StreamSha256 $file) -ceq $pair[1]) } finally { $file.Dispose() }
    }

    $phase = 'parent_account'
    $random = [byte[]]::new(6)
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($random) } finally { $rng.Dispose() }
    $suffix = [Convert]::ToHexString($random).ToLowerInvariant()
    $name = 'SPQA' + $suffix
    $stage = [IO.Path]::Combine($temp, 'sp-profile-' + $suffix)
    Assert-Condition (-not (Test-Path -LiteralPath $stage))
    $secret = New-PrivatePassword
    $created = New-LocalUser -Name $name -Password $secret -AccountExpires (Get-Date).AddHours(1)
    Assert-Condition ($created.Name -ceq $name -and $created.SID.Value -cmatch '\AS-1-5-21-\d+-\d+-\d+-\d+\z')
    $accountSid = $created.SID
    $accountName = $name
    $checkUser = Get-LocalUser -SID $accountSid
    Assert-Condition ($checkUser.Name -ceq $accountName -and $checkUser.SID.Value -ceq $accountSid.Value -and $checkUser.Enabled)
    # Only this newly created account may be added to the built-in Users group.
    if (-not (Test-ExactUsersMembership $accountSid)) {
        Add-LocalGroupMember -SID ([Security.Principal.SecurityIdentifier]::new('S-1-5-32-545')) -Member $created
    }
    Assert-Condition (Test-ExactUsersMembership $accountSid)

    $phase = 'parent_stage'
    New-PrivateDirectory $stage $accountSid
    $msi = [IO.Path]::Combine($stage, $msiName)
    $childFile = [IO.Path]::Combine($stage, 'Test-StandardProfile.ps1')
    $setup = [IO.Path]::Combine($stage, $setupName)
    Copy-VerifiedFile ([IO.Path]::Combine($package, $msiName)) $msi $env:SP_PROFILE_MSI_SHA256 ''
    Copy-VerifiedFile ([IO.Path]::Combine($package, $setupName)) $setup $setupSha ''
    Copy-VerifiedFile $childSource $childFile '' $childBlob
    Assert-PrivateAcl $msi $accountSid $false
    Assert-PrivateAcl $setup $accountSid $false
    Assert-PrivateAcl $childFile $accountSid $false
    Assert-Condition ([IO.Directory]::GetFileSystemEntries($stage).Length -eq 3)
    $childStream = [IO.File]::Open($childFile, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try { $childSha = Get-StreamSha256 $childStream } finally { $childStream.Dispose() }

    $phase = 'parent_child'
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $pwsh
    $info.WorkingDirectory = $stage
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $info.UserName = $accountName
    $info.Domain = '.'
    $info.Password = $secret
    $info.LoadUserProfile = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    # Do not access Environment or EnvironmentVariables here. With credentials
    # and no supplied block, Windows creates the target user's environment.
    foreach ($arg in @('-NoLogo', '-NoProfile', '-NonInteractive', '-File', $childFile,
        '-ExpectedSid', $accountSid.Value, '-MsiSha256', $env:SP_PROFILE_MSI_SHA256,
        '-EngineSha256', $env:SP_PROFILE_ENGINE_SHA256, '-Commit', $env:SP_PROFILE_COMMIT,
        '-SetupSha256', $setupSha)) {
        $info.ArgumentList.Add($arg)
    }
    $child = [Diagnostics.Process]::new()
    $child.StartInfo = $info
    $childStarted = $child.Start()
    Assert-Condition $childStarted
    $child.StandardInput.WriteLine('SPQA1|' + $env:SP_PROFILE_COMMIT + '|' + $accountSid.Value)
    $child.StandardInput.Close()
    $reply = Read-CapturedProcess $child 600
    $phase = 'parent_protocol'
    $okLine = 'STANDARD_PROFILE_OK cancel=1 stale=1 reset=1 preserved=1 reopened=1 removed=1'
    # OpenAI-Codex_ProfileCodesBE: accept the fixed temporary path phases.
    # OpenAI-Codex_ProfileCodesBG: accept the fixed install phases.
    # OpenAI-Codex_ProfileCodesBH: accept the fixed installer failure codes.
    # OpenAI-Codex_CodesBI: accept fixed policy codes only.
    if ($reply.Exit -eq 1 -and $reply.Text -cmatch '\ASTANDARD_PROFILE_FAIL (arguments|identity|paths|paths_profile|paths_temp|paths_temp_owner|paths_temp_acl|paths_temp_create|paths_temp_env|paths_temp_verify|paths_stage|paths_acl|paths_entries|paths_digest|handshake|package|install|install_hash|install_launch|install_exit|install_timeout|install_1603|install_1619|install_1625|install_policy_disable_msi|install_policy_user|install_policy_srp|install_other|install_preflight|install_conditions|install_validate|install_initialize|install_components|install_files|install_registry|install_shortcuts|install_register|install_publish|install_finalize|install_remove|install_product|install_path|fixtures|cancel|stale|reset|reopen|uninstall|internal)\r?\n\z') {
        $phase = 'child_' + $Matches[1]
        throw 'Rejected'
    }
    Assert-Condition ($reply.Exit -eq 0 -and ($reply.Text -ceq ($okLine + [char]10) -or
        $reply.Text -ceq ($okLine + [char]13 + [char]10)))
    $phase = 'parent_recheck'
    [void](Get-PlainPath $stage $true)
    Assert-PrivateAcl $stage $accountSid $true
    Assert-Condition ([IO.Directory]::GetFileSystemEntries($stage).Length -eq 3)
    foreach ($pair in @(@($msi, $env:SP_PROFILE_MSI_SHA256), @($setup, $setupSha), @($childFile, $childSha))) {
        [void](Get-PlainPath $pair[0] $false)
        Assert-PrivateAcl $pair[0] $accountSid $false
        $file = [IO.File]::Open($pair[0], [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try { Assert-Condition ((Get-StreamSha256 $file) -ceq $pair[1]) } finally { $file.Dispose() }
    }
    $success = $true
} catch {
    $failure = $phase
    $success = $false
} finally {
    if ($null -ne $child) {
        try {
            if ($childStarted) { Close-OwnedProcess $child } else { $child.Dispose() }
        } catch { $success = $false; $failure = 'parent_process' }
    }
    if ($null -ne $accountSid) {
        try {
            $current = Get-LocalUser -SID $accountSid
            Assert-Condition ($current.Name -ceq $accountName -and $current.SID.Value -ceq $accountSid.Value)
            Disable-LocalUser -SID $accountSid
            $disabled = Get-LocalUser -SID $accountSid
            Assert-Condition ($disabled.Name -ceq $accountName -and $disabled.SID.Value -ceq $accountSid.Value -and -not $disabled.Enabled)
        } catch { $success = $false; $failure = 'parent_disable' }
    }
    if ($null -ne $secret) { $secret.Dispose() }
    # No account or directory is deleted. The hosted VM is disposable.
}
if ($success) {
    [Console]::Out.WriteLine('STANDARD_PROFILE_OK cancel=1 stale=1 reset=1 preserved=1 reopened=1 removed=1')
    exit 0
}
[Console]::Out.WriteLine('STANDARD_PROFILE_FAIL ' + $failure)
exit 1
