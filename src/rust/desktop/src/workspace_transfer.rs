//! Local transfer review and one-use ticket validation for the workspace.
//! OpenAI-Codex_WorkspaceBridge

use super::{absolute_path, valid_digest, Snapshot};
use crate::messages::tr;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::Path;

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub(super) enum Kind {
    Import,
    Export,
}

#[derive(Clone, Debug)]
pub(super) struct Proof {
    epoch: u64,
    root: String,
    token: String,
    root_index: i32,
    file: String,
    file_index: i32,
    revision: u64,
    item: String,
}

impl Proof {
    pub(super) fn same_selection(&self, snapshot: &Snapshot, revision: u64) -> bool {
        self.root == snapshot.workspace_path && self.token == snapshot.root_token
            && self.root_index == snapshot.root_index && self.file == snapshot.file_name
            && self.file_index == snapshot.file_index && self.revision == revision
    }

    pub(super) fn current(&self, snapshot: &Snapshot, revision: u64, epoch: u64, item: &str) -> bool {
        self.same_selection(snapshot, revision) && self.epoch == epoch && self.item == item
    }
}

// Lexical checks do not establish filesystem identity. The service verifies it
// again when applying the ticket, including links and changes to either endpoint.
fn local_path(value: &str) -> bool {
    absolute_path(value, false) && !value.chars().any(char::is_control)
        && !value.split(['/', '\\']).any(|part| part == "." || part == "..")
        && Path::new(value).file_name().is_some()
}

fn relative_item(value: &str) -> bool {
    !value.is_empty() && value.len() <= super::MAX_PATH
        && !value.contains(['\\', ':', '\0']) && !value.chars().any(char::is_control)
        && value.split('/').all(|part| !part.is_empty() && part != "." && part != "..")
}

fn path_key(path: &Path) -> String {
    let key = path.components().map(|part| part.as_os_str().to_string_lossy())
        .collect::<Vec<_>>().join("/");
    if cfg!(windows) { key.to_lowercase() } else { key }
}

fn overlaps(a: &Path, b: &Path) -> bool {
    let a = path_key(a);
    let b = path_key(b);
    a == b || a.starts_with(&format!("{b}/")) || b.starts_with(&format!("{a}/"))
}

pub(super) struct Request {
    kind: Kind,
    external: String,
    proof: Proof,
}

impl Request {
    pub(super) fn new(kind: Kind, external: &str, snapshot: &Snapshot, revision: u64,
        epoch: u64, item: &str) -> Option<Self>
    {
        if epoch == u64::MAX || snapshot.root_index < 0 || !local_path(&snapshot.workspace_path)
            || !valid_digest(&snapshot.root_token) || !local_path(external)
            || item.len() > super::MAX_PATH || item.chars().any(char::is_control)
            || snapshot.roots.iter().any(|root| !local_path(root)
                || overlaps(Path::new(root), Path::new(external)))
        {
            return None;
        }
        if kind == Kind::Export {
            let selected = if item.is_empty() { &snapshot.file_name } else { item };
            if !relative_item(selected) { return None; }
        }
        Some(Self {
            kind, external: external.to_owned(),
            proof: Proof {
                epoch, root: snapshot.workspace_path.clone(), token: snapshot.root_token.clone(),
                root_index: snapshot.root_index, file: snapshot.file_name.clone(),
                file_index: snapshot.file_index, revision, item: item.to_owned(),
            },
        })
    }

    pub(super) fn params(&self) -> Value {
        let value = match self.kind {
            Kind::Import => self.external.clone(),
            Kind::Export => {
                let item = if self.proof.item.is_empty() {
                    self.proof.file.as_str()
                } else { self.proof.item.as_str() };
                json!({"item": item, "folder": self.external}).to_string()
            }
        };
        json!({"value": value, "confirmed": false})
    }

