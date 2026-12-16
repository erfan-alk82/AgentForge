#![no_main]
//! Arbitrary file-name patterns must not panic the scanner.

use agentforge_core::scan::{extension, find_files};
use libfuzzer_sys::fuzz_target;
use std::path::Path;

fuzz_target!(|pattern: String| {
    let _ = extension(&pattern);
    let root = Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/fuzz_targets"));
    let _ = find_files(root, &pattern, 20, 1_000);
});
