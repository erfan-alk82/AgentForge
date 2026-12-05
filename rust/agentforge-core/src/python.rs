//! PyO3 bindings: `agentforge_core.search(...)`.

use std::path::PathBuf;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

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

#[pymodule]
fn agentforge_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add_function(wrap_pyfunction!(search, m)?)?;
    Ok(())
}
