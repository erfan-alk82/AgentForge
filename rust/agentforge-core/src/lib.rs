//! Optional native accelerators for AgentForge.
//!
//! The pure-Rust logic lives in [`search`], [`scan`] and [`memory`] and has no Python
//! dependency. The
//! `python` feature adds a thin PyO3 layer that maturin builds into the
//! `agentforge_core` extension module.

pub mod memory;
pub mod scan;
pub mod search;

#[cfg(feature = "python")]
mod python;
