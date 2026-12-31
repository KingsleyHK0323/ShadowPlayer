"""Source-only contracts for bounded Windows upgrade recovery.

These checks inspect the integrated workflow and installer sources. Hosted
installation remains responsible for exercising Windows Installer itself.
"""

# OpenAI-Codex_GateFixBF
# OpenAI-Codex_GateTestsBH
# OpenAI-Codex_GateTestsBI
# OpenAI-Codex_GateTestsBG
# OpenAI-Codex_GateTestsBE
# OpenAI-Codex_GateTestsBD
# OpenAI-Codex_SourceCode04, OpenAI-Codex_snapshot111_qa
# OpenAI-Codex_SourceCode03: check the installed native desktop acceptance contract.
# OpenAI-Codex_Issue02_SC03

import json
import os
import sys
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / "packaging/windows/beta/installer"
MSI_PINS = {
    "100": (
        "1.0.0",
        "ShadowPlayer_1.0.0_x64_en-US.msi",
        27602944,
        "bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35",
    ),
    "101": (
        "1.0.1",
        "ShadowPlayer_1.0.1_x64_en-US.msi",
        27680768,
        "9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8",
    ),
}

# OpenAI-Codex_snapshot111_qa: the published 1.1.0 baseline is separate from the two-file recovery archive.
PUBLISHED_MSI_PINS = {
    **MSI_PINS,
    "110": (
        "1.1.0",
        "ShadowPlayer_1.1.0_x64_en-US.msi",
        28753920,
        "a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9",
    ),
}
SETUP_PINS = {
    "100": (27617336, "85894309e4244f8976af1a026dfc6efa164a10418754e9962e114c7aa349d245"),
    "101": (27695672, "d0e5cdebc3a0130d2b78f1d5b6f29137c78591b635af154f9950ea52849a1355"),
    "110": (28777528, "36d4ef2cc40eefc25857ba4d3e9e766bce9d10028e237127c135195718f9439a"),
}


class WindowsUpgradeRecoverySourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def read(path):
            return path.read_text(encoding="utf-8-sig")

        cls.workflow = read(ROOT / ".github/workflows/windows-beta.yml")
        cls.installed = read(INSTALLER / "Test-InstalledCandidate.ps1")
        cls.build = read(INSTALLER / "Build-WindowsCandidate.ps1")
        cls.setup = read(INSTALLER / "SetupLauncher.cs")
        cls.validation = read(INSTALLER / "Test-WindowsCandidatePackage.ps1")
        cls.pins = read(INSTALLER / "WindowsCandidate.MsiTools.psm1")

    def step(self, name):
        pattern = rf"(?ms)^      - name: {re.escape(name)}[ \t]*\n(.*?)(?=^      - |\Z)"
        matches = re.findall(pattern, self.workflow)
        self.assertEqual(len(matches), 1, name)
        return matches[0]

    def assert_order(self, text, *parts):
        offset = 0
        for part in parts:
            index = text.find(part, offset)
            self.assertNotEqual(index, -1, part)
            offset = index + len(part)

    def test_returning_home_filters_only_one_verified_winit_target(self):
        # OpenAI-Codex_GateTestsBE: Verify identity before accepting either permitted style.
        source = self.installed
        classifier = source[source.index("private static bool HasEmptyWindowTitle("):
                            source.index("public static WindowSnapshot[] GetVisibleOwnedWindows(")]
        self.assert_order(classifier, "private static bool HasEmptyWindowTitle(", "GetWindowTextLength(hWnd)",
                          "GetWindowText(hWnd, title, title.Capacity)", "private static int CheckWinitEventTarget(",
                          "styleKind = -1", "if (!targetClass) return -1",
                          "!emptyTitle || threadId == 0 || owner != IntPtr.Zero || !hasArea",
                          "!IsWindowVisible(hWnd) || IsIconic(hWnd)", "GetWindowLong(hWnd, -16)",
                          "GetWindowLong(hWnd, -20)", "(extended & ~0x00000100u) != 0x080800A0u",
                          "GetWindowThreadProcessId(hWnd, out currentProcess)",
                          "GetClassKind(hWnd, out diagnosticClass, out currentTargetClass)",
                          "currentThread != threadId || currentProcess != processId || !currentTargetClass",
                          "GetWindow(hWnd, 4) != IntPtr.Zero", "!HasEmptyWindowTitle(hWnd)",
                          "styleKind = ((style & 0x90000000u)", "style & 0x04000000u",
                          "style & ~0x94000000u", "if ((style & ~0x04000000u) != 0x90000000u) return 3", "return 0")
        self.assertIn('String.Equals(value, "Winit Thread Event Target", StringComparison.Ordinal)', source)
        self.assertIn("WinitEventTarget = winitCheck == 0", source)
        self.assertIn("WinitTargetCheck = winitCheck", source)
        self.assertIn("WinitStyleKind = winitStyleKind", source)
        helper = source[source.index("function Get-ReturningHomeWindows"):source.index("function Test-InstalledReturningHome")]
        self.assert_order(helper, "GetVisibleOwnedWindows($ProcessId)", "$main.Count -ne 1",
                          "$helpers = @(", "$_.Handle -ne $main[0].Handle", "$_.ThreadId -eq $main[0].ThreadId",
                          "[string]::IsNullOrEmpty($_.Title)", "$_.WinitEventTarget",
                          "$helpers.Count -ne 1", "$_.Handle -ne $helpers[0].Handle")
        self.assertEqual(helper.count("return $windows"), 2)
        self.assertIn("-not $_.WinitEventTarget", helper)
        home = source[source.index("function Test-InstalledReturningHome"):]
        self.assertGreaterEqual(home.count("Get-ReturningHomeWindows -ProcessId $processId"), 3)
        self.assert_order(home, "$window.ThreadId -eq $mainCandidate.ThreadId", "$window.WinitStyleKind -ge 0",
                          "$window.WinitStyleKind -le 7", "$script:homeWinitStyle = [int]$window.WinitStyleKind",
                          "$script:homeWinitStyleCount = [Math]::Min(2,", "$window.WinitTargetCheck -ge 1")
        self.assertIn("$script:homeWinitStyleCount -eq 1", home)
        self.assertIn("$script:homeWinitStyle -band 1", home)
        self.assertIn("$script:homeWinitStyle -band 2", home)
        self.assertIn("$script:homeWinitStyle -band 4", home)
        self.assertIn("GetVisibleOwnedWindows($ProcessId)", source[:source.index("function Get-ReturningHomeWindows")])

    def test_rollback_uses_new_file_collision_and_original_handle(self):
        # OpenAI-Codex_GateTestsBE: Require forward evidence and a distinct rollback execution marker.
        source = self.installed
        directory = source[source.index("public static class RollbackDirectory"):
                           source.index("$script:rollbackProof.Stage = 'baseline-proof'")]
        self.assert_order(directory, "CreateDirectoryW(path, IntPtr.Zero)", "return Open(path, true)",
                          "public static void Remove(", "Identity(handle) != expected",
                          "using (var check = Open(path, false))", "Identity(check) != expected",
                          "Directory.EnumerateFileSystemEntries(path)", "SetFileInformationByHandle(handle, 4")
        for guard in ("(info.Attributes & 0x400U) != 0", "(info.Attributes & 0x10U) == 0",
                      "info.IndexHigh == 0 && info.IndexLow == 0"):
            self.assertIn(guard, directory)
        identity = source[source.index("function Get-HostedRollbackFileIdentity"):
                          source.index("function Get-HostedRollbackLogEncoding")]
        for guard in ("ShadowPlayerEngine.exe", "$targetRows.Count -ne 1", "$targetRows[0].Key", "$names[$_] -eq 1"):
            self.assertIn(guard, identity)
        encoding = source[source.index("function Get-HostedRollbackLogEncoding"):
                          source.index("function Get-HostedRollbackCollisionProof")]
        self.assert_order(encoding, "16777216", "UTF-32 rollback logs are not supported", "UTF16LE", "UTF16BE", "UTF8")
        classifier = source[source.index("function Get-HostedRollbackCollisionProof"):
                            source.index("$rollbackDirectorySource = @'")]
        self.assert_order(classifier, "if ($rollbackExecution)", "$rollbackEnd.Success",
                          "$rollbackMarker =", "$rollbackHeader =", "ScriptType", "$rollbackExecution = $true",
                          "RollbackInfo", "$filesStarted = $true", "$copy = [regex]::Match", "SourceCabKey",
                          "$copyState = 'MATCHED'", "$errorMatch =", "$noteMatch =", "$collisionCode =",
                          "$fixedCode =", "if (-not $collisionCode)", "$targetMatches = $false",
                          "$targetField = if ($code -eq '1310') { '3' } else { '2' }",
                          "$matchingFields.Count -eq 1", "[StringComparer]::OrdinalIgnoreCase.Equals($value, $TargetPath)",
                          "$colonTarget =", "$quotedConflict = $code -eq '1301'", "$quotedInUse = $code -eq '1306'",
                          "$targetMatches = $colonTarget -or $quotedConflict -or $quotedInUse",
                          "$copyAge -le 32", "$active -ieq $copyAction", "$errorState = 'MATCHED'")
        self.assertIn("$code -in @('1301','1303','1304','1306','1310','1321')", classifier)
        self.assertIn("$code -in @('2203','2318','2321')", classifier)
        self.assertIn("$errorState = 'OTHER_CODE'", classifier)
        self.assertIn("Cannot create the file '", classifier)
        self.assertIn("A directory with this name already exists", classifier)
        self.assertIn("The file '", classifier)
        self.assertIn("is in use", classifier)
        self.assertIn("$invalid = $true", classifier)
        self.assertIn("$errorState -ne 'MATCHED'", classifier)
        start = source.index("# OpenAI-Codex_RollbackBC: Force a new-file collision")
        proof = source[start:source.index("# OpenAI-Codex_RejectModifiedBaseline", start)]
        self.assert_order(proof, "$newEngine.Count -ne 1", "$oldEngine.Count -ne 0",
                          "Assert-NoReparseAncestors -Path $collisionPath", "(Test-Path -LiteralPath $collisionPath)",
                          "RollbackDirectory]::Create($collisionPath)", "RollbackDirectory]::Identity($collision)",
                          "-TrackRollback", "finally {", "RollbackDirectory]::Remove($collisionPath, $collision, $collisionIdentity)",
                          "$collision.Dispose()", "$installReturnCode -ne 1603", "Get-HostedRollbackLogEncoding -Path",
                          "Get-HostedRollbackFileIdentity -MsiPath $msiPath", "Get-HostedRollbackCollisionProof -Path",
                          "collisionScheduled={0};collisionFileCopy={1};collisionError={2};collisionFailure={3}",
                          "rollbackExecution={5};errorKind={6};errorCode={7}",
                          "-not $proof.RollbackExecution", "-not $proof.Scheduled", "-not $proof.FileCopy", "-not $proof.Error",
                          "$proof.Failure -notin @('InstallFiles','InstallFinalize')",
                          "rollbackSeen=YES", "firstFailureAction=(?:InstallFiles|InstallFinalize)",
                          "$script:rollbackProof.RollbackVerified = $true", "Assert-GuardedProductAbsent",
                          "Assert-InstalledPayloadMatchesMsi", "Assert-SyntheticLearningSnapshotPreserved")
        self.assertNotIn("$lockedFileError", proof)
        self.assertIn("$script:rollbackProof.RestoreCompleted", source)

    def test_fresh_msi_conditions_and_version_boundaries(self):
        # OpenAI-Codex_GateTestsBG: Check the actual MSI contract before refusal fixtures.
        source = self.installed
        contract = source[source.index("function Assert-FreshOnlyMsiContract"):
                          source.index("function Save-FreshRefusalDiagnostic")]
        self.assert_order(contract, "OpenDatabase($Path, 0)", "Get-MsiPropertyMap",
                          "'Upgrade'", "'LaunchCondition'", "'InstallExecuteSequence'",
                          "$properties['ProductCode'] -cne $script:expectedProductCode",
                          "$properties['ProductVersion'] -cne $expectedVersion",
                          "$properties['SecureCustomProperties'] -cne 'SPOLDER;SPNEWER'",
                          "$upgrade.Count -ne 2", "$_.ActionProperty -ceq 'SPOLDER'",
                          "$null -eq $_.VersionMin", "$_.VersionMax -ceq $expectedVersion",
                          "$_.Attributes -ceq '2'", "$null -eq $_.Remove",
                          "$_.ActionProperty -ceq 'SPNEWER'", "$_.VersionMin -ceq $expectedVersion",
                          "$null -eq $_.VersionMax", "$_.Attributes -ceq '258'", "$null -eq $_.Remove",
                          "$conditions.Count -ne 3",
                          "VersionNT64 AND (Installed OR SPWINDOWSBUILD >= 10240)",
                          "ShadowPlayer Snapshot v1.1.1 requires 64-bit Windows 10 or later. Removal of an existing installation remains available.",
                          "Installed OR (NOT SPOLDER AND NOT SPNEWER)",
                          "This fresh-only package cannot change another ShadowPlayer installation. Use the verified upgrade package.",
                          "Installed OR (NOT DISABLEROLLBACK AND NOT RollbackDisabled)",
                          "Windows Installer rollback must be enabled before installing or upgrading ShadowPlayer.",
                          "$_.Action -ceq 'RemoveExistingProducts'", "throw 'The supplied MSI is not the fresh-only artifact.'")
        self.assertIn("$expectedVersion = '1.1.1'", source)
        versions = "@('1.0.0','1.0.9','1.1.0','1.1.1','1.1.2')"
        fixture = source[source.index("function New-SyntheticRelatedMsi"):source.index("function Assert-FreshOnlyMsiContract")]
        self.assertIn("$Version -cnotin " + versions, fixture)
        refusal = source[source.index("function Test-FreshOnlyRelatedProductRefusal"):]
        self.assert_order(refusal, "Assert-FreshOnlyMsiContract -Path $MsiPath",
                          "foreach ($version in " + versions + ")", "New-SyntheticRelatedMsi -Directory $directory -Version $version",
                          "Assert-SyntheticRelatedIdentity -Fixture $fixture", "$phase = 'candidate refusal'",
                          "if ($Kind -ceq 'msi')", "$code -ne 1603", "LaunchConditions",
                          "--ci-silent", "$code -ne 0x535001", "$phase = 'post-refusal preservation'",
                          "Assert-SyntheticRelatedIdentity -Fixture $fixture", "finally {",
                          "Assert-SyntheticRelatedIdentity -Fixture $fixture", "'/x'",
                          "Get-ProductState -ProductCode $fixture.Product", "SingleRelatedProduct()")

    def test_fresh_setup_refuses_noncurrent_before_staging(self):
        # OpenAI-Codex_GateTestsBH: Only a uniquely registered installed product gets the fresh refusal.
        fresh = self.setup_mode(msi_preflight=False, fresh_only=True)
        select = fresh[fresh.index("private static RecoveryMsi SelectRecoveryMsi()"):
                       fresh.index("private static void VerifyInstalledProduct(")]
        self.assert_order(select, "MsiEnumRelatedProductsW(UpgradeCode, 0, 0",
                          "CheckResult(first)", "if (first == MsiErrorNoMoreItems)",
                          "VerifyUninstallRegistrations(null)", "return null;",
                          "MsiEnumRelatedProductsW(UpgradeCode, 0, 1", "CheckResult(second)",
                          "first != MsiErrorSuccess || second != MsiErrorNoMoreItems",
                          "registeredProduct = productCode.ToString()",
                          "if (!string.Equals(registeredProduct, CurrentProductCode, StringComparison.OrdinalIgnoreCase))",
                          'Guid.TryParseExact(registeredProduct, "B", out relatedProduct)',
                          "relatedProduct == Guid.Empty", 'ReadInstalledProductProperty(registeredProduct, "State")',
                          '"5", StringComparison.Ordinal', "throw new InvalidOperationException(RelatedProductFailureMessage)",
                          "throw new FreshOnlyRelatedProductException()", "VerifyUninstallRegistrations(registeredProduct)",
                          "VerifyInstalledProduct(CurrentProductCode, CurrentPackageCode, CurrentProductVersion")
        refusal = select[select.index("if (!string.Equals(registeredProduct, CurrentProductCode"):
                         select.index("VerifyUninstallRegistrations(registeredProduct)")]
        self.assertNotIn("VerifyInstalledProduct", refusal)
        self.assertNotIn("VerifyLegacyExecutable", refusal)
        self.assertNotIn("CreateUniqueDirectory", refusal)
        self.assert_order(fresh, "RecoveryMsi legacy = SelectRecoveryMsi()",
                          'CreateUniqueDirectory(Path.GetTempPath(), "ShadowPlayerSetup-")',
                          "ExtractAndVerifyEmbeddedMsi(setupPath, msiPath)")
        full = self.setup_mode(msi_preflight=False, fresh_only=False)
        full_select = full[full.index("private static RecoveryMsi SelectRecoveryMsi()"):
                           full.index("private static void VerifyInstalledProduct(")]
        self.assert_order(full_select, "VerifyUninstallRegistrations(registeredProduct)",
                          "VerifyInstalledProduct(CurrentProductCode, CurrentPackageCode, CurrentProductVersion",
                          "RecoveryMsi legacy = null", "Legacy100.ProductCode", "Legacy101.ProductCode",
                          "Legacy110.ProductCode", "if (legacy == null)", "VerifyInstalledProduct(legacy.ProductCode",
                          "VerifyLegacyExecutable(legacy)", "ReadSourceListPackageName(legacy.ProductCode)")
        self.assertNotIn("FreshOnlyRelatedProductException", full_select)

    def test_standard_profile_fixed_codes_match_all_consumers(self):
        # OpenAI-Codex_GateTestsBH: Preserve exact fixed codes, including numeric install results.
        child = (ROOT / "tests/windows/Test-StandardProfile.ps1").read_text(encoding="utf-8-sig")
        parent = (ROOT / "tests/windows/Invoke-StandardProfileTest.ps1").read_text(encoding="utf-8-sig")
        stage_lines = [line for line in child.splitlines() if "$failedStage -cnotin @(" in line]
        parent_lines = [line for line in parent.splitlines() if "STANDARD_PROFILE_FAIL (" in line]
        workflow_lines = [line for line in self.workflow.splitlines()
                          if "STANDARD_PROFILE_FAIL" in line and "child_" in line]
        self.assertEqual(len(stage_lines), 1)
        self.assertEqual(len(parent_lines), 1)
        self.assertEqual(len(workflow_lines), 1)
        stage_match = re.fullmatch(
            r"\s*if \(\$failedStage -cnotin @\((?P<codes>'[a-z0-9_]+'(?:,\s*'[a-z0-9_]+')*)\)\)"
            r" \{ \$failedStage = '(?P<fallback>[a-z0-9_]+)' \}\s*", stage_lines[0],
        )
        self.assertIsNotNone(stage_match)
        self.assertEqual(stage_match.group("fallback"), "internal")
        stages = re.findall(r"'([a-z0-9_]+)'", stage_match.group("codes"))
        self.assertEqual(len(stages), len(set(stages)))
        self.assertEqual(stages.count("internal"), 1)
        self.assertTrue({"paths_temp_owner", "paths_temp_acl", "paths_temp_create",
                         "paths_temp_env", "paths_temp_verify"} <= set(stages))
        actions = [
            ("ShadowPlayerPreflight", "install_preflight"), ("LaunchConditions", "install_conditions"),
            ("InstallValidate", "install_validate"), ("InstallInitialize", "install_initialize"),
            ("ProcessComponents", "install_components"), ("InstallFiles", "install_files"),
            ("WriteRegistryValues", "install_registry"), ("CreateShortcuts", "install_shortcuts"),
            ("RegisterProduct", "install_register"), ("PublishProduct", "install_publish"),
            ("InstallFinalize", "install_finalize"), ("RemoveExistingProducts", "install_remove"),
        ]
        self.assertEqual([stage for stage in stages if stage.startswith("install_")], [
            "install_hash", "install_launch", "install_exit", "install_timeout", "install_1603",
            "install_1619", "install_1625", "install_policy_disable_msi", "install_policy_user", "install_policy_srp", "install_other",
        ] + [stage for _, stage in actions] + ["install_product", "install_path"])
        child_match = re.search(r"STANDARD_PROFILE_FAIL \(([^)]*)\)", parent_lines[0])
        workflow_child_match = re.search(r"child_\(\?:([^)]*)\)", workflow_lines[0])
        workflow_parent_match = re.search(r"parent_\(\?:([^)]*)\)", workflow_lines[0])
        self.assertIsNotNone(child_match)
        self.assertIsNotNone(workflow_child_match)
        self.assertIsNotNone(workflow_parent_match)
        self.assertEqual(stages, child_match.group(1).split("|"))
        self.assertEqual(stages, workflow_child_match.group(1).split("|"))
        parent_codes = workflow_parent_match.group(1).split("|")
        actual_parent = list(dict.fromkeys(re.findall(r"\$(?:phase|failure) = '(parent_[a-z0-9_]+)'", parent)))
        self.assertEqual(len(parent_codes), len(set(parent_codes)))
        self.assertEqual(["parent_" + code for code in parent_codes], actual_parent)
        self.assert_order(child, "function New-AccountPrivateTemp", "$script:stage = 'paths_temp_owner'",
                          "$script:stage = 'paths_temp_acl'", "$script:stage = 'paths_temp_create'",
                          "CreatePrivateDirectory($temp", "$script:stage = 'paths_temp_acl'",
                          "Assert-PrivateDirectory $resolved $Sid")
        self.assert_order(child, "$script:stage = 'paths_profile'", "$script:stage = 'paths_temp'",
                          "$script:stage = 'paths_temp_env'", "$script:stage = 'paths_temp_verify'",
                          "$script:stage = 'paths_stage'")
        self.assert_order(parent, "$phase = 'parent_child'", "$phase = 'parent_protocol'",
                          "$phase = 'child_' + $Matches[1]", "$phase = 'parent_recheck'")
        install = child[child.index("function Invoke-Msi"):child.index("function Assert-Related")]
        self.assert_order(install, "if ($Installing)", "$script:stage = 'install_launch'",
                          "Assert-PlainPath $script:msiexec", "Assert-PrivateDirectory $script:privateTemp $ExpectedSid",
                          "if ($Installing)", "$script:stage = 'install_hash'", "Assert-StagedPackage",
                          "$packageLock = [IO.File]::Open($script:packageMsi", "HashData($packageLock)",
                          "'install-diagnostic.log'", "$script:stage = 'install_launch'", "$proc.Start()",
                          "$script:stage = 'install_exit'", "$proc.WaitForExit", "$script:stage = 'install_timeout'",
                          "switch ($proc.ExitCode)", "$script:stage = 'install_1603'",
                          "Assert-PrivateDirectory $script:privateTemp $ExpectedSid", "Read-FixedMsiFailureAction $logPath",
                          "switch -CaseSensitive ($action)")
        mapping = install[install.index("switch -CaseSensitive ($action)"):install.index("1619 {")]
        pairs = re.findall(r"'([A-Za-z]+)' \{ \$script:stage = '(install_[a-z0-9_]+)' \}", mapping)
        self.assertEqual(pairs, actions)
        self.assertIn("catch { $script:stage = 'install_1603' }", mapping)
        self.assertNotIn("default", mapping)
        # OpenAI-Codex_GateTestsBI: Check the 1625 fallback before the policy diagnosis.
        self.assert_order(install, "1619 { $script:stage = 'install_1619' }",
                          "1625 {", "$script:stage = 'install_1625'", "default { $script:stage = 'install_other' }",
                          "$proc.ExitCode -in @(0, 3010)", "$packageLock.Dispose()", "$proc.Dispose()")
        main = child[child.index("$fixtureRoot = Join-Path $userProfile"):]
        self.assert_order(main, "$script:stage = 'install_product'", "Assert-Product $false",
                          "$script:stage = 'install_path'", "$script:stage = 'install_hash'",
                          "(Get-FileDigest $msi) -ceq $MsiSha256", "Invoke-Msi -Arguments @('/i', $msi",
                          "$script:stage = 'install_product'", "Assert-ProductRegistration $true",
                          "$script:stage = 'install_path'", "Assert-InstalledEngine")
        self.assert_order(child, "function Assert-InstalledEngine", "Resolve-VerifiedLocalPath $script:enginePath",
                          "[string]::Equals($resolved, $script:enginePath", "(Get-FileDigest $resolved) -ceq $EngineSha256",
                          "function Assert-Product", "Assert-InstalledEngine")
        diagnostic = child[child.index("function Read-PrivateMsiLog"):child.index("function Invoke-Msi")]
        self.assert_order(diagnostic, "Assert-PlainPath $Path", "16777216", "$stream.Read",
                          "$stream.Dispose()", "Unicode.GetString", "BigEndianUnicode.GetString",
                          "ASCII.GetString", "return $lineText", "function Read-FixedMsiFailureAction",
                           "ShadowPlayerPreflight|LaunchConditions", "Return value 3", "return $null",
                           "function Read-FixedMsiFailurePolicy", "Read-PrivateMsiLog $Path",
                           "$reasons.Count -eq 1", "return 'install_1625'")
        self.assertNotIn("[Console]", diagnostic)
        policy_reader = child[child.index("function Read-FixedMsiFailurePolicy"):child.index("function Invoke-Msi")]
        self.assert_order(policy_reader, "Read-PrivateMsiLog $Path", "$reasons.Add('install_policy_disable_msi')",
                          "$reasons.Add('install_policy_user')", "$reasons.Add('install_policy_srp')",
                          "if (-not $ambiguous -and $reasons.Count -eq 1)", "return 'install_1625'")
        self.assert_order(install, "1625 {", "$script:stage = 'install_1625'",
                          "Read-FixedMsiFailurePolicy $logPath", "catch { $script:stage = 'install_1625' }")
        self.assertIn("STANDARD_PROFILE_OK cancel=1 stale=1 reset=1 preserved=1 reopened=1 removed=1", child)
        self.assertIn("STANDARD_PROFILE_OK cancel=1 stale=1 reset=1 preserved=1 reopened=1 removed=1", parent)
        self.assertIn("STANDARD_PROFILE_OK cancel=1 stale=1 reset=1 preserved=1 reopened=1 removed=1", self.workflow)

    def test_original_msi_pins_agree_across_boundaries(self):
        for number, (version, name, size, digest) in PUBLISHED_MSI_PINS.items():
            with self.subTest(version=version):
                self.assertIn(f"LEGACY_{number}_MSI_SHA256: '{digest}'", self.workflow)
                self.assertIn(f"LEGACY_{number}_MSI_BYTES: '{size}'", self.workflow)
                pin_start = self.pins.index(f"Version = '{version}'")
                pin_end = self.pins.index("\n    }", pin_start)
                pin = self.pins[pin_start:pin_end]
                for value in (name, str(size), digest):
                    self.assertIn(value, pin)
                baseline_start = self.installed.index(f"'{version}' = @{{")
                baseline_end = self.installed.index("\n    }", baseline_start)
                baseline = self.installed[baseline_start:baseline_end]
                for value in (name, str(size), digest):
                    self.assertIn(value, baseline)
                setup_size, setup_digest = SETUP_PINS[number]
                self.assertIn(f"LEGACY_{number}_SETUP_BYTES: '{setup_size}'", self.workflow)
                self.assertIn(f"LEGACY_{number}_SETUP_SHA256: '{setup_digest}'", self.workflow)
                self.assertIn(str(setup_size), baseline)
                self.assertIn(setup_digest, baseline)

    def test_baseline_modes_keep_setup_acceptance_separate(self):
        baseline = self.step("Verify both published Windows upgrade baselines")
        for guard in (
            "$release.id", "$release.tag_name", "$release.name",
            "$release.draft", "$release.prerelease", "$sums[0].digest",
            "$assets.Count -eq 1", "$assets.Count -ne 3", "$asset.id", "$asset.size", "$asset.digest",
            "$asset.browser_download_url", "$v100 -cne $v101",
        ):
            self.assertIn(guard, baseline)
        scenarios = re.findall(r"\$scenarios = '([^']+)'", baseline)
        self.assertEqual(len(scenarios), 2)
        self.assertEqual(json.loads(scenarios[0]), [
            "fresh", "upgrade", "snapshot-upgrade",
            "missing-source-upgrade", "snapshot-missing-source-upgrade",
        ])
        self.assertEqual(json.loads(scenarios[1]), [
            "fresh", "upgrade", "setup-upgrade",
            "snapshot-upgrade", "snapshot-setup-upgrade",
        ])
        self.assert_order(baseline, "if ($v100 -ceq 'archive')",
                          "$scenarios =", "ORIGINAL_SETUP_ACCEPTANCE_BLOCKED",
                          "elseif ($v100 -ceq 'published')", "$scenarios =")
        self.assertIn("throw", baseline[baseline.index("elseif ($v100 -ceq 'published')"):])

    def test_only_verified_msi_seed_is_retained(self):
        upload = self.step("Retain the verified MSI seed once")
        self.assertIn("steps.baseline_mode.outputs.mode == 'archive'", upload)
        self.assertIn("steps.recovery_select.outputs.source_kind == 'seed'", upload)
        self.assertIn("actions/upload-artifact@", upload)
        self.assertIn("retention-days: 90", upload)
        self.assertIn("if-no-files-found: error", upload)
        paths = re.findall(r"(?m)^            (.+)$", upload)
        self.assertEqual(paths, [
            "${{ steps.recovery_prepare.outputs.previous_msi_path }}",
            "${{ steps.recovery_prepare.outputs.previous_snapshot_msi_path }}",
        ])
        identity = self.step("Resolve the reusable MSI archive identity")
        self.assert_order(identity, "'seed'", "$env:GITHUB_RUN_ID", "$env:UPLOADED_ID",
                          "'archive'", "$env:SOURCE_RUN", "$env:SOURCE_ARTIFACT",
                          "throw", "$env:GITHUB_OUTPUT")
        download = self.step("Download the exact reusable MSI archive")
        self.assertIn("artifact-ids: ${{ needs.build.outputs.msi_archive_id }}", download)
        self.assertIn("run-id: ${{ needs.build.outputs.msi_archive_run }}", download)
        self.assertNotIn("pattern:", download)
        select = self.step("Select the bounded MSI recovery source")
        prepare = self.step("Prepare the two verified original MSI files")
        self.assertIn("recover_upgrade_msi.py select", select)
        self.assertIn("recover_upgrade_msi.py prepare", prepare)
        self.assertIn("RECOVERY_INPUT_DIR", prepare)
        self.assertIn("RECOVERY_OUTPUT_DIR", prepare)
        for name in ("Upload only the validated candidate files",
                     "Upload only the validated fresh-only installers"):
            self.assertIn("retention-days: 3", self.step(name))
        self.assertRegex(self.workflow, r"(?m)^permissions: \{\}$")
        self.assertNotRegex(self.workflow, r"(?m)^\s+[\w-]+:\s*write\s*$")
        self.assertNotRegex(self.workflow, r"(?m)^\s*permissions:\s*write-all\b")

    def test_archive_checks_both_files_before_selecting(self):
        archive = self.step("Verify both original MSI files and select the requested version")
        for number, (_, name, _, _) in MSI_PINS.items():
            self.assertIn(name, archive)
            self.assertIn(f"$env:LEGACY_{number}_MSI_SHA256", archive)
            self.assertIn(f"$env:LEGACY_{number}_MSI_BYTES", archive)
        self.assert_order(archive, "$files.Count -ne 2", "foreach ($pin in $pins)",
                          "ReparsePoint", "$matchingAssets[0].Length -ne $pin.Bytes",
                          "Get-FileHash", "$selected = $pins[0].Name",
                          "$selected = $pins[1].Name", "previous_msi_path=")
        self.assertIn("'upgrade', 'missing-source-upgrade'", archive)
        self.assertIn("'snapshot-upgrade', 'snapshot-missing-source-upgrade'", archive)

    def test_published_setup_and_installer_arguments_remain_required(self):
        published = self.step("Download and verify the published installers for the selected upgrade")
        for number in MSI_PINS:
            self.assertIn(f"$env:LEGACY_{number}_SETUP_SHA256", published)
        self.assert_order(published, "'setup-upgrade', 'snapshot-setup-upgrade'",
                          "Save-PinnedAsset @setupPin", "previous_setup_path=")
        invocation = self.step("Test the selected installer in this disposable hosted runner")
        self.assert_order(invocation, "$env:CANDIDATE_SCENARIO -cne 'fresh'",
                          "'-PreviousMsiPath'", "'setup-upgrade', 'snapshot-setup-upgrade'",
                          "'-PreviousSetupPath'", "Test-InstalledCandidate.ps1")
        for guard in (
            "$isMissingSourceScenario", "Assert-HostedCandidateTestEnvironment",
            "$env:GITHUB_JOB -cne 'installed-candidate'",
            "$env:CANDIDATE_SCENARIO -cne $Scenario",
            "$env:UPGRADE_BASELINE_MODE -cne 'archive'",
            "Get-VerifiedBaselineArtifactPath -Path $PreviousMsiPath",
            "-ExpectedSha256 $baseline.MsiSha256",
            "Get-VerifiedBaselineArtifactPath -Path $PreviousSetupPath",
            "-ExpectedSha256 $baseline.SetupSha256",
            "$PSBoundParameters.ContainsKey('PreviousMsiPath')",
            "$PSBoundParameters.ContainsKey('PreviousSetupPath')",
        ):
            self.assertIn(guard, self.installed)

    def test_missing_source_is_test_owned_and_data_is_preserved(self):
        start = self.installed.index("$isSetupUpgradeScenario =")
        main = self.installed[start:]
        self.assert_order(main, "New-MissingSourceBaselineCopy",
                          "$baselineInstallPath = $missingSourceCopy.Path",
                          "Assert-ProductInstallerSource -ProductCode $baseline.ProductCode",
                          "Move-MissingSourceBaselineCopy",
                          "Test-Path -LiteralPath $missingSourceCopy.Path",
                          "$currentStep = 'artifact install'")
        copy_start = self.installed.index("function New-MissingSourceBaselineCopy")
        move_start = self.installed.index("function Move-MissingSourceBaselineCopy")
        copy = self.installed[copy_start:move_start]
        self.assert_order(copy, "Assert-InstallerSourcePackage", "New-IsolatedBaselineDirectory",
                          "[IO.FileMode]::CreateNew", "CopyTo", "Assert-InstallerSourcePackage")
        move = self.installed[move_start:self.installed.index("\nfunction ", move_start + 1)]
        self.assert_order(move, "Get-CanonicalPath", "Assert-NoReparseAncestors",
                          "[IO.File]::Move", "Test-Path -LiteralPath $source",
                          "Assert-InstallerSourcePackage")
        self.assertIn("$selfCheck.Arguments = '--self-check'", main)
        self.assertIn("$selfCheckExitCode -ne 0", main)
        self.assertGreaterEqual(main.count("Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles"), 3)
        self.assert_order(main, "pinned baseline input and archived copy preservation",
                          "Assert-InstallerSourcePackage -SourceDirectory $missingSourceArchive")
        self.assertIn("Test-FreshOnlyRelatedProductRefusal", main)

    def test_110_scenarios_require_explicit_baseline_and_rollback_is_exe_only(self):
        matrix = re.findall(
            r"(?m)^\s+- \{ kind: (msi|exe), scenario: (v110-[a-z-]+) \}\s*$", self.workflow,
        )
        self.assertCountEqual(matrix, [
            ("msi", "v110-upgrade"), ("exe", "v110-upgrade"),
            ("msi", "v110-setup-upgrade"), ("exe", "v110-setup-upgrade"),
            ("msi", "v110-missing-source-upgrade"), ("exe", "v110-missing-source-upgrade"),
            ("exe", "v110-rollback"),
        ])
        for _, scenario in matrix:
            with self.subTest(scenario=scenario):
                self.assertIn(scenario, self.installed)
        self.assertIn("($env:CANDIDATE_SCENARIO -ceq 'v110-rollback' -and $env:CANDIDATE_KIND -cne 'exe')", self.workflow)
        self.assertIn("($isRollbackScenario -and $Kind -cne 'exe')", self.installed)
        self.assertIn("PreviousMsiPath", self.installed)
        self.assertIn("PreviousSetupPath", self.installed)
        self.assertIn("LEGACY110", self.installed)
        self.assertIn("{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}", self.installed)
        self.assertIn("{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}", self.installed)
        baseline = self.step("Download pinned Snapshot 1.1.0 test baseline")
        self.assertIn("startsWith(matrix.scenario, 'v110-')", baseline)
        for kind in ("MSI", "SETUP"):
            self.assertIn(f"$env:LEGACY_110_{kind}_SHA256", baseline)
            self.assertIn(f"$env:LEGACY_110_{kind}_BYTES", baseline)
        self.assertIn("'-PreviousMsiPath'", self.step("Test the selected installer in this disposable hosted runner"))
        for evidence in (
            "Assert-InstalledPayloadMatchesMsi", "$proof.Error", "rollbackSeen=YES",
            "$restoredCache -cne $cachePath", "Assert-SyntheticLearningSnapshotPreserved",
            "SHADOWPLAYER_V110_ROLLBACK_OK kind=exe",
        ):
            self.assertIn(evidence, self.installed)
        self.assertIn("Test-UnknownRelatedUpgradeRefusal", self.installed)

    def test_installed_native_desktop_is_verified_without_tk_children(self):
        self.assertIn("ShadowPlayerEngine.exe", self.installed)
        self.assertIn("ShadowPlayer Engine", self.installed)
        self.assertIn("Test-InstalledNativeDesktop -ExecutablePath $guiPath", self.installed)
        self.assertIn("verify_native_desktop.py", self.installed)
        self.assertIn("NATIVE_DESKTOP_OK", self.installed)
        self.assertIn("NativeClientProof]::Capture", self.installed)
        self.assertIn("Confirm-InstalledClientResize", self.installed)
        self.assertIn("PW_CLIENTONLY", self.installed)
        self.assertNotIn("::HasMappedTkContent(", self.installed)
        self.assertIn("Set-InstalledFixtureOwner", self.installed)
        self.assertIn("SetSecurityInfo", self.installed)
        self.assertIn("Test-InstalledUnknownProfileRefusal", self.installed)
        self.assertIn("99.0.0", self.installed)
        self.assertIn("Unknown synthetic profile data changed", self.installed)
        self.assertIn("Fixture owner did not match the current token", self.installed)
        self.assertIn("ShadowPlayerEngine.exe", self.validation)
        self.assertIn("shadowplayer-native-notices.txt", self.pins)
        self.assertIn("33554432", self.pins)

    def test_upgraded_profiles_remain_read_only_in_isolation(self):
        # OpenAI-Codex_UpgradeWindowsAQ: keep the hosted upgrade and refusal gates together.
        start = self.installed.index("    if ($Scenario -ceq 'fresh' -or $Scenario -cin")
        block = self.installed[start:self.installed.index("catch {", start)]
        for evidence in (
            "'v110-upgrade','v110-setup-upgrade'", "Assert-HostedCandidateTestEnvironment",
            "$env:GITHUB_JOB -cne 'installed-candidate'", "-not $installedByThisTest",
            "(Get-ProductState -ProductCode $baseline.ProductCode) -ne -1",
            "'ShadowPlayerEngine.exe'", "ExpectedSha256 = $installedEnginePayload[0].Sha256",
            "-WithoutReceipt", "-UnknownSchema", "-KnownReceipt",
            "Assert-SyntheticLearningSnapshotPreserved",
        ):
            self.assertIn(evidence, block)
        refusal = self.installed[self.installed.index("function Test-InstalledUnknownProfileRefusal"):
                                 self.installed.index("function Test-InstalledReturningHome")]
        for evidence in (
            "if (-not $WithoutReceipt)", "2026-12-13-r1", "shadowplayer-upgrade-reset/99",
            '"version":"99.0.0"', "$KnownReceipt -or $WithoutReceipt",
            "Synthetic profile access was not refused.", "[IO.FileMode]::CreateNew",
            "Read-PracticeProtocolLine", "WaitForExit(15000)",
            "(Get-Sha256Hex -Path $EnginePath) -cne $ExpectedSha256",
        ):
            self.assertIn(evidence, refusal)
        # OpenAI-Codex_RegistrationTestAW: Check fixture preservation at its own boundary.
        helper = self.installed[self.installed.index("function Assert-InstalledProfileFixtures"):
                                self.installed.index("function Test-InstalledUnknownProfileRefusal")]
        for evidence in (
            "Assert-NoReparseAncestors -Path $IsolatedProfile.AppState",
            "Get-ChildItem -LiteralPath $IsolatedProfile.AppState -Force",
            ".Count -ne $Fixtures.Count", "foreach ($fixture in $Fixtures)",
            "Assert-NoReparseAncestors -Path $fixture.Path",
            "(Get-Sha256Hex -Path $fixture.Path) -cne $fixture.Sha256",
            "Unknown synthetic profile contents changed.", "Unknown synthetic profile data changed.",
        ):
            self.assertIn(evidence, helper)
        check = "Assert-InstalledProfileFixtures -IsolatedProfile $isolatedProfile -Fixtures $fixtures"
        requests = refusal[refusal.index("foreach ($request in $requests)"):
                           refusal.index("$script:profileCheckStage = 'stdin-close'")]
        self.assert_order(requests, "Write-PracticeProtocolMessage", "Read-PracticeProtocolLine",
                          check, "ConvertFrom-Json", "Synthetic profile access was not refused.")
        self.assertEqual(refusal.count(check), 2)
        cleanup = refusal[refusal.index("    finally {", refusal.index("    catch {", refusal.index("foreach ($request in $requests)"))):
                          refusal.index("    $script:profileCheckStage = 'complete'")]
        self.assert_order(cleanup, "$process.Dispose()", check, "$script:profileCheckCleanupFailed = $true",
                          "if ($null -eq $profileFailure)", "$failedStage = 'cleanup'", "throw $profileFailure")
        start = self.installed.index("if ($failureStage -cin @('installed isolated read-only profile precheck'")
        report = self.installed[start:self.installed.index("if ($failureStage -ceq 'installed returning-visitor", start)]
        self.assertIn("$script:profileCheckId -is [int] -and $script:profileCheckId -ge 0 -and $script:profileCheckId -le 8", report)
        self.assertIn("$failure += \" Profile stage=$script:profileCheckStage id=$script:profileCheckId.\"", report)
        self.assertIn("if ($script:profileCheckCleanupFailed -eq $true)", report)
        self.assertNotRegex(report, r"\$_|\.Exception|\.Message|\.Path|ReadAllText")

    def test_profile_check_is_outside_fresh_only_branch(self):
        # OpenAI-Codex_UpgradeWindowsAQ: the common check must follow the closed fresh branch.
        fresh_end = (
            "        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles\n"
            "    }\n"
            "    # OpenAI-Codex_UpgradeWindowsAQ: run for both fresh and successful upgrades.\n"
            "    if ($Scenario -ceq 'fresh' -or $Scenario -cin @('v110-upgrade','v110-setup-upgrade')) {"
        )
        self.assertIn(fresh_end, self.installed)
        # Strip PowerShell strings and comments before checking the enclosing block.
        metrics = self.installed.index("    if ($Scenario -ceq 'fresh') {" + chr(10) + "        try {")
        common = self.installed.index("    if ($Scenario -ceq 'fresh' -or $Scenario -cin", metrics)
        prefix = self.installed[metrics:common]
        syntax = re.sub(r"""'(?:''|[^'])*'|"(?:`.|[^"])*"|#[^\n]*""", "", prefix)
        depth = 0
        for char in syntax:
            depth += (char == "{") - (char == "}")
            self.assertGreaterEqual(depth, 0)
        self.assertEqual(depth, 0)
        start = self.installed.index(fresh_end)
        complete = self.installed.index("$profileCheckCompleted = $true", start)
        guard = self.installed.index("SHADOWPLAYER_ISOLATED_PROFILE_CHECK_FAILED", complete)
        success = self.installed.index("SHADOWPLAYER_ISOLATED_PROFILE_CHECK_OK", guard)
        self.assertLess(start, complete)
        self.assertLess(complete, guard)
        self.assertLess(guard, success)
        self.assert_order(self.installed[start:complete],
                          "Assert-HostedCandidateTestEnvironment",
                          "(Get-ProductState -ProductCode $baseline.ProductCode) -ne -1",
                          "$installedEnginePayload.Count -ne 1",
                          "Test-InstalledUnknownProfileRefusal @profileArgs -KnownReceipt",
                          "Test-InstalledUnknownProfileRefusal @profileArgs -WithoutReceipt",
                          "Test-InstalledUnknownProfileRefusal @profileArgs -UnknownSchema",
                          "Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles")
        self.assertIn("-and -not $profileCheckCompleted", self.installed[complete:guard])
        self.assertIn("$profileCheckCompleted = $false", self.installed[:start])

    def test_isolated_profile_uses_verified_read_only_contract(self):
        # OpenAI-Codex_WindowsTokenFix: both token types must use an isolated profile.
        for evidence in (
            "VerifyIsolatedToken", "SHGetFolderPathW", "GetTokenInformation",
            "processIdentity.User", "currentIdentity.User", "FixedLocalPath",
            "The synthetic profile is not isolated from local application data.",
            "-KnownReceipt", "profile_check", "profile_accept", "profile_preferences",
            "profile_updates", "profile_forget", "Synthetic profile access was not refused.",
            "The isolated read-only profile did not report the expected state.",
        ):
            self.assertIn(evidence, self.installed)
        self.assertNotIn("IsStandardToken()", self.installed)

    def test_isolated_profile_paths_and_leases_are_bound(self):
        # OpenAI-Codex_RegistrationTestsAX: Inspect only the isolated fixture functions.
        profile = self.installed[self.installed.index("function New-InstalledGuiProfile"):
                                 self.installed.index("function New-InstalledGuiStartInfo")]
        self.assert_order(profile, "Assert-NoReparseAncestors -Path $profileRoot",
                          "New-Item -ItemType Directory -Path $profileRoot",
                          "$security.SetAccessRuleProtection($true, $false)",
                          "Set-Acl -LiteralPath $profileRoot")
        self.assert_order(profile, "$defaultAppData = Join-Path $profileRoot 'AppData'",
                          "$defaultLocal = Join-Path $defaultAppData 'Local'",
                          "$defaultRoaming = Join-Path $defaultAppData 'Roaming'",
                          "OpenDirectoryLease", "DirectoryIdentity", "Sddl",
                          "Assert-InstalledDefaultProfileDirectories")
        self.assertIn("$localAppData = Join-Path $profileRoot 'LocalAppData'", profile)
        self.assertIn("$roamingAppData = Join-Path $profileRoot 'RoamingAppData'", profile)
        defaults = self.installed[self.installed.index("function Assert-InstalledDefaultProfileDirectories"):
                                  self.installed.index("function New-InstalledGuiProfile")]
        for evidence in (
            "$proofs.Count -ne 3", "Assert-NoReparseAncestors -Path $proof.Path",
            "$acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $sid",
            "$acl.Sddl -cne $proof.Sddl", "$rules.Count -ne 1",
            "$rules[0].IdentityReference.Value -cne $sid",
            "[Security.AccessControl.AccessControlType]::Allow",
            "[Security.AccessControl.FileSystemRights]::FullControl",
            "DirectoryIdentity($lease) -cne $proof.Identity", "$lease.Dispose()",
            "@(if ($proof.Path -ceq $IsolatedProfile.DefaultAppData) { 'Local'; 'Roaming' })",
            "Get-ChildItem -LiteralPath $proof.Path -Force",
            "$children.Count -ne $expected.Count", "$expected -cnotcontains $child.Name",
            "[IO.FileAttributes]::ReparsePoint",
        ):
            self.assertIn(evidence, defaults)
        start = self.installed[self.installed.index("function New-InstalledGuiStartInfo"):
                               self.installed.index("function New-InstalledGuiStartInfo") + 2500]
        self.assert_order(start, "$startInfo.Environment['USERPROFILE'] = $isolatedProfile.Root",
                          "$startInfo.Environment['APPDATA'] = $isolatedProfile.RoamingAppData",
                          "$startInfo.Environment['LOCALAPPDATA'] = $isolatedProfile.LocalAppData",
                          "VerifyIsolatedToken($startInfo.Environment['LOCALAPPDATA'])")

        prepared = self.installed[self.installed.index("function Assert-PreparedLegacyProfile"):
                                  self.installed.index("function Assert-InstalledProfileFixtures")]
        for evidence in (
            "Assert-HostedCandidateTestEnvironment", "'v110-upgrade','v110-setup-upgrade'",
            "$runnerRoot", "ShadowPlayer-UI-[0-9a-f]{32}", "Assert-InstalledDefaultProfileDirectories",
            "$Prepared.Records.Count -ne 10", "$allowed -cnotcontains $record.Path",
            "$acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $sid",
            "$acl.Sddl -cne $record.Sddl", "$acl.AreAccessRulesProtected",
            "DirectoryIdentity($check) -cne $record.Identity",
            "DirectoryIdentity($record.Lease) -cne $record.Identity",
            "$children.Count -ne $expectedChildren.Count", "$expectedChildren -cnotcontains $child.Name",
            "$proof.Identity -cne $record.Identity", "$proof.Sha256 -cne $record.Sha256",
            "$proof.Length -ne $record.Length", "Identity($record.Lease) -cne $record.Identity",
        ):
            self.assertIn(evidence, prepared)
        self.assert_order(prepared, "function New-PreparedLegacyProfile", "[IO.FileMode]::CreateNew",
                          "$leases.Add($lease)", "$records.Add", "Assert-PreparedLegacyProfile -Prepared $prepared")

    def test_profile_check_rejects_error_before_reading_result(self):
        # OpenAI-Codex_RegistrationTestsAX: Error envelopes never supply a profile result.
        refusal = self.installed[self.installed.index("function Test-InstalledUnknownProfileRefusal"):
                                 self.installed.index("function Test-InstalledReturningHome")]
        loop = refusal[refusal.index("foreach ($request in $requests)"):
                       refusal.index("$script:profileCheckStage = 'stdin-close'")]
        self.assert_order(loop, "Write-PracticeProtocolMessage", "Read-PracticeProtocolLine",
                          "Assert-InstalledProfileFixtures", "ConvertFrom-Json",
                          "$reply -isnot [System.Collections.IDictionary]", "$reply.ok -isnot [bool]",
                          "$request.op -eq 'profile_check'", "if (-not $reply.ok)",
                          "$reply.error -isnot [string]", "$reply.error -cne 'delegate_error'",
                          "throw 'The isolated read-only profile was refused.'", "$view = $reply.result",
                          "$view.Count -ne 6", "$view.stamp -cnotmatch")
        check = loop[loop.index("$request.op -eq 'profile_check'"):
                     loop.index("elseif ($request.op -like 'profile_*')")]
        self.assertNotIn("$reply.result", check[:check.index("$view = $reply.result")])
        for key in ("reset", "accepted", "updates", "lang", "remember", "stamp"):
            self.assertIn("'" + key + "'", check)
        self.assertIn("$view.reset -isnot [bool]", check)
        self.assertIn("$view.accepted -isnot [bool]", check)
        self.assertIn("$view.updates -isnot [bool]", check)
        self.assertIn("$view.remember -isnot [bool]", check)
        self.assert_order(refusal, "$process.Dispose()", "Assert-InstalledProfileFixtures",
                          "$script:profileCheckCleanupFailed = $true", "throw $profileFailure")
        self.assertIn("foreach ($lease in $preparedLegacyProfile.Leases) { $lease.Dispose() }", self.installed)

    def test_profile_success_rechecks_default_directories(self):
        # OpenAI-Codex_RegistrationTestsAX: Revalidate after each successful GUI exit.
        for start, end, before, after in (
            ("function Test-InstalledFirstRunNotice", "function Test-InstalledNativeJourney",
             "Assert-NoFirstRunSettings -IsolatedProfile $isolatedProfile", "return $script:uiExitCode"),
            ("function Test-InstalledReturningHome", "function Test-HostedSetupSourceEvidence",
             "$process.Dispose()", "$script:installedHomeSample ="),
        ):
            section = self.installed[self.installed.index(start):self.installed.index(end)]
            check = "Assert-InstalledDefaultProfileDirectories -IsolatedProfile $isolatedProfile"
            self.assertEqual(section.count(check), 1)
            self.assert_order(section, before, check, after)

    def test_upgrade_requires_explicit_backup_consent(self):
        # OpenAI-Codex_SourceCode01: Silence is never an acknowledgement.
        for evidence in (
            'SPOLDER OR ((UILevel=5 OR UILevel=2) AND SPBACKUPACK="1")', "SPNEWER;SPBACKUPACK",
            "UILevel=5 AND NOT Installed AND SPOLDER", "BackupConsentDlg",
            "'CancelButton','CancelButton','CancelButton'",
            "'ContinueButton','[SPBACKUPACK]','1','1',1",
            "'ContinueButton','EndDialog','Return','1',2",
            "'CancelButton','EndDialog','Exit','1',1",
        ):
            self.assertIn(evidence, self.build)
        self.assert_order(self.build, "@('FindRelatedProducts',$null,60)",
                          "@('LaunchConditions',$null,100)",
                          "@('InstallInitialize',$null,1500)")
        self.assertIn('string.Equals(args[1], "--backup-confirmed", StringComparison.Ordinal)', self.setup)
        self.assertIn("legacy != null && silent && !backupConfirmed", self.setup)
        self.assertIn('if (backupConfirmed) { arguments += " SPBACKUPACK=1"; }', self.setup)
        self.assert_order(self.setup, "legacy != null && silent && !backupConfirmed",
                          'CreateUniqueDirectory(Path.GetTempPath(), "ShadowPlayerSetup-")')
        for evidence in (
            "unconfirmed upgrade refusal", "$consentCode -ne 1603", "$consentCode -ne 1602",
            "LaunchConditions", "$consentCacheHash", "$consentExecutableHash",
            "Assert-Registration -ProductCode $baseline.ProductCode",
            "Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles",
            "$candidateMsiArguments += 'SPBACKUPACK=1'",
            "$startInfo.ArgumentList.Add('--backup-confirmed')",
        ):
            self.assertIn(evidence, self.installed)

    def test_fresh_only_remains_explicit_and_full_mode_requires_all(self):
        self.assertIn("DefaultParameterSetName = 'Upgrade'", self.build)
        self.assertIn("ParameterSetName = 'Upgrade')][string]$PreviousMsiPath", self.build)
        self.assertIn("ParameterSetName = 'Upgrade')][string]$PreviousSnapshotMsiPath", self.build)
        self.assertIn("ParameterSetName = 'Upgrade')][string]$Previous110MsiPath", self.build)
        self.assertIn("ParameterSetName = 'Fresh')][switch]$FreshOnly", self.build)
        self.assertIn("if (-not $isFreshOnly) { $recoveryPins = @(Get-ShadowPlayerRecoveryMsiPins) }", self.build)
        self.assertIn("Assert-RecoveryMsiBytes", self.build)
        self.assertIn("if (-not $FreshOnly) { $recoveryPins = @(Get-ShadowPlayerRecoveryMsiPins) }", self.validation)
        fresh = self.step("Build and validate the independent fresh-only installers")
        self.assertIn("Build-WindowsCandidate.ps1", fresh)
        self.assertIn("Test-WindowsCandidatePackage.ps1", fresh)
        self.assertEqual(fresh.count("-FreshOnly"), 2)
        full = self.step("Build the onedir payload and validate its manifest")
        self.assertIn("-PreviousMsiPath", full)
        self.assertIn("-PreviousSnapshotMsiPath", full)
        self.assertIn("-Previous110MsiPath", full)
        self.assertNotIn("-FreshOnly", full)

    def test_legacy_executable_is_bound_to_verified_msi_tables(self):
        # OpenAI-Codex_BaselineIdentity: inspect the authored registry key path.
        for evidence in (
            "-Table 'File'", "-Table 'Component'", "-Table 'Registry'",
            "-Table 'Directory'", "-Table 'Media'", "'#ShadowPlayerPayload.cab'",
            "'file|ShadowPlayer.exe'", "'short-file|ShadowPlayer.exe'", "'component|ShadowPlayer.exe'",
            "'component-registry|ShadowPlayer.exe'", "'APPROOT'",
            "'Software\\KingsleyHK0323\\ShadowPlayer\\1.0.0\\Components'",
            "$component.KeyPath", "$key.Component_", "$key.Root", "$key.Name", "$key.Value",
            "$file.FileSize", "536870912", "Export-MsiStream",
            '("-F:" + $fileId)', "Get-Sha256Hex -Path $extracted[0].FullName",
        ):
            self.assertIn(evidence, self.build)
        self.assert_order(self.build, "Assert-RecoveryMsiBytes", "Get-RecoveryMsiPackageCode",
                          "Get-RecoveryExecutableIdentity -Installer", "$database = $installer.OpenDatabase")
        for destination in ("$preflightValues", "$launcherValues"):
            self.assertIn(f"Add-LegacyExecutableValues -Values {destination}", self.build)
        for version in ("100", "101", "110"):
            for field in ("COMPONENT", "MARKER", "BYTES", "SHA256"):
                self.assertEqual(self.setup.count(f'"@@LEGACY{version}_EXE_{field}@@"'), 1)

    def test_legacy_executable_check_is_read_only_and_precedes_removal(self):
        # The same pre-removal selection runs in Setup and the MSI preflight.
        check = self.setup[self.setup.index("private static void VerifyLegacyExecutable("):]
        check = check[:check.index("#endif")]
        for evidence in (
            "MsiQueryComponentStateW", "UserUnmanagedContext", "state != 3",
            "RegistryHive.CurrentUser", "RegistryView.Registry64", "RegistryValueKind.String",
            'as string, "1"', 'Path.Combine(local, "Programs", "ShadowPlayer", "ShadowPlayer.exe")',
            "EnsureNoReparseAncestors(executable)", "FileAttributes.ReparsePoint",
            "FileMode.Open, FileAccess.Read, FileShare.Read", "stream.Length != expectedLength",
            "HashStream(stream)", "LegacyExecutableFailureMessage",
        ):
            self.assertIn(evidence, check)
        self.assertNotIn("FileAccess.Write", check)
        self.assert_order(self.setup,
                          "VerifyInstalledProduct(legacy.ProductCode, legacy.PackageCode",
                          "VerifyLegacyExecutable(legacy)", "ReadSourceListPackageName(legacy.ProductCode)")
        self.assertIn("@('ShadowPlayerPreflight','NOT Installed',110)", self.build)
        self.assertIn("@('RemoveExistingProducts',$removePreviousCondition,1550)", self.build)

    def test_setup_failure_marker_is_fixed_and_silent_only(self):
        # OpenAI-Codex_SetupTestsAV: Inspect the diagnostic boundary without running Setup.
        start = self.setup.index("private static void WriteCheckFailure(")
        marker = self.setup[start:self.setup.index("#if FRESH_ONLY", start)]
        self.assertIn("if (silent && Console.IsErrorRedirected)", marker)
        self.assertEqual(self.setup.count("SP_SETUP_CHECK_V1:"), 1)
        self.assertRegex(marker, r'Console\.Error\.WriteLine\("SP_SETUP_CHECK_V1:\{0\}:\{1\}"')
        self.assertIn("checkPhase.ToString(System.Globalization.CultureInfo.InvariantCulture)", marker)
        self.assertIn("checkResult.ToString(System.Globalization.CultureInfo.InvariantCulture)", marker)
        self.assertNotRegex(marker, r"exception|\.Message|StackTrace|FileName|Path\.|ReadToEnd")
        catch = self.setup[self.setup.index("catch (Exception exception)"):]
        self.assert_order(catch, "WriteCheckFailure(silent)", "return SetupFailure;")
        self.assertIn("if (!silent)", self.setup[self.setup.index("private static void ShowMessage("):])

    def test_setup_check_capture_is_bounded_and_refusal_remains_strict(self):
        # OpenAI-Codex_SetupTestsAV: The diagnostic cannot authorize an upgrade.
        start = self.installed.index("public sealed class SetupCheckSink")
        sink = self.installed[start:self.installed.index("\n    }\n", start)]
        for evidence in (
            "new byte[96]", "count > data.Length - used", "overflow = true",
            "overflow || used == 0", "data[used - 1] != 10",
            '"SP_SETUP_CHECK_V1:"', "data[i] != (byte)prefix[i]",
            "uint.MaxValue", "data[start] != 48", "phase < 1 || phase > 99",
            "data[pos++] != 58", "pos != end", "Phase = (int)phase",
            "ResultCode = result", "VerifySynthetic()", "4294967296",
        ):
            self.assertIn(evidence, sink)
        self.assertNotRegex(sink, r"Console\.|WriteLine|\.Message|ReadToEnd")
        start = self.installed.index("function Get-InstallerReturnCode")
        helper = self.installed[start:self.installed.index("\nfunction ", start + 1)]
        self.assert_order(helper, "if ($CaptureSetupCheck)", "$Arguments.Count -ne 1",
                          "$Arguments[0] -cne '--ci-silent'", "Invalid setup check request.")
        self.assertIn("StandardError.BaseStream.CopyToAsync($setupSink)", helper)
        self.assertIn("StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)", helper)
        self.assert_order(helper, "$setupRead.Wait(5000)", "$setupSink.Complete()",
                          "Phase = $setupSink.Phase; Rc = $setupSink.ResultCode")
        self.assertNotIn("ReadToEnd", helper)
        self.assertEqual(self.installed.count("-CaptureSetupCheck"), 1)
        # OpenAI-Codex_Issue02_Correction01_SC03: Bound refusal checks to the consent loop.
        start = self.installed.index("$currentStep = 'unconfirmed upgrade refusal'")
        end = self.installed.index("\nfunction ", start)
        section = self.installed[start:end]
        loop_marker = "foreach ($consentKind in @('msi','exe'))"
        self.assertEqual(section.count(loop_marker), 1)
        loop = start + section.index(loop_marker)
        precheck = self.installed[start:loop]
        self.assert_order(precheck, "Assert-SetupCheckOnly -SetupPath $setupPath -ExpectedSha256 $SetupSha256 -ExpectedState legacy",
                          "Assert-Registration -ProductCode $baseline.ProductCode",
                          "Assert-GuardedProductAbsent -ProductCode $productCode",
                          "ProductInfo($baseline.ProductCode, 'PackageCode')", "$previousPackageCode",
                          "-Property 'InstallSource'", "-Property 'LocalPackage'",
                          "Get-Sha256Hex -Path $consentCache", "Get-Sha256Hex -Path $guiPath",
                          "Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles")
        refusal_end = self.installed.index("Assert-Registration -ProductCode $baseline.ProductCode", loop, end)
        refusal = self.installed[loop:refusal_end]
        self.assert_order(refusal, "$consentCode -ne 1603", "LaunchConditions",
                          "Get-InstallerReturnCode -Executable $setupPath",
                          "@('--ci-silent')", "-CaptureSetupCheck", "$consentCode -ne 1602")
        self.assertIn("Check = $script:consentSetupCheck", refusal)
        self.assertIn("throw 'Unconfirmed Setup upgrade did not return cancellation.'", refusal)

    def test_setup_refusal_preserves_identity_and_reports_only_numeric_check(self):
        # OpenAI-Codex_SetupTestsAV: Preserve preflight checks and bounded reporting.
        select = self.setup[self.setup.index("private static RecoveryMsi SelectRecoveryMsi()"):]
        self.assert_order(select, "MsiEnumRelatedProductsW(UpgradeCode",
                          "VerifyUninstallRegistrations(registeredProduct)",
                          "VerifyInstalledProduct(legacy.ProductCode, legacy.PackageCode",
                          "VerifyLegacyExecutable(legacy)", "ReadSourceListPackageName(legacy.ProductCode)")
        self.assert_order(self.setup, "RecoveryMsi legacy = SelectRecoveryMsi()",
                          "legacy != null && silent && !backupConfirmed", "return 1602;",
                          "CreateUniqueDirectory(Path.GetTempPath()")
        start = self.installed.index("if ($failureStage -ceq 'unconfirmed upgrade refusal' -and $null -ne $consentRefusalDiagnostic) {")
        report = self.installed[start:self.installed.index("if ($installReturnCode", start)]
        self.assertIn("$consentRefusalDiagnostic.Code.ToString($invariant)", report)
        self.assertIn("$consentRefusalDiagnostic.Check.Phase.ToString($invariant)", report)
        self.assertIn("$consentRefusalDiagnostic.Check.Rc.ToString($invariant)", report)
        self.assertNotRegex(report, r"\$_|\.Exception|\.Message|\.Path|ReadAllText")


    # OpenAI-Codex_RecoveryFixBB: Inspect all four compiler configurations.
    def setup_mode(self, *, msi_preflight, fresh_only):
        symbols = {"MSI_PREFLIGHT": msi_preflight, "FRESH_ONLY": fresh_only}
        active, stack, output = True, [], []
        for line in self.setup.splitlines():
            directive = re.fullmatch(r"\s*#(if|else|endif|elif)\b(.*)", line)
            if not directive:
                if active:
                    output.append(line)
                continue
            kind, expression = directive.group(1), directive.group(2).strip()
            if kind == "if":
                terms = expression.split("&&")
                values = []
                for term in terms:
                    term = term.strip()
                    negated = term.startswith("!")
                    name = term[1:] if negated else term
                    self.assertIn(name, symbols, expression)
                    values.append(not symbols[name] if negated else symbols[name])
                condition = all(values)
                stack.append((active, condition, False))
                active = active and condition
            elif kind == "else":
                self.assertEqual(expression, "")
                self.assertTrue(stack)
                parent, condition, seen_else = stack.pop()
                self.assertFalse(seen_else)
                stack.append((parent, condition, True))
                active = parent and not condition
            elif kind == "endif":
                self.assertEqual(expression, "")
                self.assertTrue(stack)
                active, _, _ = stack.pop()
            else:
                self.fail("Unsupported preprocessor branch: " + expression)
        self.assertFalse(stack)
        return "\n".join(output)

    def test_recovery_preflight_compiler_modes_and_consent(self):
        for msi_preflight in (False, True):
            for fresh_only in (False, True):
                with self.subTest(msi_preflight=msi_preflight, fresh_only=fresh_only):
                    source = self.setup_mode(msi_preflight=msi_preflight, fresh_only=fresh_only)
                    if fresh_only:
                        for name in ("Legacy100", "Legacy101", "Legacy110",
                                     "RestoreLegacyInstallerSourceIfNeeded", "OpenRegisteredLegacySource",
                                     "OpenRecoveryMsiResource", "ReadPinnedPreflightResource", "--backup-ack="):
                            self.assertNotIn(name, source)
                        if msi_preflight:
                            self.assertIn("args.Length != 0 || SelectRecoveryMsi() != null", source)
                        else:
                            self.assertIn("FreshOnlyRelatedProductException", source)
                    else:
                        for name in ("Legacy100", "Legacy101", "Legacy110",
                                     "RestoreLegacyInstallerSourceIfNeeded", "OpenRegisteredLegacySource",
                                     "OpenRecoveryMsiResource"):
                            self.assertIn(name, source)
                        if msi_preflight:
                            entry = source[source.index("internal static int RunMsiPreflight("):
                                           source.index("private static bool IsWindows10OrLater()")]
                            self.assert_order(entry, 'args.Length != 1',
                                              'args[0] != "--backup-ack="',
                                              'args[0] != "--backup-ack=1"',
                                              "SelectRecoveryMsi()", "if (legacy != null)",
                                              'if (args[0] != "--backup-ack=1") { return 1; }',
                                              "RestoreLegacyInstallerSourceIfNeeded(legacy, null)")
                            self.assertIn("return 0;", entry)
                            self.assertIn("Assembly.GetExecutingAssembly().GetManifestResourceStream(legacy.ResourceName)", source)
                            self.assertNotIn("ReadPinnedPreflightResource", source)
                        else:
                            self.assertIn("return ReadPinnedPreflightResource(legacy, currentMsiPath);", source)
                            self.assertNotIn("GetManifestResourceStream(legacy.ResourceName)", source)
        self.assert_order(self.build, "$preflightTarget = if ($isFreshOnly) { $null } else { '--backup-ack=[SPBACKUPACK]' }",
                          "@('ShadowPlayerPreflight',2,'ShadowPlayerPreflight',$preflightTarget)")
        self.assertEqual(self.build.count("@('ShadowPlayerPreflight',2,'ShadowPlayerPreflight',$preflightTarget)"), 1)
        for evidence in ("$expectedPreflightTarget = if ($FreshOnly) { '' } else { '--backup-ack=[SPBACKUPACK]' }",
                         "[int]$customActions[0].Type -ne 2",
                         "[string]$customActions[0].Target -cne $expectedPreflightTarget",
                         "$customActions.Count -ne 1", "$binaryRows.Count -ne 1",
                         "$binaryRows[0].Name -cne 'ShadowPlayerPreflight'"):
            self.assertIn(evidence, self.validation)

    def test_recovery_source_is_stable_for_setup_and_direct_msi(self):
        for msi_preflight in (False, True):
            with self.subTest(msi_preflight=msi_preflight):
                source = self.setup_mode(msi_preflight=msi_preflight, fresh_only=False)
                start = source.index("private static FileStream RestoreLegacyInstallerSourceIfNeeded(")
                restore = source[start:source.index("private static FileStream OpenRegisteredLegacySource(", start)]
                self.assert_order(restore, "OpenRegisteredLegacySource(legacy)", "SelectRecoveryMsi() != legacy",
                                  "OpenRecoveryMsiResource(legacy, currentMsiPath)", "StoreVerifiedMsiSource(",
                                  "OpenVerifiedMsiSource(", "SelectRecoveryMsi() != legacy",
                                  "MsiSourceListAddSourceExW(", "VerifyRegisteredSource(legacy, sourceDirectory)",
                                  "return sourceLock;")
                if msi_preflight:
                    self.assertIn("if (existing != null) { return existing; }", restore)
                else:
                    self.assertNotIn("return existing;", restore)
                    self.assertIn("if (existing != null) { existing.Dispose(); }", restore)
                    self.assert_order(source, "stableMsiSourceLock = OpenVerifiedMsiSource(",
                                      "legacyMsiSourceLock = RestoreLegacyInstallerSourceIfNeeded(legacy, stableMsiPath)",
                                      "WriteHostedSourceEvidence(legacy, legacyMsiSourceLock)")
                start = source.index("private static FileStream OpenRegisteredLegacySource(")
                registered = source[start:source.index("private static Stream OpenRecoveryMsiResource(", start)]
                self.assert_order(registered, "MsiSourceListEnumSourcesW(", "DriveType.Fixed",
                                  "VerifyRegisteredSource(legacy, sourceDirectory)", "EnsureNoReparseAncestors(path)",
                                  "catch (FileNotFoundException) { return null; }",
                                  "catch (DirectoryNotFoundException) { return null; }",
                                  "OpenVerifiedMsiSource(path, legacy.Length, legacy.Sha256")
                self.assertNotIn("catch (Exception)", registered)

    def test_recovery_resources_are_pinned_once_in_preflight(self):
        # OpenAI-Codex_RecoveryFixBB: Verify data-only PE and MSI boundaries.
        self.assert_order(self.build, "$recoveryCompilerResources = @()", "if (-not $isFreshOnly)",
                          "'/resource:{0},{1}'", "@recoveryCompilerResources", "$preflightSha =")
        self.assert_order(self.build, "$launcherValues = [ordered]@{", "if (-not $isFreshOnly)",
                          "Get-PreflightRecoveryOffsets", "@@RECOVERY_PREFLIGHT_SHA256@@",
                          "@@RECOVERY_PREFLIGHT_BYTES@@", "@@LEGACY100_RESOURCE_OFFSET@@",
                          "@@LEGACY101_RESOURCE_OFFSET@@", "@@LEGACY110_RESOURCE_OFFSET@@",
                          "$generatedSource = $source")
        launcher_compile = self.build[self.build.index("$stubPath ="):self.build.index("$stubPath =") + 700]
        self.assertNotIn("/resource:", launcher_compile)
        source = self.setup_mode(msi_preflight=False, fresh_only=False)
        for key in ("RECOVERY_PREFLIGHT_SHA256", "RECOVERY_PREFLIGHT_BYTES",
                    "LEGACY100_RESOURCE_OFFSET", "LEGACY101_RESOURCE_OFFSET", "LEGACY110_RESOURCE_OFFSET"):
            self.assertEqual(source.count('"' + "@@" + key + "@@" + '"'), 1)
        start = source.index("private static Stream ReadPinnedPreflightResource(")
        reader = source[start:source.index("private static void VerifyRegisteredSource(", start)]
        for evidence in ("MsiOpenDatabaseW(currentMsiPath, IntPtr.Zero",
                         "MsiRecordDataSize(record, 1)", "MsiRecordReadStream(",
                         "RecoveryPreflightSha256", "legacy.Sha256", "offset - 4",
                         "MsiCloseHandle("):
            self.assertIn(evidence, reader)
        self.assertNotIn("Assembly.Load", reader)
        self.assertNotIn("Process.Start", reader)
        for script in (self.build, self.validation):
            for evidence in ("System.Reflection.PortableExecutable.PEReader",
                             "System.Reflection.Metadata.PEReaderExtensions]::GetMetadataReader",
                             "ManifestResources", "Implementation.IsNil", "TryGetDirectoryOffset"):
                self.assertIn(evidence, script)
            self.assertNotIn("Assembly]::Load", script)
        self.assertIn("84037632L", self.build)
        self.assertIn("Recovery resources overlap".lower(), self.build.lower())
        self.assertIn("Managed recovery resource ranges overlap", self.validation)
        self.assert_order(self.validation, "Assert-SetupEmbeddedMsi -SetupPath",
                          "Assert-ManagedRecoveryResources -Path $setupPath",
                          "Binary.ShadowPlayerPreflight", "Assert-ManagedRecoveryResources -Path $preflightFile -Pins $recoveryPins")

    def test_related_index_and_account_proofs(self):
        # OpenAI-Codex_Issue02_SC03: A stale index requires proof across all accounts.
        for preflight in (False, True):
            with self.subTest(msi_preflight=preflight):
                full = self.setup_mode(msi_preflight=preflight, fresh_only=False)
                select = full[full.index("private static RecoveryMsi SelectRecoveryMsi()"):
                              full.index("private static List<string> ReadRelatedProducts()")]
                self.assert_order(select, "ReadRelatedProducts()", "if (products.Count == 0)",
                                  "VerifyUninstallRegistrations(null)", "return null;",
                                  "StringComparer.OrdinalIgnoreCase", "foreach (string product in products)",
                                  "!seen.Add(product)", "TryGetPinnedArpIdentity(product",
                                  "MsiQueryProductStateW(product)", "if (state == -1)",
                                  "IsPinnedInactiveRelatedProduct(product)", "inactive.Add(product)",
                                  "else if (state == 5)", "if (registeredProduct != null)",
                                  "registeredProduct = product", "else", "if (registeredProduct == null)",
                                  "VerifyUninstallRegistrations(registeredProduct)",
                                  "foreach (string product in inactive)", "IsPinnedInactiveRelatedProduct(product)")
                self.assertIn("VerifyRelatedProductsUnchanged(products, registeredProduct)", select)
                self.assert_order(select, "if (registeredProduct != null)", "CheckPhase(7)",
                                  "registeredProduct = product", "if (registeredProduct == null)", "CheckPhase(8)")
                self.assertIn("CheckPhase(9)", full)
                self.assert_order(select, "VerifyInstalledProduct(legacy.ProductCode, legacy.PackageCode",
                                  "VerifyLegacyExecutable(legacy)", "ReadSourceListPackageName(legacy.ProductCode)")
                enum = full[full.index("private static List<string> ReadRelatedProducts()"):
                            full.index("private static void VerifyRelatedProductsUnchanged(")]
                self.assert_order(enum, "index <= 4", "MsiEnumRelatedProductsW(UpgradeCode, 0, index, product)",
                                  "CheckResult(result)", "result == MsiErrorNoMoreItems",
                                  "result != MsiErrorSuccess", "index == 4", "CheckPhase(3)", "products.Add(")
                reread = full[full.index("private static void VerifyRelatedProductsUnchanged("):
                              full.index("private static bool IsPinnedInactiveRelatedProduct(")]
                self.assert_order(reread, "ReadRelatedProducts()", "StringComparer.OrdinalIgnoreCase",
                                  "SameProductCode(product, product)", "!observed.Add(product)",
                                  "!original.SetEquals(observed)", "MsiQueryProductStateW(activeProduct) != 5")
                inactive = full[full.index("private static bool IsPinnedInactiveRelatedProduct("):
                                full.index("private static void VerifyInstalledProduct(")]
                self.assert_order(inactive, "SameProductCode(productCode, CurrentProductCode)",
                                  "TryGetPinnedArpIdentity(productCode", "MsiQueryProductStateW(productCode) != -1",
                                  "QueryProductContext(productCode, null, 4, 0)",
                                  "machine.Result != MsiErrorNoMoreItems", "QueryProductContext(productCode, null, 3, 0)",
                                  "current.Result != MsiErrorNoMoreItems",
                                  'QueryProductContext(productCode, "S-1-1-0", 3, 0)',
                                  "allUsers.Result != MsiErrorNoMoreItems",
                                  "return MsiQueryProductStateW(productCode) == -1")
                self.assertEqual(inactive.count("QueryProductContext("), 3)

    def test_check_only_is_read_only_and_mode_specific(self):
        # OpenAI-Codex_Issue02_SC03: The check result cannot grant installation consent.
        for preflight in (False, True):
            for fresh in (False, True):
                with self.subTest(msi_preflight=preflight, fresh_only=fresh):
                    source = self.setup_mode(msi_preflight=preflight, fresh_only=fresh)
                    if preflight:
                        self.assertNotIn('Array.IndexOf(args, "--check-only")', source)
                    else:
                        main = source[source.index("private static int Main(string[] args)"):]
                        self.assert_order(main, 'Array.IndexOf(args, "--check-only")', "args.Length == 1",
                                          "return RunCheckOnly()", "return WriteCheckOnlyFailure(null)",
                                          "bool silent =", "MessageBox.Show(", "CreateUniqueDirectory(")
                    check = source[source.index("private static int RunCheckOnly()"):]
                    check = check[:check.index("\n    }") + len("\n    }")]
                    self.assert_order(check, "CheckPhase(1)", "Is64BitOperatingSystem",
                                      "IsWindows10OrLater()", "SelectRecoveryMsi()",
                                      "WriteCheckOnlyLine(", "CheckOnlyClassification(", "return 0;",
                                      "catch (Exception exception)", "WriteCheckOnlyFailure(exception)")
                    self.assertNotRegex(check, r"MessageBox|Process\.Start|CreateUniqueDirectory|RestoreLegacy|File\.")
                    self.assertIn("SP_SETUP_CHECK_ONLY_V1:", source)
                    self.assertIn("SP_SETUP_CHECK_V1:", source)
                    self.assertIn('case InstallationClassification.New: return "new";', source)
                    self.assertIn('case InstallationClassification.Current: return "current";', source)
                    self.assertIn('case InstallationClassification.Legacy: return "legacy";', source)

