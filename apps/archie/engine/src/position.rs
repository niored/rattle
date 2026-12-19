//! Position rules for one ticker's 2 contracts: C1, runner (C2) and stop.
//!
//! Handoff rules:
//! - C1 is sold at the first significant gamma wall in the trade direction or
//!   at +40% premium, whichever comes first.
//! - C2 (runner) is held to the close.
//! - Premium at or below 50% of entry: everything still open is closed.
//!
//! Order tickets:
//! - Entry: BUY 2 LIMIT at the live ask, then SELL 2 STOP-LIMIT, stop at 50%
//!   of entry, limit at 45%.
//! - At C1: cancel the 2-lot stop, SELL 1 LIMIT, re-place a 1-lot stop-limit
//!   for the runner.
//!
//! [`step`] is a pure function: (state, tick) -> (new state, instructions).

use crate::contracts::{Bias, OptionQuote, OrderType, ProposalKind};
use crate::rules::{c1_premium_gain, stop_fraction, stop_limit_fraction, CONTRACTS_PER_TICKER};
use crate::settings::{PriceBasis, Settings};
use crate::time::to_et;
use chrono::{DateTime, Utc};
use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Action {
    Buy,
    Sell,
    Cancel,
    /// The resting broker stop-limit is what executes a stop; the engine only
    /// records that the rule's condition was met.
    StopConditionMet,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Status {
    Open,
    Closed,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum C1Reason {
    Wall,
    #[serde(rename = "PREMIUM_40")]
    Premium40,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum ExitReason {
    Stop,
    Close,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Instruction {
    pub at: DateTime<Utc>,
    pub kind: ProposalKind,
    pub action: Action,
    pub quantity: u32,
    pub order_type: Option<OrderType>,
    pub limit: Option<Decimal>,
    pub stop: Option<Decimal>,
    pub note: String,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Tick {
    pub at: DateTime<Utc>,
    pub underlying: Decimal,
    pub quote: OptionQuote,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct PositionState {
    pub ticker: String,
    pub contract: String,
    pub direction: Bias,
    pub entry_premium: Decimal,
    pub open_quantity: u32,
    pub wall: Option<Decimal>,
    pub status: Status,
    pub c1_reason: Option<C1Reason>,
    pub exit_reason: Option<ExitReason>,
}

/// Round a ticket price to the $0.01 tick (Q6).
pub fn ticket_price(value: Decimal, settings: &Settings) -> Decimal {
    value.round_dp_with_strategy(2, settings.ticket_price_rounding.strategy())
}

fn price(quote: &OptionQuote, basis: PriceBasis) -> Option<Decimal> {
    match basis {
        PriceBasis::Bid => Some(quote.bid),
        PriceBasis::Mid => Some((quote.bid + quote.ask) / Decimal::TWO),
        PriceBasis::Last => quote.last,
    }
}

/// The option price judged for +40% and the 50% stop (Q6).
pub fn premium_mark(quote: &OptionQuote, settings: &Settings) -> Option<Decimal> {
    price(quote, settings.premium_basis)
}

/// Limit price for the C1 sale and the runner exit (Q6).
pub fn exit_limit(quote: &OptionQuote, settings: &Settings) -> Decimal {
    ticket_price(price(quote, settings.exit_limit_price).unwrap_or(quote.bid), settings)
}

/// (stop, limit) for the SELL STOP-LIMIT: 50% and 45% of entry.
pub fn protective_stop(entry_premium: Decimal, settings: &Settings) -> (Decimal, Decimal) {
    (
        ticket_price(entry_premium * stop_fraction(), settings),
        ticket_price(entry_premium * stop_limit_fraction(), settings),
    )
}

/// BUY 2 LIMIT at the live ask.
pub fn entry_instruction(at: DateTime<Utc>, ask: Decimal) -> Instruction {
    Instruction {
        at,
        kind: ProposalKind::Entry,
        action: Action::Buy,
        quantity: CONTRACTS_PER_TICKER,
        order_type: Some(OrderType::Limit),
        limit: Some(ask),
        stop: None,
        note: String::new(),
    }
}

/// After the entry fill: SELL 2 STOP-LIMIT at 50% / 45% of entry.
pub fn open_position(
    ticker: &str,
    contract: &str,
    direction: Bias,
    fill_price: Decimal,
    filled_at: DateTime<Utc>,
    wall: Option<Decimal>,
    settings: &Settings,
) -> Result<(PositionState, Vec<Instruction>), String> {
    if direction == Bias::Mixed {
        return Err("a position needs a BULLISH or BEARISH direction".into());
    }
    let (stop, limit) = protective_stop(fill_price, settings);
    let state = PositionState {
        ticker: ticker.into(),
        contract: contract.into(),
        direction,
        entry_premium: fill_price,
        open_quantity: CONTRACTS_PER_TICKER,
        wall,
        status: Status::Open,
        c1_reason: None,
        exit_reason: None,
    };
    let protective = Instruction {
        at: filled_at,
        kind: ProposalKind::Entry,
        action: Action::Sell,
        quantity: CONTRACTS_PER_TICKER,
        order_type: Some(OrderType::StopLimit),
        limit: Some(limit),
        stop: Some(stop),
        note: "protective stop".into(),
    };
    Ok((state, vec![protective]))
}

fn wall_reached(state: &PositionState, underlying: Decimal) -> bool {
    match (state.wall, state.direction) {
        (Some(wall), Bias::Bullish) => underlying >= wall,
        (Some(wall), Bias::Bearish) => underlying <= wall,
        _ => false,
    }
}

pub fn step(state: &PositionState, tick: &Tick, settings: &Settings) -> (PositionState, Vec<Instruction>) {
    let mut state = state.clone();
    if state.status == Status::Closed {
        return (state, Vec::new());
    }
    let mark = premium_mark(&tick.quote, settings);
    let at = tick.at;
    let (stop, limit) = protective_stop(state.entry_premium, settings);
    let instruction = |kind, action, quantity, order_type, limit: Option<Decimal>, stop: Option<Decimal>, note: &str| Instruction {
        at,
        kind,
        action,
        quantity,
        order_type,
        limit,
        stop,
        note: note.to_string(),
    };

    // Stop: premium at or below 50% of entry closes everything still open.
    if let Some(m) = mark {
        if m <= state.entry_premium * stop_fraction() {
            let qty = state.open_quantity;
            state.open_quantity = 0;
            state.status = Status::Closed;
            state.exit_reason = Some(ExitReason::Stop);
            let out = instruction(ProposalKind::StopExit, Action::StopConditionMet, qty, Some(OrderType::StopLimit),
                Some(limit), Some(stop), "premium at or below 50% of entry");
            return (state, vec![out]);
        }
    }

    let mut out = Vec::new();
    // C1: first gamma wall or +40% premium, whichever comes first.
    if state.open_quantity == CONTRACTS_PER_TICKER {
        let wall_hit = wall_reached(&state, tick.underlying);
        let premium_hit = mark.is_some_and(|m| m >= state.entry_premium * (Decimal::ONE + c1_premium_gain()));
        if wall_hit || premium_hit {
            let reason = if wall_hit { C1Reason::Wall } else { C1Reason::Premium40 };
            let note = if wall_hit { "C1 at WALL" } else { "C1 at PREMIUM_40" };
            out.push(instruction(ProposalKind::C1Sell, Action::Cancel, CONTRACTS_PER_TICKER, Some(OrderType::StopLimit),
                Some(limit), Some(stop), "cancel the 2-lot stop"));
            out.push(instruction(ProposalKind::C1Sell, Action::Sell, 1, Some(OrderType::Limit),
                Some(exit_limit(&tick.quote, settings)), None, note));
            out.push(instruction(ProposalKind::C1Sell, Action::Sell, 1, Some(OrderType::StopLimit),
                Some(limit), Some(stop), "re-place a 1-lot stop-limit for the runner"));
            state.open_quantity = 1;
            state.c1_reason = Some(reason);
        }
    }

    // Runner: held to the close; exit ticket at the runner exit time (Q11).
    if to_et(at).time() >= settings.runner_exit_time && state.open_quantity > 0 {
        let qty = state.open_quantity;
        out.push(instruction(ProposalKind::RunnerExit, Action::Cancel, qty, Some(OrderType::StopLimit),
            Some(limit), Some(stop), "cancel the resting stop"));
        out.push(instruction(ProposalKind::RunnerExit, Action::Sell, qty, Some(OrderType::Limit),
            Some(exit_limit(&tick.quote, settings)), None, "runner held to the close"));
        state.open_quantity = 0;
        state.status = Status::Closed;
        state.exit_reason = Some(ExitReason::Close);
    }
    (state, out)
}
