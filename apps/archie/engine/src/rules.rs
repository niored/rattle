//! Archie's frozen morning 0DTE rules, as pure functions.
//!
//! Source: nio's handoff "Archie: Architect 0DTE system handoff" (Dec 19,
//! 2026), section "Strategy rules (frozen for the paper test)". Nothing here
//! reads the clock, the network, randomness, the environment or files. Points
//! the handoff leaves open come from [`Settings`] and are recorded on every
//! Signal.

use crate::contracts::*;
use crate::settings::{BlackoutEdge, CandleDirection, LateCheck, Settings, WallReference, WindowMembership};
use crate::time::{et_to_utc, hm, to_et};
use chrono::{DateTime, Duration, NaiveDate, NaiveTime, Utc};
use rust_decimal::Decimal;
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

pub const RULES_VERSION: &str = "archie-morning-0dte/frozen-2026-12-14";

// "First completed 3-minute SPY candle (anchored at 9:30)"
pub fn session_open() -> NaiveTime {
    hm(9, 30)
}
pub fn session_close() -> NaiveTime {
    hm(16, 0)
}
pub const CANDLE_MINUTES: i64 = 3;

// "Watch windows (ET): 9:30-9:49, 9:50-10:19, 10:20-10:50, 10:59-11:30, one
//  check at 13:59. No new entries at or after 14:00"
pub fn windows() -> [(Window, NaiveTime, NaiveTime); 4] {
    [
        (Window::W1, hm(9, 30), hm(9, 49)),
        (Window::W2, hm(9, 50), hm(10, 19)),
        (Window::W3, hm(10, 20), hm(10, 50)),
        (Window::W4, hm(10, 59), hm(11, 30)),
    ]
}
pub fn late_check_at() -> NaiveTime {
    hm(13, 59)
}
pub fn no_new_entries_from() -> NaiveTime {
    hm(14, 0)
}

// "No entry 15 min either side of a high-impact US release; on FOMC days no
//  entries from 13:45"
pub const BLACKOUT_MINUTES: i64 = 15;
pub fn fomc_cutoff() -> NaiveTime {
    hm(13, 45)
}

// "2x SPY and 2x QQQ 0DTE"
pub const CONTRACTS_PER_TICKER: u32 = 2;

// C1: "first significant positive Skylit gamma wall in the trade direction
//  (>=0.25% away; significant = >=10% of the largest value within 2%) or at
//  +40% premium, whichever comes first"
pub fn wall_min_distance() -> Decimal {
    Decimal::new(25, 4)
}
pub fn wall_significance() -> Decimal {
    Decimal::new(10, 2)
}
pub fn wall_reference_band() -> Decimal {
    Decimal::new(2, 2)
}
pub fn c1_premium_gain() -> Decimal {
    Decimal::new(40, 2)
}

// "Stop: Premium at or below 50% of entry". Ticket: "stop at 50% of entry,
//  limit at 45%"
pub fn stop_fraction() -> Decimal {
    Decimal::new(50, 2)
}
pub fn stop_limit_fraction() -> Decimal {
    Decimal::new(45, 2)
}

// ---------------------------------------------------------------------------
// Bias

/// BULLISH = VIX below the pivot AND SPY and QQQ both green vs prior close.
/// BEARISH = VIX at or above the pivot AND SPY and QQQ both red.
/// Anything else = MIXED.
pub fn bias(
    vix: Decimal,
    vix_pivot: Decimal,
    spy_last: Decimal,
    spy_prior_close: Decimal,
    qqq_last: Decimal,
    qqq_prior_close: Decimal,
) -> Bias {
    let both_green = spy_last > spy_prior_close && qqq_last > qqq_prior_close;
    let both_red = spy_last < spy_prior_close && qqq_last < qqq_prior_close;
    if vix < vix_pivot && both_green {
        Bias::Bullish
    } else if vix >= vix_pivot && both_red {
        Bias::Bearish
    } else {
        Bias::Mixed
    }
}

// ---------------------------------------------------------------------------
// Candles and windows

/// Completed 3-minute candles anchored at 9:30 ET, built from 1-minute bars.
/// A candle is completed only when all three of its 1-minute bars are present.
pub fn three_minute_candles(bars: &[Bar], symbol: &str, session_date: NaiveDate) -> Vec<Candle> {
    let open = et_to_utc(session_date, session_open());
    let close = et_to_utc(session_date, session_close());
    let mut buckets: BTreeMap<i64, [Option<&Bar>; 3]> = BTreeMap::new();
    for bar in bars {
        if bar.symbol != symbol || bar.start < open || bar.start >= close {
            continue;
        }
        let seconds = (bar.start - open).num_seconds();
        if seconds % 60 != 0 || (bar.start - open).subsec_nanos() != 0 {
            continue; // not on a minute boundary
        }
        let minutes = seconds / 60;
        let slot = buckets.entry(minutes / CANDLE_MINUTES).or_insert([None, None, None]);
        slot[(minutes % CANDLE_MINUTES) as usize] = Some(bar);
    }
    let mut candles = Vec::new();
    for (index, parts) in buckets {
        let [Some(a), Some(b), Some(c)] = parts else { continue };
        let start = open + Duration::minutes(index * CANDLE_MINUTES);
        candles.push(Candle {
            start,
            end: start + Duration::minutes(CANDLE_MINUTES),
            open: a.open,
            high: a.high.max(b.high).max(c.high),
            low: a.low.min(b.low).min(c.low),
            close: c.close,
        });
    }
    candles
}