# OpenAI-Codex_RegistrationTestAW: Compile only the reviewed pure classifier on hosted Windows.
_REGISTRATION_ENUM = """
private enum UninstallClass
{
    NonTarget, Allowed, NoExpectedProduct, DifferentProduct, MachineScope
}
"""
_REGISTRATION_METHOD = """
private static UninstallClass ClassifyUninstallRegistration(
    bool currentUser, string name, string displayName, string expectedProduct)
{
    if (string.IsNullOrEmpty(displayName) ||
        !(string.Equals(displayName, "ShadowPlayer", StringComparison.OrdinalIgnoreCase) ||
          displayName.StartsWith("ShadowPlayer ", StringComparison.OrdinalIgnoreCase)))
    {
        return UninstallClass.NonTarget;
    }
    if (string.IsNullOrEmpty(expectedProduct)) { return UninstallClass.NoExpectedProduct; }
    if (!string.Equals(name, expectedProduct, StringComparison.OrdinalIgnoreCase))
    {
        return UninstallClass.DifferentProduct;
    }
    return currentUser ? UninstallClass.Allowed : UninstallClass.MachineScope;
}
"""
_REGISTRATION_HARNESS = """
public static int Main()
{
    const string id = "{ABCDEF01-2345-6789-ABCD-EF0123456789}";
    const string lower = "{abcdef01-2345-6789-abcd-ef0123456789}";
    if (ClassifyUninstallRegistration(true, id, "ShadowPlayer", id) != UninstallClass.Allowed) return 1;
    if (ClassifyUninstallRegistration(true, lower, "sHaDoWpLaYeR Beta", id) != UninstallClass.Allowed) return 2;
    if (ClassifyUninstallRegistration(false, id, null, null) != UninstallClass.NonTarget) return 3;
    if (ClassifyUninstallRegistration(true, id, "", id) != UninstallClass.NonTarget) return 4;
    if (ClassifyUninstallRegistration(true, id, "ShadowPlayerX", id) != UninstallClass.NonTarget) return 5;
    if (ClassifyUninstallRegistration(true, id, "Other ShadowPlayer", id) != UninstallClass.NonTarget) return 6;
    if (ClassifyUninstallRegistration(true, id, "ShadowPlayer", null) != UninstallClass.NoExpectedProduct) return 7;
    if (ClassifyUninstallRegistration(false, id, "ShadowPlayer", "") != UninstallClass.NoExpectedProduct) return 8;
    if (ClassifyUninstallRegistration(true, "other", "ShadowPlayer", id) != UninstallClass.DifferentProduct) return 9;
    if (ClassifyUninstallRegistration(false, "other", "ShadowPlayer", id) != UninstallClass.DifferentProduct) return 10;
    if (ClassifyUninstallRegistration(false, lower, "ShadowPlayer", id) != UninstallClass.MachineScope) return 11;
    return 0;
}
"""


