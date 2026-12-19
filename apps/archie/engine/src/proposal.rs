//! Build the ticket (Proposal) nio sees for an ENTER signal.

use crate::contracts::*;
use crate::position::{protective_stop, ticket_price};
use crate::rules::{c1_premium_gain, sha256_hex, CONTRACTS_PER_TICKER};
use crate::settings::Settings;
use chrono::{DateTime, NaiveDate, Utc};
use rust_decimal::prelude::ToPrimitive;
use rust_decimal::Decimal;
use std::collections::BTreeMap;

/// OCC option symbol, the form Schwab uses, e.g. `SPY   261215C00702000`.
pub fn occ_symbol(ticker: &str, expiry: NaiveDate, right: Right, strike: Decimal) -> String {
    let thousandths = (strike * Decimal::from(1000)).trunc().to_i64().unwrap_or(0);
    format!("{:<6}{}{}{:08}", ticker, expiry.format("%y%m%d"), right.letter(), thousandths)
}

pub fn proposal_id(signal_id: &str, ticker: &str, kind: ProposalKind) -> String {
    let kind = serde_json::to_value(kind).ok().and_then(|v| v.as_str().map(String::from)).unwrap_or_default();
    sha256_hex(&format!("{signal_id}|{ticker}|{kind}"))[..20].to_string()
}

#[derive(Debug, PartialEq, Eq)]
pub enum ProposalError {
    NotAnEntry,
    MissingQuote(String),
    WrongContract { ticker: String, quoted: String, expected: String },
}

/// One ENTRY proposal per leg: BUY 2 LIMIT at the live ask, with the protective
/// stop and the C1 plan estimated from that ask (the stop is re-computed from
/// the actual fill once it arrives).
pub fn entry_proposals(
    signal: &Signal,
    quotes: &BTreeMap<String, OptionQuote>,
    walls: &BTreeMap<String, (Option<Decimal>, Option<DateTime<Utc>>)>,
    settings: &Settings,
) -> Result<Vec<Proposal>, ProposalError> {
    if signal.decision != Decision::Enter {
        return Err(ProposalError::NotAnEntry);
    }
    let mut out = Vec::new();
    for leg in &signal.legs {
        let quote = quotes.get(&leg.ticker).ok_or_else(|| ProposalError::MissingQuote(leg.ticker.clone()))?;
        let occ = occ_symbol(&leg.ticker, leg.expiry, leg.right, leg.strike);
        if quote.contract != occ {
            return Err(ProposalError::WrongContract { ticker: leg.ticker.clone(), quoted: quote.contract.clone(), expected: occ });
        }
        let (stop, limit) = protective_stop(quote.ask, settings);
        let (wall, wall_at) = walls.get(&leg.ticker).cloned().unwrap_or((None, None));
        out.push(Proposal {
            proposal_id: proposal_id(&signal.signal_id, &leg.ticker, ProposalKind::Entry),
            signal_id: signal.signal_id.clone(),
            kind: ProposalKind::Entry,
            ticker: leg.ticker.clone(),
            legs: vec![ProposalLeg {
                symbol: occ,
                side: Side::Buy,
                open_close: OpenClose::Open,
                quantity: CONTRACTS_PER_TICKER,
                order_type: OrderType::Limit,
                limit: quote.ask,
                stop: None,
            }],
            quote: quote.clone(),
            protective_stop: Some(ProtectiveStop { quantity: CONTRACTS_PER_TICKER, stop, limit }),
            c1_plan: Some(C1Plan {
                wall_price: wall,
                gamma_snapshot_at: wall_at,
                premium_target: ticket_price(quote.ask * (Decimal::ONE + c1_premium_gain()), settings),
            }),
        });
    }
    Ok(out)
}