/// End of the last 3-minute candle completed by the 13:59 check.
pub fn late_check_candle_end(session_date: NaiveDate) -> DateTime<Utc> {
    let open = et_to_utc(session_date, session_open());
    let check = et_to_utc(session_date, late_check_at());
    let steps = (check - open).num_seconds() / (CANDLE_MINUTES * 60);
    open + Duration::minutes(steps * CANDLE_MINUTES)
}

/// The watch window a candle is judged in, or None if it is not judged.
pub fn window_for(candle: &Candle, session_date: NaiveDate, settings: &Settings) -> Option<Window> {
    let end_et = to_et(candle.end);
    if end_et.date() != session_date || end_et.time() >= no_new_entries_from() {
        return None;
    }
    if settings.late_check == LateCheck::LastCompleted && candle.end == late_check_candle_end(session_date) {
        return Some(Window::LateCheck);
    }
    let moment = match settings.window_membership {
        WindowMembership::CloseInside => end_et,
        WindowMembership::StartInside => to_et(candle.start),
    };
    let t = moment.time();
    windows()
        .into_iter()
        .find(|(_, start, end)| *start <= t && t <= *end)
        .map(|(window, _, _)| window)
}

pub fn candle_in_direction(candle: &Candle, direction: Bias, previous: Option<&Candle>, settings: &Settings) -> bool {
    let reference = match settings.candle_direction {
        CandleDirection::CloseVsOpen => candle.open,
        CandleDirection::CloseVsPriorCandle => match previous {
            Some(p) => p.close,
            None => return false,
        },
    };
    match direction {
        Bias::Bullish => candle.close > reference,
        Bias::Bearish => candle.close < reference,
        Bias::Mixed => false,
    }
}

// ---------------------------------------------------------------------------
// News blackout

pub fn in_news_blackout(at: DateTime<Utc>, events: &[CalendarEvent], settings: &Settings) -> bool {
    let window = Duration::minutes(BLACKOUT_MINUTES);
    events.iter().any(|e| {
        let gap = (at - e.at).abs();
        e.high_impact
            && match settings.blackout_edge {
                BlackoutEdge::Inclusive => gap <= window,
                BlackoutEdge::Exclusive => gap < window,
            }
    })
}

pub fn after_fomc_cutoff(at: DateTime<Utc>, events: &[CalendarEvent]) -> bool {
    let at_et = to_et(at);
    let fomc_today = events.iter().any(|e| e.fomc && to_et(e.at).date() == at_et.date());
    fomc_today && at_et.time() >= fomc_cutoff()
}

// ---------------------------------------------------------------------------
// Strike and C1 wall

/// "strike = price at entry rounded to $1".
pub fn strike(price: Decimal, settings: &Settings) -> Decimal {
    price.round_dp_with_strategy(0, settings.strike_rounding.strategy())
}

/// First significant positive gamma wall in the trade direction, or None.
/// Significant = at least 10% of the largest value within 2% of price; the
/// wall must be at least 0.25% away from price.
pub fn c1_wall(snapshot: Option<&GammaSnapshot>, price: Decimal, direction: Bias, settings: &Settings) -> Option<Decimal> {
    let snapshot = snapshot?;
    if direction == Bias::Mixed {
        return None;
    }
    let band = wall_reference_band() * price;
    let reference = snapshot
        .levels
        .iter()
        .filter(|lv| (lv.strike - price).abs() <= band)
        .filter_map(|lv| match settings.wall_reference {
            WallReference::PositiveOnly => (lv.value > Decimal::ZERO).then_some(lv.value),
            WallReference::Absolute => Some(lv.value.abs()),
        })
        .max()?;
    let threshold = wall_significance() * reference;
    let one = Decimal::ONE;
    snapshot
        .levels
        .iter()
        .filter(|lv| match direction {
            Bias::Bullish => lv.strike >= price * (one + wall_min_distance()),
            _ => lv.strike <= price * (one - wall_min_distance()),
        })
        .filter(|lv| lv.value > Decimal::ZERO && lv.value >= threshold)
        .min_by_key(|lv| (lv.strike - price).abs())
        .map(|lv| lv.strike)
}

// ---------------------------------------------------------------------------
// Decision

