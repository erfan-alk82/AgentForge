//! Workspace text search with the exact semantics of the Python reference
//! engine (`backend/agentforge/agent/search.py`). Any change here must keep
//! `tests/test_search.py::test_rust_matches_python_exactly` passing.

use std::fs;
use std::path::{Path, PathBuf};

use rayon::prelude::*;
use regex::{Regex, RegexBuilder};

pub const SKIP_DIRS: &[&str] = &[
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
];
const BINARY_SNIFF_BYTES: usize = 8192;
const MAX_LINE_CHARS: usize = 300;
/// Bound the compiled regex so a hostile pattern cannot exhaust memory.
const REGEX_SIZE_LIMIT: usize = 10 * 1024 * 1024;
/// Parallel batch sizes (files) between checks for "enough matches".
const FIRST_BATCH_FILES: usize = 16;
const MAX_BATCH_FILES: usize = 256;

#[derive(Debug, Clone)]
pub struct Query {
    pub pattern: String,
    pub is_regex: bool,
    pub case_sensitive: bool,
    pub glob: Option<String>,
    pub max_matches: usize,
    pub max_file_bytes: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Match {
    pub path: String,
    pub line: usize,
    pub text: String,
}

#[derive(Debug, PartialEq, Eq)]
pub struct SearchOutput {
    pub matches: Vec<Match>,
    pub truncated: bool,
}

#[derive(Debug)]
pub enum SearchError {
    InvalidPattern(String),
}

impl std::fmt::Display for SearchError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SearchError::InvalidPattern(msg) => write!(f, "{msg}"),
        }
    }
}

/// Translate a `*`/`?` wildcard into an anchored regex (same rule as Python).
pub fn glob_to_regex(glob: &str) -> String {
    let mut out = String::from("^");
    for c in glob.chars() {
        match c {
            '*' => out.push_str(".*"),
            '?' => out.push('.'),
            other => out.push_str(&regex::escape(&other.to_string())),
        }
    }
    out.push('$');
    out
}

fn compile(query: &Query) -> Result<Regex, SearchError> {
    let source = if query.is_regex {
        query.pattern.clone()
    } else {
        regex::escape(&query.pattern)
    };
    RegexBuilder::new(&source)
        .case_insensitive(!query.case_sensitive)
        .size_limit(REGEX_SIZE_LIMIT)
        .build()
        .map_err(|e| SearchError::InvalidPattern(e.to_string()))
}

/// Lazily yields files under a root in the same order as Python's sorted
/// top-down `os.walk`: a directory's files first, then each subdirectory in
/// full, both by name. Lazy so a search that stops early never lists the
/// rest of the tree.
pub struct Walk {
    stack: Vec<Pending>,
}

enum Pending {
    File(PathBuf),
    Dir(PathBuf),
}

impl Walk {
    pub fn new(root: &Path) -> Self {
        Walk {
            stack: vec![Pending::Dir(root.to_path_buf())],
        }
    }

    /// Push a directory's children so files pop first, then subdirectories.
    fn expand(&mut self, dir: &Path) {
        let Ok(entries) = fs::read_dir(dir) else {
            return;
        };
        let mut subdirs = Vec::new();
        let mut files = Vec::new();
        for entry in entries.flatten() {
            let Ok(kind) = entry.file_type() else {
                continue;
            };
            if kind.is_symlink() {
                continue;
            }
            let name = entry.file_name().to_string_lossy().into_owned();
            if kind.is_dir() && !SKIP_DIRS.contains(&name.as_str()) {
                subdirs.push((name, entry.path()));
            } else if kind.is_file() {
                files.push((name, entry.path()));
            }
        }
        subdirs.sort_by(|a, b| b.0.cmp(&a.0));
        files.sort_by(|a, b| b.0.cmp(&a.0));
        self.stack
            .extend(subdirs.into_iter().map(|(_, p)| Pending::Dir(p)));
        self.stack
            .extend(files.into_iter().map(|(_, p)| Pending::File(p)));
    }
}

impl Iterator for Walk {
    type Item = PathBuf;

    fn next(&mut self) -> Option<PathBuf> {
        loop {
            match self.stack.pop()? {
                Pending::File(path) => return Some(path),
                Pending::Dir(dir) => self.expand(&dir),
            }
        }
    }
}

pub fn walk(root: &Path) -> Vec<PathBuf> {
    Walk::new(root).collect()
}

fn read_text(path: &Path, max_bytes: u64) -> Option<String> {
    let meta = fs::metadata(path).ok()?;
    if meta.len() > max_bytes {
        return None;
    }
    let data = fs::read(path).ok()?;
    let sniff = &data[..data.len().min(BINARY_SNIFF_BYTES)];
    if sniff.contains(&0) {
        return None;
    }
    Some(String::from_utf8_lossy(&data).into_owned())
}

fn relative(root: &Path, path: &Path) -> String {
    let rel = path.strip_prefix(root).unwrap_or(path);
    rel.components()
        .map(|c| c.as_os_str().to_string_lossy())
        .collect::<Vec<_>>()
        .join("/")
}