def _registration_tokens(source):
    # Only the reviewed expression and declaration tokens may enter the compiler.
    token = re.compile(r'"[^"\\\r\n]*"|[A-Za-z_][A-Za-z_0-9]*|==|!=|\|\||&&|[{}(),.;!?:]')
    if token.sub("", source).strip():
        raise AssertionError("Unexpected classifier syntax")
    return token.findall(source)


def _registration_fragments(source):
    patterns = (
        r"(?ms)^    private enum UninstallClass\s*\{.*?^    \}",
        r"(?ms)^    private static UninstallClass ClassifyUninstallRegistration\s*\(.*?^    \}",
    )
    fragments = []
    for pattern, approved in zip(patterns, (_REGISTRATION_ENUM, _REGISTRATION_METHOD)):
        matches = re.findall(pattern, source)
        if len(matches) != 1 or _registration_tokens(matches[0]) != _registration_tokens(approved):
            raise AssertionError("Classifier changed or is not the reviewed pure declaration")
        fragments.append(matches[0])
    return fragments



# OpenAI-Codex_RegistrationTestsAX: Only reviewed pure declarations enter the compiler.
_REGISTRATION_PINNED_METHODS = ("""
    private static bool SameProductCode(string left, string right)
    {
        Guid a;
        Guid b;
        return left != null && right != null && left.Length == 38 && right.Length == 38
            && Guid.TryParseExact(left, "B", out a) && a != Guid.Empty
            && Guid.TryParseExact(right, "B", out b) && b != Guid.Empty
            && string.Equals(left, a.ToString("B"), StringComparison.OrdinalIgnoreCase)
            && string.Equals(right, b.ToString("B"), StringComparison.OrdinalIgnoreCase)
            && string.Equals(a.ToString("B"), b.ToString("B"), StringComparison.OrdinalIgnoreCase);
    }
""",
"""
    private static bool ClassifyPinnedArp(bool windowsInstaller, string keyName, string displayName,
        string displayVersion, string publisher, string expectedCode, string expectedName, string expectedVersion)
    {
        return windowsInstaller && !string.IsNullOrEmpty(expectedName) && !string.IsNullOrEmpty(expectedVersion)
            && SameProductCode(keyName, expectedCode)
            && string.Equals(displayName, expectedName, StringComparison.Ordinal)
            && string.Equals(displayVersion, expectedVersion, StringComparison.Ordinal)
            && string.Equals(publisher, ExpectedPublisher, StringComparison.Ordinal);
    }
""",
"""
    private static int PinnedArpFailurePhase(bool windowsInstaller, string keyName, string displayName,
        string displayVersion, string publisher, string expectedCode, string expectedName, string expectedVersion)
    {
        if (string.IsNullOrEmpty(expectedName) || string.IsNullOrEmpty(expectedVersion)) { return 16; }
        if (!windowsInstaller) { return 34; }
        if (!SameProductCode(keyName, expectedCode)) { return 35; }
        if (!string.Equals(displayName, expectedName, StringComparison.Ordinal)) { return 36; }
        if (!string.Equals(displayVersion, expectedVersion, StringComparison.Ordinal)) { return 37; }
        if (!string.Equals(publisher, ExpectedPublisher, StringComparison.Ordinal)) { return 38; }
        return 16;
    }
""",
"""
    private static bool IsCurrentUserUnmanaged(uint context, string product, string expectedProduct,
        string sid, string currentSid)
    {
        return context == UserUnmanagedContext
            && !string.IsNullOrEmpty(expectedProduct) && !string.IsNullOrEmpty(currentSid)
            && string.Equals(product, expectedProduct, StringComparison.OrdinalIgnoreCase)
            && string.Equals(sid, currentSid, StringComparison.Ordinal);
    }
""",
"""
    private static bool IsExclusiveUserUnmanaged(uint machineResult, uint firstResult, uint secondResult,
        uint context, string product, string expectedProduct, string sid, string currentSid)
    {
        return machineResult == MsiErrorNoMoreItems && firstResult == MsiErrorSuccess
            && secondResult == MsiErrorNoMoreItems
            && IsCurrentUserUnmanaged(context, product, expectedProduct, sid, currentSid);
    }
""",
)