fn close_at(bars: &[Bar], symbol: &str, candle_end: DateTime<Utc>) -> Option<Decimal> {
    let minute = candle_end - Duration::minutes(1);
    bars.iter().find(|b| b.symbol == symbol && b.start == minute).map(|b| b.close)
}

pub fn canonical_json<T: Serialize>(value: &T) -> String {
    // serde_json's default Map is a BTreeMap, so keys come out sorted.
    let v = serde_json::to_value(value).expect("contracts serialize");
    serde_json::to_string(&v).expect("json")
}

pub fn sha256_hex(text: &str) -> String {
    Sha256::digest(text.as_bytes()).iter().map(|b| format!("{b:02x}")).collect()
}

pub fn utc_text(moment: DateTime<Utc>) -> String {
    moment.format("%Y-%m-%dT%H:%M:%SZ").to_string()
}

pub fn inputs_digest(inputs: &SessionInputs, settings: &Settings, rules_version: &str) -> String {
    #[derive(Serialize)]
    struct Payload<'a> {
        inputs: &'a SessionInputs,
        settings: BTreeMap<String, SettingRecord>,
        rules_version: &'a str,
    }
    sha256_hex(&canonical_json(&Payload { inputs, settings: settings.snapshot(), rules_version }))
}

pub fn signal_id(session_date: NaiveDate, rules_version: &str, evaluated_at: DateTime<Utc>) -> String {
    let key = format!("{}|{}|\"{}\"", session_date.format("%Y-%m-%d"), rules_version, utc_text(evaluated_at));
    sha256_hex(&key)[..20].to_string()
}

/// One Signal per judged 3-minute candle; at most one ENTER per session.
pub fn decide(inputs: &SessionInputs, settings: &Settings, rules_version: &str) -> Vec<Signal> {
    let session_date = inputs.session_date;
    let bars = &inputs.bars;
    let candles = three_minute_candles(bars, "SPY", session_date);
    let digest = inputs_digest(inputs, settings, rules_version);
    let snapshot = settings.snapshot();
    let plan = inputs.plan.as_ref();
    let mut signals = Vec::new();
    let mut entered = false;
    let mut previous: Option<&Candle> = None;
    for candle in &candles {
        let Some(window) = window_for(candle, session_date, settings) else {
            previous = Some(candle);
            continue;
        };
        let at = candle.end;
        let vix = close_at(bars, "VIX", at);
        let spy_last = candle.close;
        let qqq_last = close_at(bars, "QQQ", at);
        let pivot = plan.map(|p| p.vix_pivot);
        let day_bias = match (pivot, vix, qqq_last) {
            (Some(p), Some(v), Some(q)) => bias(v, p, spy_last, inputs.spy_prior_close, q, inputs.qqq_prior_close),
            _ => Bias::Mixed,
        };

        let reason = if plan.is_none() {
            Reason::PlanMissing
        } else if plan.map(|p| p.plan_date) != Some(session_date) {
            Reason::PlanStale
        } else if vix.is_none() || qqq_last.is_none() {
            Reason::MissingData
        } else if entered {
            Reason::AlreadyTraded
        } else if day_bias == Bias::Mixed {
            Reason::MixedBias
        } else if !candle_in_direction(candle, day_bias, previous, settings) {
            Reason::CandleAgainstBias
        } else if in_news_blackout(at, &inputs.calendar, settings) {
            Reason::NewsBlackout
        } else if after_fomc_cutoff(at, &inputs.calendar) {
            Reason::FomcCutoff
        } else {
            Reason::None
        };

        let mut legs = Vec::new();
        if reason == Reason::None {
            entered = true;
            let right = if day_bias == Bias::Bullish { Right::Call } else { Right::Put };
            let qqq = qqq_last.expect("checked above");
            legs.push(Leg { ticker: "SPY".into(), underlying_price: spy_last, strike: strike(spy_last, settings), right, expiry: session_date });
            legs.push(Leg { ticker: "QQQ".into(), underlying_price: qqq, strike: strike(qqq, settings), right, expiry: session_date });
        }
        signals.push(Signal {
            signal_id: signal_id(session_date, rules_version, at),
            rules_version: rules_version.to_string(),
            inputs_digest: digest.clone(),
            session_date,
            evaluated_at: at,
            window,
            bias: day_bias,
            vix,
            vix_pivot: pivot,
            spy_last: Some(spy_last),
            spy_prior_close: inputs.spy_prior_close,
            qqq_last,
            qqq_prior_close: inputs.qqq_prior_close,
            candle: candle.clone(),
            decision: if reason == Reason::None { Decision::Enter } else { Decision::NoEntry },
            reason,
            legs,
            settings: snapshot.clone(),
        });
        previous = Some(candle);
    }
    signals
}

/// The session's ENTER signal, if any.
pub fn entry(signals: &[Signal]) -> Option<&Signal> {
    signals.iter().find(|s| s.decision == Decision::Enter)
}
