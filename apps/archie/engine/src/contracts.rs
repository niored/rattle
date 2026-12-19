//! Shared contracts for the Archie service.
//!
//! Prices and money are `Decimal` (serialized as strings); times are UTC
//! `DateTime<Utc>` (serialized as RFC 3339 with `Z`). The rules engine reads
//! these records and nothing else.

use chrono::{DateTime, NaiveDate, Utc};
use rust_decimal::Decimal;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Bias {
    #[serde(rename = "BULLISH")]
    Bullish,
    #[serde(rename = "BEARISH")]
    Bearish,
    #[serde(rename = "MIXED")]
    Mixed,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Right {
    #[serde(rename = "C")]
    Call,
    #[serde(rename = "P")]
    Put,
}

impl Right {
    pub fn letter(self) -> char {
        match self {
            Right::Call => 'C',
            Right::Put => 'P',
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Decision {
    Enter,
    NoEntry,
}

/// Why a candle did not produce an entry (`None` when it did).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Reason {
    None,
    PlanMissing,
    PlanStale,
    MissingData,
    AlreadyTraded,
    MixedBias,
    CandleAgainstBias,
    NewsBlackout,
    FomcCutoff,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Window {
    /// 9:30-9:49 ET
    W1,
    /// 9:50-10:19 ET
    W2,
    /// 10:20-10:50 ET
    W3,
    /// 10:59-11:30 ET
    W4,
    /// The one check at 13:59 ET
    #[serde(rename = "LATE_CHECK")]
    LateCheck,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum OvernightDirection {
    Long,
    Short,
    NoPosition,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum ProposalKind {
    Entry,
    C1Sell,
    RunnerExit,
    StopExit,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum Side {
    Buy,
    Sell,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum OpenClose {
    Open,
    Close,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum OrderType {
    Limit,
    StopLimit,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum OrderMode {
    /// Schwab previewOrder only; nothing is placed.
    Preflight,
    Live,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum OrderEventKind {
    Created,
    PreflightOk,
    PreflightRejected,
    Submitted,
    Acknowledged,
    PartialFill,
    Filled,
    Cancelled,
    Rejected,
}

// ---------------------------------------------------------------------------
// Inputs

/// The Architect's pre-market plan for one session.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Plan {
    pub plan_date: NaiveDate,
    pub vix_pivot: Decimal,
    #[serde(default)]
    pub levels: Vec<Decimal>,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub entered_by: String,
    #[serde(default)]
    pub entered_at: Option<DateTime<Utc>>,
}

/// One 1-minute bar; `start` is the bar's opening minute.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Bar {
    pub symbol: String,
    pub start: DateTime<Utc>,
    pub open: Decimal,
    pub high: Decimal,
    pub low: Decimal,
    pub close: Decimal,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct OptionQuote {
    pub contract: String,
    pub bid: Decimal,
    pub ask: Decimal,
    pub at: DateTime<Utc>,
    #[serde(default)]
    pub last: Option<Decimal>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct GammaLevel {
    pub strike: Decimal,
    pub value: Decimal,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct GammaSnapshot {
    pub symbol: String,
    pub at: DateTime<Utc>,
    pub levels: Vec<GammaLevel>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CalendarEvent {
    pub at: DateTime<Utc>,
    pub title: String,
    pub high_impact: bool,
    #[serde(default)]
    pub fomc: bool,
}

/// Everything the engine may read for one morning session.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SessionInputs {
    pub session_date: NaiveDate,
    pub plan: Option<Plan>,
    pub spy_prior_close: Decimal,
    pub qqq_prior_close: Decimal,
    pub bars: Vec<Bar>,
    #[serde(default)]
    pub calendar: Vec<CalendarEvent>,
}

// ---------------------------------------------------------------------------
// Signal

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Candle {
    pub start: DateTime<Utc>,
    pub end: DateTime<Utc>,
    pub open: Decimal,
    pub high: Decimal,
    pub low: Decimal,
    pub close: Decimal,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Leg {
    pub ticker: String,
    pub underlying_price: Decimal,
    pub strike: Decimal,
    pub right: Right,
    pub expiry: NaiveDate,
}

/// How a setting was recorded on a Signal.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SettingRecord {
    pub value: String,
    pub question: String,
    pub confirmed: bool,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Signal {
    pub signal_id: String,
    pub rules_version: String,
    pub inputs_digest: String,
    pub session_date: NaiveDate,
    pub evaluated_at: DateTime<Utc>,
    pub window: Window,
    pub bias: Bias,
    pub vix: Option<Decimal>,
    pub vix_pivot: Option<Decimal>,
    pub spy_last: Option<Decimal>,
    pub spy_prior_close: Decimal,
    pub qqq_last: Option<Decimal>,
    pub qqq_prior_close: Decimal,
    pub candle: Candle,
    pub decision: Decision,
    pub reason: Reason,
    pub legs: Vec<Leg>,
    pub settings: BTreeMap<String, SettingRecord>,
}

// ---------------------------------------------------------------------------
// Proposal (the ticket shown to nio)

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ProposalLeg {
    /// OCC form, as Schwab uses it, e.g. `SPY   261215C00702000`.
    pub symbol: String,
    pub side: Side,
    pub open_close: OpenClose,
    pub quantity: u32,
    pub order_type: OrderType,
    pub limit: Decimal,
    pub stop: Option<Decimal>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct ProtectiveStop {
    pub quantity: u32,
    pub stop: Decimal,
    pub limit: Decimal,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct C1Plan {
    pub wall_price: Option<Decimal>,
    pub gamma_snapshot_at: Option<DateTime<Utc>>,
    pub premium_target: Decimal,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Proposal {
    pub proposal_id: String,
    pub signal_id: String,
    pub kind: ProposalKind,
    pub ticker: String,
    pub legs: Vec<ProposalLeg>,
    pub quote: OptionQuote,
    pub protective_stop: Option<ProtectiveStop>,
    pub c1_plan: Option<C1Plan>,
}

// ---------------------------------------------------------------------------
// Order

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct OrderEvent {
    pub kind: OrderEventKind,
    pub at: DateTime<Utc>,
    #[serde(default)]
    pub broker_reply: String,
}

/// One order previewed with, or sent to, the broker (Schwab Trader API).
///
/// `order_id` is Archie's own id. `broker_order_id` is Schwab's, read from the
/// Location header of the placement reply; an order that fills instantly may
/// come back without one, and is then found by listing today's orders, never
/// by sending it again. An order with no approval from nio cannot be built:
/// use [`Order::new`], and [`Order::validate`] after deserializing.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Order {
    pub order_id: String,
    pub proposal_id: String,
    pub approval_id: String,
    pub mode: OrderMode,
    pub symbol: String,
    pub side: Side,
    pub open_close: OpenClose,
    pub quantity: u32,
    pub order_type: OrderType,
    pub limit: Decimal,
    pub stop: Option<Decimal>,
    pub tif: String,
    pub broker_order_id: Option<String>,
    pub events: Vec<OrderEvent>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum OrderError {
    NoApproval,
    NoOrderId,
    ZeroQuantity,
    StopLimitWithoutStop,
}

pub struct OrderTicket {
    pub symbol: String,
    pub side: Side,
    pub open_close: OpenClose,
    pub quantity: u32,
    pub order_type: OrderType,
    pub limit: Decimal,
    pub stop: Option<Decimal>,
}

impl Order {
    pub fn new(
        order_id: &str,
        proposal_id: &str,
        approval_id: &str,
        mode: OrderMode,
        ticket: OrderTicket,
    ) -> Result<Order, OrderError> {
        let order = Order {
            order_id: order_id.to_string(),
            proposal_id: proposal_id.to_string(),
            approval_id: approval_id.to_string(),
            mode,
            symbol: ticket.symbol,
            side: ticket.side,
            open_close: ticket.open_close,
            quantity: ticket.quantity,
            order_type: ticket.order_type,
            limit: ticket.limit,
            stop: ticket.stop,
            tif: "DAY".to_string(),
            broker_order_id: None,
            events: Vec::new(),
        };
        order.validate()?;
        Ok(order)
    }

    pub fn validate(&self) -> Result<(), OrderError> {
        if self.approval_id.is_empty() {
            return Err(OrderError::NoApproval);
        }
        if self.order_id.is_empty() {
            return Err(OrderError::NoOrderId);
        }
        if self.quantity == 0 {
            return Err(OrderError::ZeroQuantity);
        }
        if self.order_type == OrderType::StopLimit && self.stop.is_none() {
            return Err(OrderError::StopLimitWithoutStop);
        }
        Ok(())
    }
}
