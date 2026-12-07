//! Workspace scanning: size statistics and file lookup by name.
//!
//! Same semantics as the Python reference (`backend/agentforge/agent/scan.py`);
//! `tests/test_scan.py` checks that both return identical results. Directories
//! are walked in parallel; results are sorted, so the order of the walk never
//! shows in the output.
//!
//! Shared rules: entries in `SKIP_DIRS` and symlinks are skipped; hidden files
//! count; the walk stops after `max_entries` entries (files plus directories)
//! and reports `truncated`.

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};

use rayon::prelude::*;
use regex::{Regex, RegexBuilder};

use crate::search::{glob_to_regex, SKIP_DIRS};

#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct ExtensionStat {
    pub extension: String,
    pub files: u64,
    pub bytes: u64,
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Stats {
    pub files: u64,
    pub dirs: u64,
    pub bytes: u64,
    /// Sorted by bytes (descending), then extension name.
    pub extensions: Vec<ExtensionStat>,
    pub truncated: bool,
}

#[derive(Default)]
struct Partial {
    files: u64,
    dirs: u64,
    bytes: u64,
    by_ext: HashMap<String, (u64, u64)>,
}

impl Partial {
    fn merge(mut self, other: Partial) -> Partial {
        self.files += other.files;
        self.dirs += other.dirs;
        self.bytes += other.bytes;
        for (ext, (files, bytes)) in other.by_ext {
            let slot = self.by_ext.entry(ext).or_default();
            slot.0 += files;
            slot.1 += bytes;
        }
        self
    }
}

/// Entry budget shared by every thread of one walk.
struct Budget {
    seen: AtomicUsize,
    max: usize,
    exhausted: AtomicBool,
}

impl Budget {
    fn new(max: usize) -> Self {
        Budget {
            seen: AtomicUsize::new(0),
            max,
            exhausted: AtomicBool::new(false),
        }
    }

    /// Claim one entry; false once the budget is spent.
    fn take(&self) -> bool {
        if self.seen.fetch_add(1, Ordering::Relaxed) >= self.max {
            self.exhausted.store(true, Ordering::Relaxed);
            return false;
        }
        true
    }
}

struct Listing {
    dirs: Vec<PathBuf>,
    files: Vec<(String, u64)>,
}

fn list(dir: &Path) -> Listing {
    let mut listing = Listing {
        dirs: Vec::new(),
        files: Vec::new(),
    };
    let Ok(entries) = fs::read_dir(dir) else {
        return listing;
    };
    for entry in entries.flatten() {
        let Ok(kind) = entry.file_type() else {
            continue;
        };
        if kind.is_symlink() {
            continue;
        }
        let name = entry.file_name().to_string_lossy().into_owned();
        if kind.is_dir() {
            if !SKIP_DIRS.contains(&name.as_str()) {
                listing.dirs.push(entry.path());
            }
        } else if kind.is_file() {
            let size = entry.metadata().map(|m| m.len()).unwrap_or(0);
            listing.files.push((name, size));
        }
    }
    listing
}

/// Lowercased text after the last dot; empty for dotfiles such as `.env`.
pub fn extension(name: &str) -> String {
    match name.rfind('.') {
        Some(0) | None => String::new(),
        Some(index) => name[index + 1..].to_lowercase(),
    }
}

fn stats_dir(dir: &Path, budget: &Budget) -> Partial {
    let listing = list(dir);
    let mut own = Partial::default();
    for (name, size) in &listing.files {
        if !budget.take() {
            return own;
        }
        own.files += 1;
        own.bytes += size;
        let slot = own.by_ext.entry(extension(name)).or_default();
        slot.0 += 1;
        slot.1 += size;
    }
    let children: Vec<&PathBuf> = listing.dirs.iter().filter(|_| budget.take()).collect();
    own.dirs += children.len() as u64;
    children
        .par_iter()
        .map(|child| stats_dir(child, budget))
        .reduce(Partial::default, Partial::merge)
        .merge(own)
}

pub fn workspace_stats(root: &Path, max_entries: usize, top: usize) -> Stats {
    let budget = Budget::new(max_entries);
    let partial = stats_dir(root, &budget);
    let mut extensions: Vec<ExtensionStat> = partial
        .by_ext
        .into_iter()
        .map(|(extension, (files, bytes))| ExtensionStat {
            extension,
            files,
            bytes,
        })
        .collect();
    extensions.sort_by(|a, b| {
        b.bytes
            .cmp(&a.bytes)
            .then_with(|| a.extension.cmp(&b.extension))
    });
    extensions.truncate(top);
    Stats {
        files: partial.files,
        dirs: partial.dirs,
        bytes: partial.bytes,
        extensions,
        truncated: budget.exhausted.load(Ordering::Relaxed),
    }
}

