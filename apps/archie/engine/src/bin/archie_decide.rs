//! `archie-decide`: read SessionInputs as JSON on stdin, print the session's
//! Signals as JSON. Settings may be given as a JSON file path in the first
//! argument; otherwise the unconfirmed placeholders are used.

use archie_rules::contracts::SessionInputs;
use archie_rules::{decide, Settings, RULES_VERSION};
use std::io::Read;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut text = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut text) {
        eprintln!("cannot read stdin: {e}");
        return ExitCode::from(2);
    }
    let inputs: SessionInputs = match serde_json::from_str(&text) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("invalid SessionInputs: {e}");
            return ExitCode::from(2);
        }
    };
    let settings = match std::env::args().nth(1) {
        None => Settings::default(),
        Some(path) => match std::fs::read_to_string(&path).map_err(|e| e.to_string()).and_then(|s| serde_json::from_str(&s).map_err(|e| e.to_string())) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("invalid settings {path}: {e}");
                return ExitCode::from(2);
            }
        },
    };
    let signals = decide(&inputs, &settings, RULES_VERSION);
    println!("{}", archie_rules::rules::canonical_json(&signals));
    ExitCode::SUCCESS
}
