#![no_main]
//! Arbitrary patterns and globs must produce a result or an error, never a panic.

use agentforge_core::search::{search, Query};
use libfuzzer_sys::fuzz_target;
use std::path::Path;

fuzz_target!(|input: (String, String, bool, bool)| {
    let (pattern, glob, is_regex, case_sensitive) = input;
    let query = Query {
        pattern,
        is_regex,
        case_sensitive,
        glob: if glob.is_empty() { None } else { Some(glob) },
        max_matches: 20,
        max_file_bytes: 64 * 1024,
    };
    let _ = search(Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/fuzz_targets")), &query);
});
