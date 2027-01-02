//! In-memory pages over a single, unmodified-until-edited workspace draft.
//! Page boundaries are byte offsets into UTF-8. Navigation never saves a draft.
//! OpenAI-Codex_EditorPages36
//! OpenAI-Codex_main_regression

use std::ops::Range;
use std::sync::Arc;

/// Preferred maximum bytes in a page produced by navigation.
pub const PAGE_BYTES: usize = 64 * 1024;
/// Preferred maximum logical lines in a page produced by navigation.
pub const PAGE_LINES: usize = 80;

/// A page capability. Offsets alone cannot authorize an edit on another draft.
#[derive(Clone, Debug)]
pub struct PageToken {
    owner: Arc<()>,
    revision: u64,
    start: usize,
    end: usize,
}

impl PageToken {
    /// The current byte range is for display and diagnostics only.
    pub fn range(&self) -> Range<usize> {
        self.start..self.end
    }
}

/// A borrowed view of the active page. Keep the token with the editor content.
pub struct Page<'a> {
    pub text: &'a str,
    pub token: PageToken,
    pub has_previous: bool,
    pub has_next: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PageError {
    Stale,
    RevisionExhausted,
    Capacity,
    NoUndo,
}

struct Undo {
    start: usize,
    inserted_len: usize,
    removed: String,
}

/// The whole draft remains the only source of truth, including invalid JSON.
/// Edits may exceed the preferred page limits until the next explicit navigation.
pub struct WorkspacePages {
    draft: String,
    owner: Arc<()>,
    revision: u64,
    start: usize,
    end: usize,
    undo: Option<Undo>,
}

// Select a UTF-8 boundary, preferring the last complete logical line.
// CRLF is one line ending. Lone CR and LF are also line endings.
fn page_end(text: &str, start: usize) -> usize {
    let bytes = text.as_bytes();
    let limit = start.saturating_add(PAGE_BYTES).min(bytes.len());
    let mut cursor = start;
    let mut last_line = None;
    let mut lines = 0;
    while cursor < limit {
        let next = match bytes[cursor] {
            b'\r' if bytes.get(cursor + 1) == Some(&b'\n') => {
                if cursor + 2 > limit {
                    break;
                }
                cursor + 2
            }
            b'\r' | b'\n' => cursor + 1,
            _ => {
                cursor += 1;
                continue;
            }
        };
        cursor = next;
        last_line = Some(cursor);
        lines += 1;
        if lines == PAGE_LINES {
            return cursor;
        }
    }
    if limit == bytes.len() {
        return limit;
    }
    if let Some(end) = last_line {
        return end;
    }
    let mut end = limit;
    while !text.is_char_boundary(end) {
        end -= 1;
    }
    if end > start && bytes[end - 1] == b'\r' && bytes.get(end) == Some(&b'\n') {
        end -= 1;
    }
    end
}

impl WorkspacePages {
    /// Accept the complete draft verbatim. Parsing and size validation belong to
    /// the caller; an oversized or invalid document remains available for editing.
    pub fn new(draft: String) -> Self {
        let end = page_end(&draft, 0);
        Self { draft, owner: Arc::new(()), revision: 0, start: 0, end, undo: None }
    }

    pub fn draft(&self) -> &str {
        &self.draft
    }

    pub fn into_draft(self) -> String {
        self.draft
    }

    fn token(&self) -> PageToken {
        PageToken {
            owner: Arc::clone(&self.owner),
            revision: self.revision,
            start: self.start,
            end: self.end,
        }
    }

    fn check(&self, token: &PageToken) -> Result<(), PageError> {
        if !Arc::ptr_eq(&self.owner, &token.owner)
            || self.revision != token.revision
            || self.start != token.start
            || self.end != token.end
        {
            return Err(PageError::Stale);
        }
        Ok(())
    }

    fn next_revision(&self) -> Result<u64, PageError> {
        self.revision.checked_add(1).ok_or(PageError::RevisionExhausted)
    }