    pub(super) fn current(&self, snapshot: &Snapshot, revision: u64, epoch: u64, item: &str) -> bool {
        self.proof.current(snapshot, revision, epoch, item)
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Wire {
    kind: Kind,
    ticket: String,
    root_token: String,
    source: String,
    target: String,
    files: u64,
    bytes: u64,
    directory: bool,
}

pub(super) struct Plan {
    pub(super) ticket: String,
    pub(super) proof: Proof,
    pub(super) kind: Kind,
    source: String,
    target: String,
    files: u64,
    bytes: u64,
    directory: bool,
}

impl Plan {
    pub(super) fn decode(request: Request, value: Value) -> Option<Self> {
        let wire: Wire = serde_json::from_value(value).ok()?;
        if wire.kind != request.kind || wire.root_token != request.proof.token
            || wire.ticket.len() != 32
            || !wire.ticket.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            || wire.files > 20_000 || wire.bytes > 67_108_864
            || (wire.files == 0 && (!wire.directory || wire.bytes != 0))
            || (!wire.directory && wire.files != 1)
            || !local_path(&wire.source) || !local_path(&wire.target)
        {
            return None;
        }
        let source = Path::new(&wire.source);
        let name = source.file_name()?;
        let root = Path::new(&request.proof.root);
        let external = Path::new(&request.external);
        let (expected_source, expected_target) = match request.kind {
            Kind::Import => (external.to_path_buf(), root.join(name)),
            Kind::Export => {
                let item = if request.proof.item.is_empty() {
                    request.proof.file.as_str()
                } else { request.proof.item.as_str() };
                (root.join(item), external.join(name))
            }
        };
        if path_key(source) != path_key(&expected_source)
            || path_key(Path::new(&wire.target)) != path_key(&expected_target)
            || overlaps(source, Path::new(&wire.target))
        {
            return None;
        }
        Some(Self {
            ticket: wire.ticket, proof: request.proof, kind: wire.kind,
            source: wire.source, target: wire.target, files: wire.files, bytes: wire.bytes,
            directory: wire.directory,
        })
    }

    pub(super) fn review(&self, lang: i32) -> String {
        let kind = match self.kind {
            Kind::Import => tr(lang, "Import", "Import", "匯入", "匯入", "导入"),
            Kind::Export => tr(lang, "Export", "Export", "匯出", "匯出", "导出"),
        };
        let item = if self.directory {
            tr(lang, "Folder", "Folder", "資料夾", "資料夾", "文件夹")
        } else { tr(lang, "File", "File", "檔案", "檔案", "文件") };
        let root = tr(lang, "Workspace", "Workspace", "工作區", "工作區", "工作区");
        let source = tr(lang, "Source", "Source", "來源", "來源", "来源");
        let target = tr(lang, "Destination", "Destination", "目的地", "目的地", "目标位置");
        let files = tr(lang, "Files", "Files", "檔案數", "檔案數", "文件数");
        let bytes = tr(lang, "Bytes", "Bytes", "位元組", "位元組", "字节");
        format!("{kind} · {item}\n{root}: {}\n{source}: {}\n{target}: {}\n{files}: {} · {bytes}: {}",
            self.proof.root, self.source, self.target, self.files, self.bytes)
    }
}

#[derive(Default)]
pub(super) struct Transfers {
    pub(super) epoch: u64,
    pub(super) request: Option<Request>,
    pub(super) plan: Option<Plan>,
    // A submitted apply is retained until its reply, even after navigation.
    pub(super) active: Option<(Proof, Option<Kind>)>,
}

impl Transfers {
    pub(super) fn invalidate(&mut self) {
        self.epoch = self.epoch.saturating_add(1);
        self.plan = None;
    }
}

pub(super) fn step_delta(previous: &[String], next: &[String], action: &str) -> bool {
    let Some(last) = next.last() else { return false };
    let Some((number, rest)) = last.split_once(": ") else { return false };
    let Some((name, rest)) = rest.split_once(" | ") else { return false };
    let Some((_, scope)) = rest.rsplit_once(" | ") else { return false };
    if number.is_empty() || !number.bytes().all(|b| b.is_ascii_digit())
        || name != action || scope != "saved"
    { return false; }
    let prefix = &next[..next.len() - 1];
    prefix == previous || (!previous.is_empty() && prefix == &previous[1..])
}

#[cfg(test)]
mod tests {
    use super::*;

    fn snapshot() -> Snapshot {
        let root = if cfg!(windows) { "C:/synthetic/game" } else { "/synthetic/game" };
        serde_json::from_value(json!({
            "roots": [root], "root_index": 0, "files": ["sample.json"],
            "file_index": 0, "file_name": "sample.json", "document": "{}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": root, "root_token": "a".repeat(64), "changed": false
        })).unwrap()
    }

    fn external() -> &'static str {
        if cfg!(windows) { "C:/synthetic/out/sample.json" } else { "/synthetic/out/sample.json" }
    }

    #[test]
    fn plans_bind_identity_and_reject_extra_or_redirected_receipts() {
        let s = snapshot();
        let request = Request::new(Kind::Import, external(), &s, 4, 2, "").unwrap();
        assert!(request.current(&s, 4, 2, ""));
        assert!(!request.current(&s, 5, 2, ""));
        assert!(!request.current(&s, 4, 3, ""));
        assert!(!request.current(&s, 4, 2, "other"));
        let target = Path::new(&s.workspace_path).join("sample.json").to_string_lossy().into_owned();
        let wire = json!({"kind":"import", "ticket":"b".repeat(32), "root_token":s.root_token,
            "source":external(), "target":target, "files":1, "bytes":2, "directory":false});
        assert!(Plan::decode(request, wire.clone()).is_some());
        let mut extra = wire.clone(); extra["extra"] = json!(true);
        assert!(Plan::decode(Request::new(Kind::Import, external(), &s, 4, 2, "").unwrap(), extra).is_none());
        let mut wrong = wire; wrong["target"] = json!(external());
        assert!(Plan::decode(Request::new(Kind::Import, external(), &s, 4, 2, "").unwrap(), wrong).is_none());
        assert!(Request::new(Kind::Export, external(), &s, 4, 2, "../escape").is_none());
        assert!(Request::new(Kind::Import, &s.workspace_path, &s, 4, 2, "").is_none());
    }

    #[test]
    fn plan_counts_and_directory_type_are_strict() {
        let s = snapshot();
        let folder = if cfg!(windows) { "C:/synthetic/out/folder" } else { "/synthetic/out/folder" };
        let target = Path::new(&s.workspace_path).join("folder").to_string_lossy().into_owned();
        let wire = json!({"kind":"import", "ticket":"b".repeat(32), "root_token":s.root_token,
            "source":folder, "target":target, "files":0, "bytes":0, "directory":true});
        let decode = |value| Plan::decode(Request::new(Kind::Import, folder, &s, 1, 1, "").unwrap(), value);
        assert!(decode(wire.clone()).is_some());
        let mut maximum = wire.clone();
        maximum["files"] = json!(20_000);
        maximum["bytes"] = json!(67_108_864);
        assert!(decode(maximum.clone()).is_some());
        maximum["files"] = json!(20_001);
        assert!(decode(maximum.clone()).is_none());
        maximum["files"] = json!(20_000);
        maximum["bytes"] = json!(67_108_865);
        assert!(decode(maximum).is_none());
        for (key, value) in [
            ("directory", json!(1)), ("directory", json!(null)),
            ("directory", json!(false)), ("bytes", json!(1)),
            ("files", json!(-1)), ("files", json!(true)),
        ] {
            let mut bad = wire.clone();
            bad[key] = value;
            assert!(decode(bad).is_none(), "{key}");
        }
        let mut file = wire;
        file["directory"] = json!(false);
        file["files"] = json!(1);
        assert!(decode(file.clone()).is_some());
        file["files"] = json!(2);
        assert!(decode(file).is_none());
    }

    #[test]
    fn step_delta_accepts_only_one_matching_saved_step() {
        let previous = vec!["1: edit_draft | sample.json | draft".to_owned()];
        let mut next = previous.clone();
        next.push("2: import_items | sample.json | saved".into());
        assert!(step_delta(&previous, &next, "import_items"));
        assert!(!step_delta(&previous, &next, "export_items"));
        next.push("3: import_items | sample.json | saved".into());
        assert!(!step_delta(&previous, &next, "import_items"));
    }
}
