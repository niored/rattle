//! Overnight stock leg (paper only).
//!
//! Handoff: decided at 15:25 ET separately for SPY and QQQ: if SVX9 (adjusted
//! 9-day IV) > SVX30 -> LONG; otherwise SHORT if the 30-day 25-delta risk
//! reversal rose vs the prior close, LONG if it fell. Paper size 100 + 100
//! shares (also tracked at 25 + 25); exit 10:00 ET next session.

use crate::contracts::OvernightDirection;
use crate::settings::{RrUnchanged, Settings};
use crate::time::hm;
use chrono::NaiveTime;
use rust_decimal::Decimal;

pub fn decided_at() -> NaiveTime {
    hm(15, 25)
}
pub fn exit_at() -> NaiveTime {
    hm(10, 0)
}
pub const PAPER_SHARES: [u32; 2] = [100, 25];

pub fn overnight_signal(
    svx9: Decimal,
    svx30: Decimal,
    rr25_today: Decimal,
    rr25_prior_close: Decimal,
    settings: &Settings,
) -> OvernightDirection {
    if svx9 > svx30 {
        OvernightDirection::Long
    } else if rr25_today > rr25_prior_close {
        OvernightDirection::Short
    } else if rr25_today < rr25_prior_close {
        OvernightDirection::Long
    } else {
        match settings.overnight_rr_unchanged {
            RrUnchanged::Long => OvernightDirection::Long,
            RrUnchanged::Short => OvernightDirection::Short,
            RrUnchanged::NoPosition => OvernightDirection::NoPosition,
        }
    }
}
