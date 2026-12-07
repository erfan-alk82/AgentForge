//! Optional native accelerators for AgentForge.
//!
//! The pure-Rust logic lives in [`search`] and [`scan`] and has no Python dependency. The
//! `python` feature adds a thin PyO3 layer that maturin builds into the
//! `agentforge_core` extension module.

pub mod scan;
pub mod search;

#[cfg(feature = "python")]
mod python;