def _registration_pinned_tokens(source):
    token = re.compile(r'"[^"\\\r\n]*"|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|==|!=|\|\||&&|[{}(),.;!?:]')
    if token.sub("", source).strip():
        raise AssertionError("Unexpected pinned classifier syntax")
    return token.findall(source)


def _registration_pinned_fragments(source):
    names = ("SameProductCode", "ClassifyPinnedArp", "PinnedArpFailurePhase", "IsCurrentUserUnmanaged",
             "IsExclusiveUserUnmanaged")
    fragments = []
    for name, approved in zip(names, _REGISTRATION_PINNED_METHODS):
        pattern = r"(?ms)^    private static (?:bool|int) " + name + r"\s*\(.*?^    \}"
        matches = re.findall(pattern, source)
        if len(matches) != 1 or _registration_pinned_tokens(matches[0]) != _registration_pinned_tokens(approved):
            raise AssertionError("Pinned classifier changed or is not the reviewed pure declaration")
        fragments.append(matches[0])
    return fragments


_REGISTRATION_PINNED_CONSTANTS = """
    private const string ExpectedPublisher = "KingsleyHK0323";
    private const uint UserUnmanagedContext = 2;
    private const uint MsiErrorSuccess = 0;
    private const uint MsiErrorNoMoreItems = 259;
"""
_REGISTRATION_PINNED_CASES = """
private static int PinnedCases()
{
    const string id = "{ABCDEF01-2345-6789-ABCD-EF0123456789}";
    const string lower = "{abcdef01-2345-6789-abcd-ef0123456789}";
    const string name = "ShadowPlayer";
    const string version = "1.1.1";
    const string publisher = "KingsleyHK0323";
    const string sid = "S-1-5-21-123";
    if (ClassifyPinnedArp(true, id, name, version, publisher, id, name, version) != true
        || PinnedArpFailurePhase(true, id, name, version, publisher, id, name, version) != 16) return 20;
    if (ClassifyPinnedArp(false, id, name, version, publisher, id, name, version) != false
        || PinnedArpFailurePhase(false, id, name, version, publisher, id, name, version) != 34) return 21;
    if (ClassifyPinnedArp(true, "other", name, version, publisher, id, name, version) != false
        || PinnedArpFailurePhase(true, "other", name, version, publisher, id, name, version) != 35) return 22;
    if (ClassifyPinnedArp(true, id, name, version, publisher, "bad", name, version) != false
        || PinnedArpFailurePhase(true, id, name, version, publisher, "bad", name, version) != 35) return 23;
    if (ClassifyPinnedArp(true, "{00000000-0000-0000-0000-000000000000}", name, version, publisher, "{00000000-0000-0000-0000-000000000000}", name, version) != false
        || PinnedArpFailurePhase(true, "{00000000-0000-0000-0000-000000000000}", name, version, publisher, "{00000000-0000-0000-0000-000000000000}", name, version) != 35) return 24;
    if (ClassifyPinnedArp(true, lower, name, version, publisher, id, name, version) != true
        || PinnedArpFailurePhase(true, lower, name, version, publisher, id, name, version) != 16) return 25;
    if (!SameProductCode(id, lower) || SameProductCode(null, id) || SameProductCode(id, "")
        || SameProductCode(id, "ABCDEF01-2345-6789-ABCD-EF0123456789")
        || SameProductCode("{00000000-0000-0000-0000-000000000000}", "{00000000-0000-0000-0000-000000000000}")
        || SameProductCode(id, "{ABCDEF01-2345-6789-ABCD-EF0123456788}")) return 50;
    if (ClassifyPinnedArp(true, id, "ShadowPlayer Beta", version, publisher, id, name, version) != false
        || PinnedArpFailurePhase(true, id, "ShadowPlayer Beta", version, publisher, id, name, version) != 36) return 26;
    if (ClassifyPinnedArp(true, id, name, "1.0.0", publisher, id, name, version) != false
        || PinnedArpFailurePhase(true, id, name, "1.0.0", publisher, id, name, version) != 37) return 27;
    if (ClassifyPinnedArp(true, id, name, version, "Other", id, name, version) != false
        || PinnedArpFailurePhase(true, id, name, version, "Other", id, name, version) != 38) return 28;
    if (ClassifyPinnedArp(true, id, name, version, null, id, name, version) != false
        || PinnedArpFailurePhase(true, id, name, version, null, id, name, version) != 38) return 29;
    if (ClassifyPinnedArp(false, id, name, version, publisher, id, null, version) != false
        || PinnedArpFailurePhase(false, id, name, version, publisher, id, null, version) != 16) return 30;
    if (ClassifyPinnedArp(false, id, name, version, publisher, id, name, "") != false
        || PinnedArpFailurePhase(false, id, name, version, publisher, id, name, "") != 16) return 31;
    if (ClassifyPinnedArp(false, "bad", "Other", "wrong", "Other", id, name, version) != false
        || PinnedArpFailurePhase(false, "bad", "Other", "wrong", "Other", id, name, version) != 34) return 32;
    if (ClassifyPinnedArp(true, "other", "Other", "wrong", "Other", id, name, version) != false
        || PinnedArpFailurePhase(true, "other", "Other", "wrong", "Other", id, name, version) != 35) return 33;
    if (ClassifyPinnedArp(true, id, "Other", "wrong", "Other", id, name, version) != false
        || PinnedArpFailurePhase(true, id, "Other", "wrong", "Other", id, name, version) != 36) return 34;
    if (ClassifyPinnedArp(true, id, name, "wrong", "Other", id, name, version) != false
        || PinnedArpFailurePhase(true, id, name, "wrong", "Other", id, name, version) != 37) return 35;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 2, id, id, sid, sid) != true) return 36;
    if (IsExclusiveUserUnmanaged(0, 0, 259, 2, id, id, sid, sid) != false) return 37;
    if (IsExclusiveUserUnmanaged(5, 0, 259, 2, id, id, sid, sid) != false) return 38;
    if (IsExclusiveUserUnmanaged(259, 5, 259, 2, id, id, sid, sid) != false) return 39;
    if (IsExclusiveUserUnmanaged(259, 259, 259, 2, id, id, sid, sid) != false) return 40;
    if (IsExclusiveUserUnmanaged(259, 0, 0, 2, id, id, sid, sid) != false) return 41;
    if (IsExclusiveUserUnmanaged(259, 0, 5, 2, id, id, sid, sid) != false) return 42;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 1, id, id, sid, sid) != false) return 43;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 4, id, id, sid, sid) != false) return 44;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 2, "other", id, sid, sid) != false) return 45;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 2, id, id, "other", sid) != false) return 46;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 2, id, id, "", "") != false) return 47;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 2, id, null, sid, sid) != false) return 48;
    if (IsExclusiveUserUnmanaged(259, 0, 259, 2, lower, id, sid, sid) != true) return 49;
    return 0;
}
"""


