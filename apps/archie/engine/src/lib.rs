//! Archie rules engine: the frozen morning 0DTE rules as pure functions.
//!
//! Written in plain, total, side-effect-free Rust (no traits of our own, no
//! async, no global state, no time-zone database) so that it ports directly to
//! Rattle once the Rattle compiler is built.

pub mod contracts;
pub mod overnight;
pub mod position;
pub mod proposal;
pub mod rules;
pub mod settings;
pub mod time;

pub use rules::{bias, c1_wall, decide, entry, strike, three_minute_candles, window_for, RULES_VERSION};
pub use settings::Settings;