    /// Return the active slice without normalising line endings or a BOM.
    pub fn page(&self) -> Page<'_> {
        Page {
            text: &self.draft[self.start..self.end],
            token: self.token(),
            has_previous: self.start > 0,
            has_next: self.end < self.draft.len() || page_end(&self.draft, self.start) < self.end,
        }
    }

    /// Replace only the active range. Prefix and suffix remain unchanged.
    /// Pass the returned token with the next editor change. No automatic paging
    /// or truncation occurs, even when the edited page exceeds the target size.
    pub fn replace_page(&mut self, token: &PageToken, text: &str) -> Result<PageToken, PageError> {
        self.check(token)?;
        if &self.draft[self.start..self.end] == text {
            return Ok(self.token());
        }
        let revision = self.next_revision()?;
        let end = self.start.checked_add(text.len()).ok_or(PageError::Capacity)?;
        let additional = text.len().saturating_sub(self.end - self.start);
        let mut removed = String::new();
        removed.try_reserve(self.end - self.start).map_err(|_| PageError::Capacity)?;
        removed.push_str(&self.draft[self.start..self.end]);
        self.draft.try_reserve(additional).map_err(|_| PageError::Capacity)?;
        self.draft.replace_range(self.start..self.end, text);
        self.undo = Some(Undo { start: self.start, inserted_len: text.len(), removed });
        self.end = end;
        self.revision = revision;
        Ok(self.token())
    }

    /// Undo the last page replacement, even after navigation. A new edit
    /// replaces this one-level undo record. Whole-document replacement clears it.
    pub fn can_undo(&self) -> bool {
        self.undo.is_some()
    }

    pub fn undo(&mut self, token: &PageToken) -> Result<PageToken, PageError> {
        self.check(token)?;
        let undo = self.undo.as_ref().ok_or(PageError::NoUndo)?;
        let revision = self.next_revision()?;
        let end = undo.start.checked_add(undo.inserted_len).ok_or(PageError::Capacity)?;
        let restored_end = undo.start.checked_add(undo.removed.len()).ok_or(PageError::Capacity)?;
        self.draft.try_reserve(undo.removed.len().saturating_sub(undo.inserted_len))
            .map_err(|_| PageError::Capacity)?;
        let undo = self.undo.take().ok_or(PageError::NoUndo)?;
        self.draft.replace_range(undo.start..end, &undo.removed);
        self.start = undo.start;
        self.end = restored_end;
        self.revision = revision;
        Ok(self.token())
    }

    fn move_to(&mut self, start: usize) -> Result<PageToken, PageError> {
        let end = page_end(&self.draft, start);
        if self.start != start || self.end != end {
            let revision = self.next_revision()?;
            self.start = start;
            self.end = end;
            self.revision = revision;
        }
        Ok(self.token())
    }

    /// Explicit navigation reflows an oversized edited page. The next page
    /// starts at the new boundary or the untouched suffix, without discarding it.
    pub fn next_page(&mut self, token: &PageToken) -> Result<PageToken, PageError> {
        self.check(token)?;
        let first_end = page_end(&self.draft, self.start);
        let mut next = if first_end < self.end { first_end } else { self.end };
        if next == self.draft.len() {
            return Ok(self.token());
        }
        // Editing can create a CRLF across an old page seam. Show the whole
        // pair on the next page when possible, without changing the draft.
        let bytes = self.draft.as_bytes();
        if next > 0 && bytes[next - 1] == b'\r' && bytes.get(next) == Some(&b'\n') {
            if next > self.start {
                next -= 1;
            } else {
                next += 1;
            }
        }
        self.move_to(next)
    }

    /// Reflow from the start to locate the preceding page. This is only done
    /// on an explicit navigation action, never on each text change.
    pub fn previous_page(&mut self, token: &PageToken) -> Result<PageToken, PageError> {
        self.check(token)?;
        if self.start == 0 {
            return Ok(self.token());
        }
        let mut start = 0;
        loop {
            let end = page_end(&self.draft, start);
            if end >= self.start {
                break;
            }
            start = end;
        }
        self.move_to(start)
    }

    /// Explicitly accept or reset to a newly supplied whole draft. Old editor
    /// tokens cannot overwrite it, even when its text or length is identical.
    pub fn replace_document(&mut self, token: &PageToken, draft: String) -> Result<PageToken, PageError> {
        self.check(token)?;
        let revision = self.next_revision()?;
        let end = page_end(&draft, 0);
        self.draft = draft;
        self.undo = None;
        self.start = 0;
        self.end = end;
        self.revision = revision;
        Ok(self.token())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn collect(mut pages: WorkspacePages) -> String {
        let mut result = String::new();
        loop {
            let page = pages.page();
            assert!(page.text.len() <= PAGE_BYTES);
            result.push_str(page.text);
            let more = page.has_next;
            let token = page.token;
            if !more {
                break;
            }
            pages.next_page(&token).unwrap();
        }
        result
    }

    #[test]
    fn unicode_and_line_endings_round_trip() {
        for width in [1, 7, 79, 80, 81, 4093] {
            let mut input = String::from("\u{feff}");
            for i in 0..width {
                input.push_str(["漢字🙂", "a\r\nb", "é\n", "\r", "🧭"][i % 5]);
            }
            input.push_str("末尾");
            let mut pages = WorkspacePages::new(input.clone());
            loop {
                let page = pages.page();
                let range = page.token.range();
                assert!(input.is_char_boundary(range.start) && input.is_char_boundary(range.end));
                assert!(!(range.end > 0 && input.as_bytes().get(range.end - 1) == Some(&b'\r')
                    && input.as_bytes().get(range.end) == Some(&b'\n')));
                if !page.has_next {
                    break;
                }
                let token = page.token;
                pages.next_page(&token).unwrap();
            }
            assert_eq!(collect(WorkspacePages::new(input.clone())), input);
        }
    }

    #[test]
    fn oversized_single_line_and_bom_are_preserved() {
        let input = format!("\u{feff}{{\"value\":\"{}\"}}", "🙂".repeat(1_100_000));
        assert!(input.len() > 4 * 1024 * 1024);
        assert_eq!(collect(WorkspacePages::new(input.clone())), input);
    }

    #[test]
    fn repeated_navigation_and_edits_preserve_untouched_bytes() {
        let input = "α\r\n".repeat(241);
        let mut pages = WorkspacePages::new(input.clone());
        let first = pages.page().token;
        let second = pages.next_page(&first).unwrap();
        let range = second.range();
        let prefix = input[..range.start].to_owned();
        let suffix = input[range.end..].to_owned();
        let edited = pages.replace_page(&second, "🙂\r\n").unwrap();
        assert_eq!(pages.draft(), format!("{prefix}🙂\r\n{suffix}"));
        assert!(matches!(pages.replace_page(&second, "stale"), Err(PageError::Stale)));
        let empty = pages.replace_page(&edited, "").unwrap();
        assert_eq!(pages.draft(), format!("{prefix}{suffix}"));
        let previous = pages.previous_page(&empty).unwrap();
        let next = pages.next_page(&previous).unwrap();
        assert!(pages.page().text.len() <= PAGE_BYTES);
        assert!(pages.replace_page(&empty, "wrong page").is_err());
        pages.next_page(&next).unwrap();
        assert_eq!(pages.draft(), format!("{prefix}{suffix}"));
    }

    #[test]
    fn oversized_edit_is_not_truncated_or_reflowed_until_navigation() {
        let mut pages = WorkspacePages::new("a\n".repeat(100));
        let token = pages.page().token;
        let suffix = pages.draft()[token.range().end..].to_owned();
        let large = "界🙂\r\n".repeat(PAGE_BYTES / 4);
        let token = pages.replace_page(&token, &large).unwrap();
        assert_eq!(pages.page().text, large);
        assert_eq!(pages.draft(), format!("{large}{suffix}"));
        pages.next_page(&token).unwrap();
        assert!(pages.page().text.len() <= PAGE_BYTES);
        assert_eq!(pages.draft(), format!("{large}{suffix}"));
    }

    #[test]
    fn deletion_can_be_undone_after_navigation() {
        let input = "a\r\n".repeat(200);
        let mut pages = WorkspacePages::new(input.clone());
        let first = pages.page().token;
        let second = pages.next_page(&first).unwrap();
        let deleted = pages.replace_page(&second, "").unwrap();
        assert!(pages.can_undo());
        let moved = pages.next_page(&deleted).unwrap();
        let restored = pages.undo(&moved).unwrap();
        assert_eq!(pages.draft(), input);
        assert!(!pages.can_undo());
        assert!(matches!(pages.undo(&restored), Err(PageError::NoUndo)));
        assert_eq!(pages.into_draft(), input);
    }

    #[test]
    fn stale_foreign_and_reset_tokens_cannot_replace_content() {
        let mut pages = WorkspacePages::new("same".into());
        let other = WorkspacePages::new("same".into()).page().token;
        let old = pages.page().token;
        assert!(matches!(pages.replace_page(&other, "bad"), Err(PageError::Stale)));
        let reset = pages.replace_document(&old, "same".into()).unwrap();
        assert!(matches!(pages.replace_document(&old, "bad".into()), Err(PageError::Stale)));
        assert!(matches!(pages.next_page(&old), Err(PageError::Stale)));
        let empty = pages.replace_page(&reset, "").unwrap();
        assert_eq!(pages.draft(), "");
        assert!(!pages.page().has_next);
        pages.previous_page(&empty).unwrap();
    }

    #[test]
    fn generated_documents_keep_all_bytes_after_navigation() {
        for count in 0..150 {
            let mut input = String::from("\u{feff}");
            for index in 0..count * 7 {
                input.push_str(["x", "🙂", "\r\n", "é", "\n", "漢", "\r"][index % 7]);
            }
            assert_eq!(collect(WorkspacePages::new(input.clone())), input);
        }
    }

    #[test]
    fn revision_exhaustion_preserves_the_draft() {
        let mut pages = WorkspacePages::new("original".into());
        pages.revision = u64::MAX;
        let token = pages.page().token;
        assert!(matches!(pages.replace_page(&token, "changed"), Err(PageError::RevisionExhausted)));
        assert!(matches!(pages.replace_document(&token, "other".into()), Err(PageError::RevisionExhausted)));
        assert_eq!(pages.draft(), "original");
    }
}
