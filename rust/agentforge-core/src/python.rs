//! PyO3 bindings: `agentforge_core.search`, `workspace_stats` and `find_files`.

use std::path::PathBuf;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::scan;
use crate::search::{search as run_search, Query};

type PyMatch = (String, usize, String);

/// Search a workspace. Returns `(matches, truncated)` where each match is
/// `(relative_path, line_number, line_text)`. Raises ValueError for an
/// invalid pattern. Releases the GIL while searching.
#[pyfunction]
#[pyo3(signature = (root, pattern, *, is_regex, case_sensitive, glob, max_matches, max_file_bytes))]
#[allow(clippy::too_many_arguments)]
fn search(
    py: Python<'_>,
    root: PathBuf,
    pattern: String,
    is_regex: bool,
    case_sensitive: bool,
    glob: Option<String>,
    max_matches: usize,
    max_file_bytes: u64,
) -> PyResult<(Vec<PyMatch>, bool)> {
    let query = Query {
        pattern,
        is_regex,
        case_sensitive,
        glob,
        max_matches,
        max_file_bytes,
    };
    let output = py
        .detach(|| run_search(&root, &query))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    let matches = output
        .matches
        .into_iter()
        .map(|m| (m.path, m.line, m.text))
        .collect();
    Ok((matches, output.truncated))
}

type PyExtension = (String, u64, u64);

/// Size statistics of a workspace: `(files, dirs, bytes, extensions, truncated)`
/// where each extension is `(extension, files, bytes)`. Releases the GIL.
#[pyfunction]
#[pyo3(signature = (root, *, max_entries, top))]
fn workspace_stats(
    py: Python<'_>,
    root: PathBuf,
    max_entries: usize,
    top: usize,
) -> (u64, u64, u64, Vec<PyExtension>, bool) {
    let stats = py.detach(|| scan::workspace_stats(&root, max_entries, top));
    let extensions = stats
        .extensions
        .into_iter()
        .map(|e| (e.extension, e.files, e.bytes))
        .collect();
    (
        stats.files,
        stats.dirs,
        stats.bytes,
        extensions,
        stats.truncated,
    )
}

/// Files whose name matches a wildcard, or whose relative path contains the
/// pattern (case-insensitive). Returns `(paths, truncated)`. Releases the GIL.
#[pyfunction]
#[pyo3(signature = (root, pattern, *, max_results, max_entries))]
fn find_files(
    py: Python<'_>,
    root: PathBuf,
    pattern: String,
    max_results: usize,
    max_entries: usize,
) -> (Vec<String>, bool) {
    py.detach(|| scan::find_files(&root, &pattern, max_results, max_entries))
}

#[pymodule]
fn agentforge_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_function(wrap_pyfunction!(search, m)?)?;
    m.add_function(wrap_pyfunction!(workspace_stats, m)?)?;
    m.add_function(wrap_pyfunction!(find_files, m)?)?;
    Ok(())
}