/// A wildcard (`*`, `?`) matches file names; anything else is a substring of
/// the relative path. Both ignore case.
pub enum Finder {
    Glob(Regex),
    Substring(String),
}

impl Finder {
    pub fn new(pattern: &str) -> Finder {
        let lowered = pattern.to_lowercase();
        if lowered.contains('*') || lowered.contains('?') {
            let regex = RegexBuilder::new(&glob_to_regex(&lowered))
                .build()
                .expect("an escaped glob is always a valid regex");
            Finder::Glob(regex)
        } else {
            Finder::Substring(lowered)
        }
    }

    fn matches(&self, name: &str, relative: &str) -> bool {
        match self {
            Finder::Glob(regex) => regex.is_match(&name.to_lowercase()),
            Finder::Substring(needle) => relative.to_lowercase().contains(needle.as_str()),
        }
    }
}

fn find_dir(dir: &Path, prefix: &str, finder: &Finder, budget: &Budget) -> Vec<String> {
    let listing = list(dir);
    let mut found = Vec::new();
    for (name, _) in &listing.files {
        if !budget.take() {
            return found;
        }
        let relative = format!("{prefix}{name}");
        if finder.matches(name, &relative) {
            found.push(relative);
        }
    }
    let children: Vec<&PathBuf> = listing.dirs.iter().filter(|_| budget.take()).collect();
    let nested: Vec<Vec<String>> = children
        .par_iter()
        .map(|child| {
            let name = child
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_default();
            find_dir(child, &format!("{prefix}{name}/"), finder, budget)
        })
        .collect();
    found.extend(nested.into_iter().flatten());
    found
}

/// Relative paths (with `/`) of matching files, sorted; `truncated` when more exist.
pub fn find_files(
    root: &Path,
    pattern: &str,
    max_results: usize,
    max_entries: usize,
) -> (Vec<String>, bool) {
    let budget = Budget::new(max_entries);
    let mut found = find_dir(root, "", &Finder::new(pattern), &budget);
    found.sort();
    let truncated = found.len() > max_results || budget.exhausted.load(Ordering::Relaxed);
    found.truncate(max_results);
    (found, truncated)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::AtomicUsize;

    static NEXT: AtomicUsize = AtomicUsize::new(0);

    /// A scratch tree, removed on drop (no extra test crate needed).
    struct Tree(PathBuf);

    impl Tree {
        fn new() -> Tree {
            let n = NEXT.fetch_add(1, Ordering::Relaxed);
            let root =
                std::env::temp_dir().join(format!("agentforge-scan-{}-{n}", std::process::id()));
            let _ = fs::remove_dir_all(&root);
            fs::create_dir_all(root.join("src/deep")).unwrap();
            fs::create_dir_all(root.join("node_modules/pkg")).unwrap();
            fs::write(root.join("README.md"), "hello").unwrap();
            fs::write(root.join(".env"), "A=1").unwrap();
            fs::write(root.join("src/main.py"), "print(1)\n").unwrap();
            fs::write(root.join("src/deep/util.PY"), "x = 1\n").unwrap();
            fs::write(root.join("node_modules/pkg/index.js"), "skip").unwrap();
            Tree(root)
        }
    }

    impl Drop for Tree {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn counts_files_dirs_and_bytes_by_extension() {
        let tree = Tree::new();
        let stats = workspace_stats(&tree.0, 1000, 10);
        assert_eq!((stats.files, stats.dirs, stats.truncated), (4, 2, false));
        assert_eq!(stats.bytes, 5 + 3 + 9 + 6);
        let py = stats
            .extensions
            .iter()
            .find(|e| e.extension == "py")
            .unwrap();
        assert_eq!((py.files, py.bytes), (2, 15));
        assert!(stats.extensions.iter().any(|e| e.extension.is_empty()));
    }

    #[test]
    fn stops_at_the_entry_budget() {
        let tree = Tree::new();
        assert!(workspace_stats(&tree.0, 2, 10).truncated);
    }

    #[test]
    fn finds_by_glob_or_path_substring() {
        let tree = Tree::new();
        let (glob, _) = find_files(&tree.0, "*.py", 50, 1000);
        assert_eq!(glob, vec!["src/deep/util.PY", "src/main.py"]);
        let (sub, _) = find_files(&tree.0, "DEEP/", 50, 1000);
        assert_eq!(sub, vec!["src/deep/util.PY"]);
        let (limited, truncated) = find_files(&tree.0, "", 1, 1000);
        assert_eq!((limited.len(), truncated), (1, true));
    }

    #[test]
    fn extension_rules() {
        assert_eq!(extension(".env"), "");
        assert_eq!(extension("a.tar.GZ"), "gz");
        assert_eq!(extension("Makefile"), "");
        assert_eq!(extension("file."), "");
    }
}
