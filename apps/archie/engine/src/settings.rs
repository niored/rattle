//! Settings for every point the handoff leaves open.
//!
//! None of these is a trading rule. Each names the Milestone 0 open question
//! that will settle it, carries a placeholder value, and stays unconfirmed
//! until nio answers. Every Signal records the settings it was decided with.

use crate::contracts::SettingRecord;
use chrono::NaiveTime;
use rust_decimal::RoundingStrategy;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// (field name, Milestone 0 question, what the setting decides)
pub const QUESTIONS: [(&str, &str, &str); 12] = [
    ("window_membership", "Q5", "Which 3-minute candles belong to a watch window"),
    ("late_check", "Q5", "Which candle the one 13:59 check judges"),
    ("candle_direction", "Q5", "What 'closes in the trade direction' compares"),
    ("strike_rounding", "Q6", "How a price ending in .50 rounds to a $1 strike"),
    ("premium_basis", "Q6", "Which option price is judged for +40% and the 50% stop"),
    ("exit_limit_price", "Q6", "Limit price on the C1 sale and the runner exit tickets"),
    ("ticket_price_rounding", "Q6", "How stop and limit prices round to the $0.01 tick"),
    ("wall_reference", "Q7", "Which gamma values count toward 'the largest value within 2%'"),
    ("wall_trigger", "Q7", "When the underlying has reached the C1 wall"),
    ("blackout_edge", "Q12", "Whether a release exactly 15 minutes away blocks entry"),
    ("runner_exit_time", "Q11", "When the runner's exit ticket goes out before expiry"),
    ("overnight_rr_unchanged", "Q15", "Overnight direction when SVX9 <= SVX30 and the risk reversal is unchanged"),
];

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WindowMembership {
    /// A candle belongs to the window its close time falls in.
    CloseInside,
    /// A candle belongs to the window its start time falls in.
    StartInside,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LateCheck {
    /// The 13:59 check judges the last candle completed by 13:59.
    LastCompleted,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CandleDirection {
    /// Bullish: the candle closes above its own open (bearish: below).
    CloseVsOpen,
    /// Bullish: the candle closes above the previous candle's close.
    CloseVsPriorCandle,
}

/// Decimal rounding modes, named as Python's `decimal` module names them.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Rounding {
    #[serde(rename = "ROUND_HALF_UP")]
    HalfUp,
    #[serde(rename = "ROUND_HALF_DOWN")]
    HalfDown,
    #[serde(rename = "ROUND_HALF_EVEN")]
    HalfEven,
    #[serde(rename = "ROUND_DOWN")]
    Down,
    #[serde(rename = "ROUND_UP")]
    Up,
}

impl Rounding {
    pub fn strategy(self) -> RoundingStrategy {
        match self {
            Rounding::HalfUp => RoundingStrategy::MidpointAwayFromZero,
            Rounding::HalfDown => RoundingStrategy::MidpointTowardZero,
            Rounding::HalfEven => RoundingStrategy::MidpointNearestEven,
            Rounding::Down => RoundingStrategy::ToZero,
            Rounding::Up => RoundingStrategy::AwayFromZero,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PriceBasis {
    Bid,
    Mid,
    Last,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WallReference {
    /// "The largest value within 2%" is the largest positive value.
    PositiveOnly,
    /// The largest absolute value, positive or negative.
    Absolute,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WallTrigger {
    /// The underlying trades at or through the wall price.
    Touch,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlackoutEdge {
    /// A release exactly 15 minutes away still blocks entry.
    Inclusive,
    Exclusive,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum RrUnchanged {
    Long,
    Short,
    NoPosition,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub window_membership: WindowMembership,
    pub late_check: LateCheck,
    pub candle_direction: CandleDirection,
    pub strike_rounding: Rounding,
    pub premium_basis: PriceBasis,
    pub exit_limit_price: PriceBasis,
    pub ticket_price_rounding: Rounding,
    pub wall_reference: WallReference,
    pub wall_trigger: WallTrigger,
    pub blackout_edge: BlackoutEdge,
    /// ET time at which the runner (and anything still open) is exited.
    pub runner_exit_time: NaiveTime,
    pub overnight_rr_unchanged: RrUnchanged,
    /// Names of settings nio has confirmed. Everything else is a placeholder.
    pub confirmed: BTreeSet<String>,
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            window_membership: WindowMembership::CloseInside,
            late_check: LateCheck::LastCompleted,
            candle_direction: CandleDirection::CloseVsOpen,
            strike_rounding: Rounding::HalfUp,
            premium_basis: PriceBasis::Bid,
            exit_limit_price: PriceBasis::Bid,
            ticket_price_rounding: Rounding::HalfUp,
            wall_reference: WallReference::PositiveOnly,
            wall_trigger: WallTrigger::Touch,
            blackout_edge: BlackoutEdge::Inclusive,
            runner_exit_time: NaiveTime::from_hms_opt(15, 55, 0).expect("valid time"),
            overnight_rr_unchanged: RrUnchanged::NoPosition,
            confirmed: BTreeSet::new(),
        }
    }
}

fn enum_name<T: Serialize>(value: &T) -> String {
    match serde_json::to_value(value) {
        Ok(serde_json::Value::String(s)) => s,
        Ok(other) => other.to_string(),
        Err(_) => String::new(),
    }
}

impl Settings {
    /// Mark settings as confirmed by nio. Unknown names are an error.
    pub fn confirm(mut self, names: &[&str]) -> Result<Settings, String> {
        for name in names {
            if !QUESTIONS.iter().any(|(n, _, _)| n == name) {
                return Err(format!("unknown setting: {name}"));
            }
            self.confirmed.insert((*name).to_string());
        }
        Ok(self)
    }

    pub fn all_confirmed(&self) -> bool {
        QUESTIONS.iter().all(|(n, _, _)| self.confirmed.contains(*n))
    }

    fn value_of(&self, name: &str) -> String {
        match name {
            "window_membership" => enum_name(&self.window_membership),
            "late_check" => enum_name(&self.late_check),
            "candle_direction" => enum_name(&self.candle_direction),
            "strike_rounding" => enum_name(&self.strike_rounding),
            "premium_basis" => enum_name(&self.premium_basis),
            "exit_limit_price" => enum_name(&self.exit_limit_price),
            "ticket_price_rounding" => enum_name(&self.ticket_price_rounding),
            "wall_reference" => enum_name(&self.wall_reference),
            "wall_trigger" => enum_name(&self.wall_trigger),
            "blackout_edge" => enum_name(&self.blackout_edge),
            "runner_exit_time" => self.runner_exit_time.format("%H:%M").to_string(),
            "overnight_rr_unchanged" => enum_name(&self.overnight_rr_unchanged),
            _ => String::new(),
        }
    }

    /// Settings as recorded on every Signal: value, question, confirmed.
    pub fn snapshot(&self) -> BTreeMap<String, SettingRecord> {
        QUESTIONS
            .iter()
            .map(|(name, question, _)| {
                (
                    (*name).to_string(),
                    SettingRecord {
                        value: self.value_of(name),
                        question: (*question).to_string(),
                        confirmed: self.confirmed.contains(*name),
                    },
                )
            })
            .collect()
    }
}