def _hosted_windows_registration():
    return (sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows")


def _registration_regular(path, *, directory=False):
    # Reject reparse points in every existing ancestor before accessing hosted tools.
    import stat

    if not path.is_absolute() or ".." in path.parts:
        raise AssertionError("Invalid hosted path")
    for entry in (path, *path.parents):
        info = entry.lstat()
        if getattr(info, "st_file_attributes", 0) & 0x400:
            raise AssertionError("Reparse point in hosted path")
        if entry == path and not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
            raise AssertionError("Unexpected hosted path type")
    return path


class RegistrationClassificationTests(unittest.TestCase):
    assert_order = WindowsUpgradeRecoverySourceTests.assert_order

    def test_pinned_registration_and_msi_phase_contract(self):
        # OpenAI-Codex_Issue02_SC03: Inspect the registry and MSI proof boundaries.
        source = (INSTALLER / "SetupLauncher.cs").read_text(encoding="utf-8-sig")
        _registration_pinned_fragments(source)
        for declaration in (
            'private const string ExpectedPublisher = "KingsleyHK0323";',
            "private const uint UserUnmanagedContext = 2;",
            "private const uint MsiErrorSuccess = 0;",
            "private const uint MsiErrorNoMoreItems = 259;",
        ):
            self.assertEqual(source.count(declaration), 1)
        arp = source[source.index("private static void VerifyUninstallRegistrations("):
                     source.index("#if !FRESH_ONLY", source.index("private static void VerifyUninstallRegistrations("))]
        self.assert_order(arp, "RegistryHive.CurrentUser, Microsoft.Win32.RegistryHive.LocalMachine",
                          "RegistryView.Registry64, Microsoft.Win32.RegistryView.Registry32",
                          "RegistryRights.EnumerateSubKeys", "uninstall.GetSubKeyNames()",
                          "RegistryRights.QueryValues", "if (entry == null)",
                          "CheckPhase(phase + 1)", "throw new InvalidOperationException(RelatedProductFailureMessage)",
                          "ClassifyUninstallRegistration(", "TryGetPinnedArpIdentity(name",
                          "SameProductCode(name, expectedProduct)", "if (pinnedKey && !expectedKey)",
                          "if (hive == Microsoft.Win32.RegistryHive.LocalMachine && expectedKey)",
                          "CheckPhase(14)", "TryGetPinnedArpIdentity(expectedProduct",
                          "CheckPhase(16)", "CheckPhase(15)", "IsArpWindowsInstaller(entry)",
                          'ReadArpString(entry, "DisplayName")', 'ReadArpString(entry, "DisplayVersion")',
                          'ReadArpString(entry, "Publisher")', "if (!ClassifyPinnedArp(",
                          "CheckPhase(PinnedArpFailurePhase(", "VerifyExclusiveUserUnmanaged(expectedProduct)",
                          "if (expectedKey && classification == UninstallClass.NonTarget)")
        msi = source[source.index("private static void VerifyExclusiveUserUnmanaged("):
                     source.index("private static void VerifyUninstallRegistrations(")]
        self.assert_order(msi, "CheckPhase(17)", "WindowsIdentity.GetCurrent()", "CheckPhase(18)",
                          "QueryProductContext(productCode, null, 4, 0)",
                          "machine.Result != MsiErrorNoMoreItems", "CheckPhase(30)",
                          'QueryProductContext(productCode, "S-1-1-0", 3, 0)',
                          "first.Result != MsiErrorSuccess", "CheckPhase(31)", "IsCurrentUserUnmanaged(",
                          "CheckPhase(32)", 'QueryProductContext(productCode, "S-1-1-0", 3, 1)',
                          "IsExclusiveUserUnmanaged(", "second.Result == MsiErrorSuccess", "CheckPhase(33)")
        self.assertNotIn("CanIgnoreDisappearedUninstallKey", source)
        self.assertNotIn("ContainsUninstallKey", source)
        self.assertEqual(msi.count("IsExclusiveUserUnmanaged("), 1)
        query = source[source.index("private static ProductContext QueryProductContext("):
                       source.index("private static bool IsCurrentUserUnmanaged(")]
        self.assert_order(query, "MsiEnumProductsExW(", "CheckResult(result)",
                          "result == MsiErrorSuccess", "return new ProductContext(result")
        self.assertIn("if (second.Result == MsiErrorSuccess) { CheckPhase(33); }", msi)
        self.assertIn("else if (second.Result == MsiErrorNoMoreItems) { CheckPhase(31); }", msi)

    def test_classifier_and_phase_contract(self):
        source = (INSTALLER / "SetupLauncher.cs").read_text(encoding="utf-8-sig")
        _registration_fragments(source)
        start = source.index("private static void VerifyUninstallRegistrations(")
        section = source[start:source.index("#if !FRESH_ONLY", start)]
        for evidence in (
            "hive == Microsoft.Win32.RegistryHive.CurrentUser ? 0 : 10",
            "view == Microsoft.Win32.RegistryView.Registry64 ? 0 : 5",
            "int phase = 80 +", "CheckPhase(phase + 1)",
            "CheckPhase(phase + 2)", "CheckPhase(phase + 3)", "CheckPhase(phase + 4)",
            "UninstallClass.NoExpectedProduct", "UninstallClass.DifferentProduct",
            "UninstallClass.NonTarget || classification == UninstallClass.Allowed",
            "throw new InvalidOperationException(RelatedProductFailureMessage)",
        ):
            self.assertIn(evidence, section)
        self.assertRegex(section, r"if\s*\(entry == null\)\s*\{\s*CheckPhase\(phase \+ 1\)")
        self.assertRegex(
            section,
            r"if\s*\(classification == UninstallClass\.NoExpectedProduct\)\s*\{\s*CheckPhase\(phase \+ 2\);\s*\}"
            r"\s*else if\s*\(classification == UninstallClass\.DifferentProduct\)\s*\{\s*CheckPhase\(phase \+ 3\);\s*\}"
            r"\s*else\s*\{\s*CheckPhase\(phase \+ 4\);\s*\}",
        )
        self.assertEqual({base + offset for base in (80, 85, 90, 95) for offset in range(5)},
                         set(range(80, 100)))

    @unittest.skipUnless(_hosted_windows_registration(), "Requires GitHub-hosted Windows")
    def test_hosted_classifier_with_inbox_csharp_compiler(self):
        import subprocess
        import tempfile

        source = (INSTALLER / "SetupLauncher.cs").read_text(encoding="utf-8-sig")
        enum, method = _registration_fragments(source)
        pinned = _registration_pinned_fragments(source)
        temp = _registration_regular(Path(os.environ["RUNNER_TEMP"]), directory=True)
        windows = Path(os.environ["WINDIR"])
        self.assertEqual(str(windows).casefold(), os.environ["SystemRoot"].casefold())
        compiler = _registration_regular(windows / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe")
        work = Path(tempfile.mkdtemp(prefix="shadowplayer-registration-", dir=temp))
        _registration_regular(work, directory=True)
        program = work / "Classifier.cs"
        executable = work / "Classifier.exe"
        with program.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write("using System;\ninternal static class Harness\n{\n" + _REGISTRATION_PINNED_CONSTANTS
                         + "\n" + enum + "\n" + method + "\n" + "\n".join(pinned)
                         + "\n" + _REGISTRATION_HARNESS.replace("    return 0;\n}", "    return PinnedCases();\n}")
                         + "\n" + _REGISTRATION_PINNED_CASES + "\n}\n")
        env = {"SystemRoot": str(windows), "WINDIR": str(windows), "TEMP": str(work), "TMP": str(work)}
        compile_result = subprocess.run(
            [str(compiler), "/noconfig", "/nologo", "/target:exe", "/platform:x64", "/warnaserror+",
             "/out:" + str(executable), str(program)],
            cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=30, check=False,
        )
        self.assertEqual(compile_result.returncode, 0, "Synthetic classifier compilation failed")
        _registration_regular(executable)
        result = subprocess.run(
            [str(executable)], cwd=work, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False,
        )
        self.assertEqual(result.returncode, 0, "Synthetic classifier case failed")
