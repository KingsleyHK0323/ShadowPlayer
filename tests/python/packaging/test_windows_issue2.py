"""Hosted, in-memory checks of the Windows installer selection code."""

import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
LAUNCHER = ROOT / "packaging/windows/beta/installer/SetupLauncher.cs"


def hosted_windows():
    return (sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows")


def regular_path(path, *, directory=False):
    if not path.is_absolute() or ".." in path.parts:
        raise AssertionError("Invalid hosted path")
    for part in (path, *path.parents):
        info = part.lstat()
        if getattr(info, "st_file_attributes", 0) & 0x400:
            raise AssertionError("Reparse point in hosted path")
        if part == path and not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
            raise AssertionError("Unexpected hosted path type")
    return path


def declaration(source, signature):
    # The reviewed methods and types close at the class indentation level.
    marker = "    " + signature
    if source.count(marker) != 1:
        raise AssertionError("Missing or ambiguous reviewed declaration: " + signature)
    start = source.index(marker)
    end = source.index("\n    }", start) + len("\n    }")
    return source[start:end]


def declaration_line(source, signature):
    lines = [line for line in source.splitlines() if line.startswith("    " + signature)]
    if len(lines) != 1 or not lines[0].endswith(";"):
        raise AssertionError("Missing or ambiguous reviewed constant: " + signature)
    return lines[0]


def reviewed_source(source):
    # Only these reviewed declarations are compiled. All operating system boundaries
    # below are replaced by in-memory fixtures, including ARP and the current SID.
    constants = (
        "private const string UpgradeCode =", "private const string CurrentProductCode =",
        "private const string CurrentPackageCode =", "private const string CurrentProductVersion =",
        "private const string ExpectedPublisher =",
        "private const uint UserUnmanagedContext =", "private const uint MsiErrorSuccess =",
        "private const uint MsiErrorNoMoreItems =", "private const uint MsiSourceListProduct =",
        "private const int ProductCodeBufferCapacity =", "private const int MsiPropertyBufferCapacity =",
    )
    parts = [declaration_line(source, item) for item in constants]
    parts.extend(legacy_declaration(source, version) for version in ("100", "101", "110"))
    classifications = [line for line in source.splitlines()
                       if line.startswith("    private enum InstallationClassification ")]
    if len(classifications) != 1 or not classifications[0].endswith("}"):
        raise AssertionError("Installation classification declaration changed")
    parts.extend(classifications)
    parts.extend(declaration(source, signature) for signature in (
        "private sealed class RecoveryMsi",
        "private enum UninstallClass", "private sealed class ProductContext",
        "private static void CheckPhase(", "private static RecoveryMsi SelectRecoveryMsi(",
        "private static List<string> ReadRelatedProducts(", "private static void VerifyRelatedProductsUnchanged(",
        "private static bool IsPinnedInactiveRelatedProduct(",
        "private static void VerifyInstalledProduct(", "private static string ReadInstalledProductProperty(",
        "private static string ReadSourceListPackageName(", "private static UninstallClass ClassifyUninstallRegistration(",
        "private static bool TryGetPinnedArpIdentity(", "private static bool SameProductCode(",
        "private static bool ClassifyPinnedArp(", "private static int PinnedArpFailurePhase(",
        "private static string ReadArpString(", "private static bool IsArpWindowsInstaller(",
        "private static ProductContext QueryProductContext(", "private static bool IsCurrentUserUnmanaged(",
        "private static bool IsExclusiveUserUnmanaged(", "private static void VerifyExclusiveUserUnmanaged(",
        # Missing enumerated ARP entries are rejected by the reviewed method.
        "private static void VerifyUninstallRegistrations(",
    ))
    for i, part in enumerate(parts):
        part = part.replace("Microsoft.Win32.", "FakeRegistry.")
        part = part.replace("System.Security.AccessControl.RegistryRights", "FakeRegistry.RegistryRights")
        if "private static void VerifyExclusiveUserUnmanaged(" in part:
            start = part.index("        string currentSid;")
            end = part.index("        // Machine context requires", start)
            if "WindowsIdentity.GetCurrent()" not in part[start:end]:
                raise AssertionError("Current identity boundary changed")
            part = part[:start] + "        string currentSid = CurrentSid;\n" + part[end:]
        for token in ("@@CURRENT_MSI_PACKAGE_CODE@@", "@@LEGACY100_PACKAGE_CODE@@",
                      "@@LEGACY101_PACKAGE_CODE@@", "@@LEGACY110_PACKAGE_CODE@@"):
            part = part.replace(token, PACKAGE)
        if any(token in part for token in ("DllImport", "WindowsIdentity", "System.IO.", "Process.",
                                            "File.", "Directory.", "Console.")):
            raise AssertionError("Unexpected operating system boundary in reviewed code")
        parts[i] = part
    return "\n".join(parts)


def legacy_declaration(source, version):
    pattern = (r"(?ms)^    private static readonly RecoveryMsi Legacy" + version
               + r" = new RecoveryMsi\(.*?\);$")
    matches = re.findall(pattern, source)
    if len(matches) != 1:
        raise AssertionError("Missing or ambiguous pinned identity")
    return matches[0]


PACKAGE = "{12345678-1234-1234-1234-123456789ABC}"


SHIM = r'''
    private const string RelatedProductFailureMessage = "related";
    private const string LegacyMsiSourceFailureMessage = "source";
    private const string CurrentSid = "S-1-5-21-100";
    private static InstallationClassification installationClassification;
    private static int checkPhase = 1;
    private static uint checkResult;
    private static void CheckResult(uint result) { checkResult = result; }
    private static readonly List<string> Calls = new List<string>();
    private static string[] related;
    private static string[] laterRelated;
    private static int passes;
    private static readonly Dictionary<string, int> States = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
    private static string fault;

    private static uint MsiEnumRelatedProductsW(string upgrade, uint reserved, uint index, StringBuilder product)
    {
        if (upgrade != UpgradeCode || reserved != 0) { throw new Exception("enum arguments"); }
        if (index == 0) { passes++; }
        Calls.Add("enum:" + passes + ":" + index);
        if (fault == "enum") { return 5; }
        string[] list = passes > 1 && laterRelated != null ? laterRelated : related;
        if (index >= list.Length) { return 259; }
        product.Append(list[index]);
        return 0;
    }

    private static int MsiQueryProductStateW(string product)
    {
        Calls.Add("state:" + product);
        int state;
        if (!States.TryGetValue(product, out state)) { return -1; }
        return fault == "state_changed" && passes > 1 ? -1 : state;
    }

    private static uint MsiEnumProductsExW(string product, string sid, uint context, uint index,
        StringBuilder found, out uint foundContext, StringBuilder foundSid, ref uint length)
    {
        string scope = context == 4 && sid == null ? "machine" : sid == "S-1-1-0" ? "all" : "current";
        Calls.Add(scope + ":" + index + ":" + product);
        foundContext = 0;
        if (fault == scope + "_denied") { return 5; }
        bool active = States.ContainsKey(product) && States[product] == 5;
        bool extra = fault == scope + "_extra";
        bool present = scope == "machine" ? fault == "machine_present"
            : active || fault == scope + "_present" || (scope == "all" && fault == "all_conflict");
        if (scope == "machine" ? !(extra || present) : (!present || (index != 0 && !extra))) { return 259; }
        found.Append(product);
        foundContext = context == 4 ? 4U : 2U;
        foundSid.Append(fault == scope + "_other" ? "S-1-5-21-200" : CurrentSid);
        length = (uint)foundSid.Length;
        return 0;
    }

    private static RecoveryMsi Identity(string code)
    {
        foreach (RecoveryMsi item in new[] { Legacy100, Legacy101, Legacy110 })
            if (SameProductCode(item.ProductCode, code)) { return item; }
        return null;
    }

    private static uint MsiGetProductInfoExW(string code, string sid, uint context, string property,
        StringBuilder value, ref uint length)
    {
        Calls.Add("property:" + property);
        if (sid != null || context != 2 || fault == "property_denied") { return 5; }
        RecoveryMsi item = Identity(code);
        bool current = SameProductCode(code, CurrentProductCode);
        if (item == null && !current) { return 1605; }
        string result = property == "State" ? "5" : property == "InstalledProductName" ? (current ? "ShadowPlayer" : item.ProductName)
            : property == "VersionString" ? (current ? CurrentProductVersion : item.Version)
            : property == "Publisher" ? ExpectedPublisher : property == "PackageCode" ? (current ? CurrentPackageCode : item.PackageCode) : null;
        if (result == null) { return 87; }
        if (fault == "package" && property == "PackageCode") { result = CurrentProductCode; }
        value.Append(result);
        length = (uint)value.Length;
        return 0;
    }

    private static uint MsiSourceListGetInfoW(string code, string sid, uint context, uint options,
        string property, StringBuilder value, ref uint length)
    {
        Calls.Add("source");
        RecoveryMsi item = Identity(code);
        if (sid != null || context != 2 || options != 0 || property != "PackageName" || item == null || fault == "source") { return 5; }
        value.Append(item.FileName);
        length = (uint)value.Length;
        return 0;
    }

    // File verification is a boundary, never an actual file operation.
    private static void VerifyLegacyExecutable(RecoveryMsi item)
    {
        Calls.Add("executable");
        if (fault == "executable") { throw new InvalidOperationException("file"); }
    }

    private static class FakeRegistry
    {
        public enum RegistryHive { CurrentUser, LocalMachine }
        public enum RegistryView { Registry64, Registry32 }
        public enum RegistryKeyPermissionCheck { ReadSubTree }
        public enum RegistryRights { EnumerateSubKeys = 1, QueryValues = 2 }
        public enum RegistryValueOptions { DoNotExpandEnvironmentNames }
        public enum RegistryValueKind { String, DWord }
        private static readonly Dictionary<string, Dictionary<string, object>> Entries =
            new Dictionary<string, Dictionary<string, object>>(StringComparer.OrdinalIgnoreCase);
        public static void Clear() { Entries.Clear(); }
        public static void Add(RegistryHive hive, RegistryView view, string code, string name, string version)
        {
            Entries.Add(hive + ":" + view + ":" + code, new Dictionary<string, object> {
                { "DisplayName", name }, { "DisplayVersion", version }, { "Publisher", ExpectedPublisher }, { "WindowsInstaller", 1 }
            });
        }
        public sealed class RegistryKey : IDisposable
        {
            private readonly string prefix;
            private readonly Dictionary<string, object> values;
            private RegistryKey(string prefix, Dictionary<string, object> values) { this.prefix = prefix; this.values = values; }
            public static RegistryKey OpenBaseKey(RegistryHive hive, RegistryView view)
            {
                Calls.Add("arp:" + hive + ":" + view);
                if (fault == "arp_denied") { throw new UnauthorizedAccessException(); }
                return new RegistryKey(hive + ":" + view + ":", null);
            }
            public RegistryKey OpenSubKey(string name, RegistryKeyPermissionCheck permission, RegistryRights rights)
            {
                if (name == @"Software\Microsoft\Windows\CurrentVersion\Uninstall")
                {
                    if (rights != (RegistryRights.EnumerateSubKeys | RegistryRights.QueryValues)) { throw new Exception("ARP rights"); }
                    return new RegistryKey(prefix, null);
                }
                if (rights != RegistryRights.QueryValues) { throw new Exception("ARP entry rights"); }
                if (fault == "arp_null" && name == "UnrelatedFixture") { return null; }
                Dictionary<string, object> entry;
                return Entries.TryGetValue(prefix + name, out entry) ? new RegistryKey(prefix, entry) : null;
            }
            public string[] GetSubKeyNames()
            {
                List<string> names = new List<string>();
                foreach (string key in Entries.Keys)
                    if (key.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) { names.Add(key.Substring(prefix.Length)); }
                names.Sort(StringComparer.OrdinalIgnoreCase);
                return names.ToArray();
            }
            public object GetValue(string name, object fallback, RegistryValueOptions options)
            {
                object value;
                return values != null && values.TryGetValue(name, out value) ? value : fallback;
            }
            public RegistryValueKind GetValueKind(string name) { return name == "WindowsInstaller" ? RegistryValueKind.DWord : RegistryValueKind.String; }
            public void Dispose() { }
        }
    }

    private static void Reset(string[] products)
    {
        related = products; laterRelated = null; passes = 0; fault = null;
        States.Clear(); Calls.Clear(); FakeRegistry.Clear();
        checkPhase = 1; checkResult = 0; installationClassification = InstallationClassification.New;
    }

    private static void Activate(string code, string name, string version)
    {
        States[code] = 5;
        FakeRegistry.Add(FakeRegistry.RegistryHive.CurrentUser, FakeRegistry.RegistryView.Registry64, code, name, version);
    }

    private static void Require(bool condition) { if (!condition) { throw new Exception("case assertion"); } }
    private static void Reject()
    {
        try { SelectRecoveryMsi(); }
        catch (InvalidOperationException) { return; }
        catch (UnauthorizedAccessException) { return; }
        throw new Exception("expected refusal");
    }
    private static void Before(string first, string second)
    {
        int a = Calls.IndexOf(first), b = Calls.IndexOf(second);
        Require(a >= 0 && b > a);
    }
    private static bool HasPrefix(string prefix)
    {
        foreach (string call in Calls) if (call.StartsWith(prefix, StringComparison.Ordinal)) { return true; }
        return false;
    }

    private static void Cases()
    {
        string old = Legacy100.ProductCode, previous = Legacy110.ProductCode, current = CurrentProductCode;
        Reset(new string[0]);
        Require(SelectRecoveryMsi() == null && installationClassification == InstallationClassification.New);
        Before("enum:1:0", "arp:CurrentUser:Registry64");
        Reset(new[] { current }); Activate(current, "ShadowPlayer", CurrentProductVersion);
        Require(SelectRecoveryMsi() == null && installationClassification == InstallationClassification.Current);
        Reset(new[] { previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        Require(SelectRecoveryMsi() == Legacy110 && installationClassification == InstallationClassification.Legacy);
        Before("enum:1:1", "state:" + previous); Before("state:" + previous, "arp:CurrentUser:Registry64");
        Before("arp:LocalMachine:Registry32", "property:State"); Before("property:PackageCode", "executable"); Before("executable", "source");
        foreach (string[] order in new[] { new[] { old, previous }, new[] { previous, old } })
        {
            Reset(order); Activate(previous, Legacy110.ProductName, Legacy110.Version);
            Require(SelectRecoveryMsi() == Legacy110);
            int states = 0; foreach (string call in Calls) if (call == "state:" + old) { states++; }
            Require(states >= 4);
            Before("enum:1:2", "state:" + order[0]);
            Before("machine:0:" + old, "current:0:" + old);
            Before("current:0:" + old, "all:0:" + old);
            Before("all:0:" + old, "arp:CurrentUser:Registry64");
            Before("source", "enum:2:0");
        }
        Reset(new[] { old, previous }); Reject(); Require(!HasPrefix("property:"));
        Reset(new[] { old, old.ToLowerInvariant() }); Activate(old, Legacy100.ProductName, Legacy100.Version);
        Reject(); Require(!HasPrefix("property:"));
        Reset(new[] { "not-a-guid" }); Reject(); Require(!HasPrefix("state:"));
        Reset(new[] { "{00000000-0000-0000-0000-000000000000}" }); Reject(); Require(!HasPrefix("state:"));
        Reset(new[] { "{99999999-9999-9999-9999-999999999999}" }); Reject(); Require(!HasPrefix("state:"));
        Reset(new[] { old, previous }); Activate(old, Legacy100.ProductName, Legacy100.Version);
        Activate(previous, Legacy110.ProductName, Legacy110.Version); Reject(); Require(!HasPrefix("property:"));
        Reset(new[] { old, previous, Legacy101.ProductCode, current, old }); Reject();
        Require(!HasPrefix("state:"));
        foreach (string failure in new[] { "enum", "machine_denied", "machine_present", "current_present", "all_denied", "all_conflict", "arp_denied", "property_denied", "package", "executable", "source" })
        {
            Reset(new[] { old, previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
            fault = failure; Reject();
            if (failure == "enum") { Require(!HasPrefix("state:") && !HasPrefix("arp:")); }
            if (failure == "machine_denied" || failure == "machine_present")
                { Require(!HasPrefix("current:") && !HasPrefix("all:") && !HasPrefix("arp:")); }
            if (failure == "current_present") { Require(!HasPrefix("all:") && !HasPrefix("arp:")); }
            if (failure == "all_denied" || failure == "all_conflict") { Require(!HasPrefix("arp:")); }
            if (failure == "machine_denied" || failure == "machine_present" || failure == "current_present" || failure == "all_denied" || failure == "all_conflict")
                { Require(!HasPrefix("property:") && !HasPrefix("executable") && !HasPrefix("source")); }
            if (failure == "property_denied" || failure == "package") { Require(!HasPrefix("executable") && !HasPrefix("source")); }
            if (failure == "executable") { Require(!HasPrefix("source")); }
        }
        Reset(new[] { old, previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        FakeRegistry.Add(FakeRegistry.RegistryHive.CurrentUser, FakeRegistry.RegistryView.Registry32,
            old, Legacy100.ProductName, Legacy100.Version);
        Reject(); Require(!HasPrefix("property:"));
        Reset(new[] { previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        FakeRegistry.Add(FakeRegistry.RegistryHive.LocalMachine, FakeRegistry.RegistryView.Registry64,
            previous, Legacy110.ProductName, Legacy110.Version);
        fault = "machine_denied"; Reject(); Require(!HasPrefix("property:"));
        Reset(new[] { old, previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        laterRelated = new[] { previous }; Reject();
        Require(checkPhase == 9 && passes == 2 && HasPrefix("property:"));
        Before("source", "enum:2:0");
        Reset(new[] { old, previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        laterRelated = new[] { previous.ToLowerInvariant(), old.ToLowerInvariant() };
        Require(SelectRecoveryMsi() == Legacy110 && passes == 2);
        Reset(new[] { old, previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        laterRelated = new[] { previous, old }; Require(SelectRecoveryMsi() == Legacy110 && passes == 2);
        Reset(new[] { old, previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        fault = "state_changed"; Reject();
        Require(checkPhase == 5 && passes == 2 && HasPrefix("property:"));
        Require(Calls.LastIndexOf("state:" + previous) > Calls.IndexOf("enum:2:2"));
        Reset(new[] { previous }); Activate(previous, Legacy110.ProductName, Legacy110.Version);
        FakeRegistry.Add(FakeRegistry.RegistryHive.CurrentUser, FakeRegistry.RegistryView.Registry64,
            "UnrelatedFixture", "Other product", "1");
        fault = "arp_null"; Reject();
        Require(checkPhase == 81 && !HasPrefix("property:") && !HasPrefix("executable"));
        Reset(new[] { previous }); States[previous] = 5;
        FakeRegistry.Add(FakeRegistry.RegistryHive.LocalMachine, FakeRegistry.RegistryView.Registry64,
            previous, Legacy110.ProductName, Legacy110.Version);
        Require(SelectRecoveryMsi() == Legacy110);
        Before("machine:0:" + previous, "all:0:" + previous);
        Before("all:0:" + previous, "all:1:" + previous);
        Before("all:1:" + previous, "property:State");
        foreach (string failure in new[] { "all_denied", "all_other", "all_extra", "machine_extra" })
        {
            Reset(new[] { previous }); States[previous] = 5;
            FakeRegistry.Add(FakeRegistry.RegistryHive.LocalMachine, FakeRegistry.RegistryView.Registry64,
                previous, Legacy110.ProductName, Legacy110.Version);
            fault = failure; Reject();
            Require(!HasPrefix("property:") && !HasPrefix("executable") && !HasPrefix("source"));
        }
    }

    public static int Main()
    {
        try { Cases(); Require(checkPhase > 0 && checkResult == 0); return 0; }
        catch (Exception) { return 1; }
    }
'''


class WindowsIssue2Tests(unittest.TestCase):
    @unittest.skipUnless(hosted_windows(), "Requires GitHub-hosted Windows")
    def test_reviewed_selection_with_in_memory_boundaries(self):
        # OpenAI-Codex_Issue02: Compile only reviewed selection code and fixed in-memory fakes.
        source = LAUNCHER.read_text(encoding="utf-8-sig")
        program = ("using System;\nusing System.Text;\nusing System.Collections.Generic;\n"
                   "internal static class Issue2Harness\n{\n" + reviewed_source(source) + "\n" + SHIM + "\n}\n")
        temp = regular_path(Path(os.environ["RUNNER_TEMP"]), directory=True)
        windows = Path(os.environ["WINDIR"])
        if str(windows).casefold() != os.environ["SystemRoot"].casefold():
            self.fail("Unexpected Windows directory")
        framework = windows / "Microsoft.NET" / "Framework64" / "v4.0.30319"
        compiler = regular_path(framework / "csc.exe")
        references = [regular_path(framework / name) for name in ("System.dll", "System.Core.dll")]
        with tempfile.TemporaryDirectory(prefix="shadowplayer-issue2-", dir=temp) as name:
            work = regular_path(Path(name), directory=True)
            script, executable = work / "Issue2.cs", work / "Issue2.exe"
            with script.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(program)
            env = {"SystemRoot": str(windows), "WINDIR": str(windows), "TEMP": str(work), "TMP": str(work)}
            command = [str(compiler), "/noconfig", "/nologo", "/target:exe", "/platform:x64", "/warnaserror+",
                       *("/reference:" + str(path) for path in references), "/out:" + str(executable), str(script)]
            try:
                compiled = subprocess.run(command, cwd=work, env=env, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
            except (OSError, subprocess.TimeoutExpired):
                raise AssertionError("ISSUE02_COMPILE_FAILED") from None
            if compiled.returncode != 0:
                self.fail("ISSUE02_COMPILE_FAILED")
            regular_path(executable)
            try:
                result = subprocess.run([str(executable)], cwd=work, env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False)
            except (OSError, subprocess.TimeoutExpired):
                raise AssertionError("ISSUE02_CASE_FAILED") from None
            if result.returncode != 0:
                self.fail("ISSUE02_CASE_FAILED")