fn search_file(
    root: &Path,
    path: &Path,
    query: &Query,
    matcher: &Regex,
    limit: usize,
) -> Vec<Match> {
    let Some(text) = read_text(path, query.max_file_bytes) else {
        return Vec::new();
    };
    // Whole-file prefilter is only valid for literals (see the Python engine).
    if !query.is_regex && !matcher.is_match(&text) {
        return Vec::new();
    }
    let rel = relative(root, path);
    let mut found = Vec::new();
    for (index, raw) in text.split('\n').enumerate() {
        let line = raw.strip_suffix('\r').unwrap_or(raw);
        if matcher.is_match(line) {
            found.push(Match {
                path: rel.clone(),
                line: index + 1,
                text: line.chars().take(MAX_LINE_CHARS).collect(),
            });
            if found.len() >= limit {
                break;
            }
        }
    }
    found
}

/// Search `root`. Files are scanned in parallel, then merged in walk order so
/// the result is identical to the sequential Python engine.
pub fn search(root: &Path, query: &Query) -> Result<SearchOutput, SearchError> {
    let matcher = compile(query)?;
    let name_filter = match &query.glob {
        Some(glob) => Some(
            Regex::new(&glob_to_regex(glob))
                .map_err(|e| SearchError::InvalidPattern(e.to_string()))?,
        ),
        None => None,
    };
    let mut files = Walk::new(root).filter(|path| match &name_filter {
        Some(filter) => path
            .file_name()
            .is_some_and(|n| filter.is_match(&n.to_string_lossy())),
        None => true,
    });

    // One more than the cap tells us whether the result was truncated.
    let limit = query.max_matches + 1;
    let mut matches: Vec<Match> = Vec::new();
    // Ordered batches: files in a batch are searched in parallel and merged in
    // walk order; we stop once the cap is exceeded. Batches start small and grow
    // so an early hit costs little while large scans still use every core.
    let mut batch_size = FIRST_BATCH_FILES;
    loop {
        let batch: Vec<PathBuf> = files.by_ref().take(batch_size).collect();
        if batch.is_empty() {
            break;
        }
        let per_file: Vec<Vec<Match>> = batch
            .par_iter()
            .map(|path| search_file(root, path, query, &matcher, limit))
            .collect();
        matches.extend(per_file.into_iter().flatten());
        if matches.len() >= limit {
            break;
        }
        batch_size = (batch_size * 2).min(MAX_BATCH_FILES);
    }
    matches.truncate(limit);
    let truncated = matches.len() > query.max_matches;
    matches.truncate(query.max_matches);
    Ok(SearchOutput { matches, truncated })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn query(pattern: &str) -> Query {
        Query {
            pattern: pattern.into(),
            is_regex: false,
            case_sensitive: true,
            glob: None,
            max_matches: 100,
            max_file_bytes: 1_000_000,
        }
    }

    /// Minimal self-cleaning temp dir (std only, keeps the crate dependency-light).
    struct TempDir(PathBuf);

    impl TempDir {
        fn new(name: &str) -> Self {
            let path =
                std::env::temp_dir().join(format!("agentforge-core-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&path);
            fs::create_dir_all(&path).unwrap();
            TempDir(path)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn tree() -> TempDir {
        let dir =
            TempDir::new(&format!("{:?}", std::thread::current().id()).replace(['(', ')'], ""));
        let root = dir.path();
        fs::create_dir_all(root.join("a")).unwrap();
        fs::create_dir_all(root.join("node_modules")).unwrap();
        fs::write(root.join("z.txt"), "hit z\r\n").unwrap();
        fs::write(root.join("a/b.txt"), "miss\nhit b\n").unwrap();
        fs::write(root.join("node_modules/x.txt"), "hit vendored\n").unwrap();
        fs::write(root.join("bin.dat"), b"hit\0\x01").unwrap();
        dir
    }

    #[test]
    fn walks_files_before_subdirectories_and_skips_vendor() {
        let dir = tree();
        let names: Vec<String> = walk(dir.path())
            .iter()
            .map(|p| relative(dir.path(), p))
            .collect();
        assert_eq!(names, ["bin.dat", "z.txt", "a/b.txt"]);
    }

    #[test]
    fn finds_lines_strips_cr_and_skips_binary() {
        let dir = tree();
        let out = search(dir.path(), &query("hit")).unwrap();
        let got: Vec<(String, usize, String)> = out
            .matches
            .into_iter()
            .map(|m| (m.path, m.line, m.text))
            .collect();
        assert_eq!(
            got,
            [
                ("z.txt".into(), 1, "hit z".into()),
                ("a/b.txt".into(), 2, "hit b".into())
            ]
        );
        assert!(!out.truncated);
    }

    #[test]
    fn truncates_after_cap() {
        let dir = tree();
        let out = search(
            dir.path(),
            &Query {
                max_matches: 1,
                ..query("hit")
            },
        )
        .unwrap();
        assert_eq!(out.matches.len(), 1);
        assert!(out.truncated);
    }

    #[test]
    fn literal_mode_escapes_and_invalid_regex_errors() {
        let dir = tree();
        assert!(search(dir.path(), &query("(")).unwrap().matches.is_empty());
        let bad = Query {
            is_regex: true,
            ..query("(")
        };
        assert!(matches!(
            search(dir.path(), &bad),
            Err(SearchError::InvalidPattern(_))
        ));
    }

    #[test]
    fn glob_translation_is_anchored() {
        let re = Regex::new(&glob_to_regex("*.py")).unwrap();
        assert!(re.is_match("app.py"));
        assert!(!re.is_match("app.pyc"));
    }
}
