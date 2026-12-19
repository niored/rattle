//! US Eastern time without a time-zone database.
//!
//! US daylight saving time (rules in force since 2007): from the second Sunday
//! of March at 2:00 local (07:00 UTC) to the first Sunday of November at 2:00
//! local (06:00 UTC). Written by hand so the engine stays a pure function of
//! its inputs, and ports directly to Rattle.

use chrono::{DateTime, Datelike, Duration, NaiveDate, NaiveDateTime, NaiveTime, TimeZone, Utc};

fn nth_sunday(year: i32, month: u32, n: u32) -> NaiveDate {
    let first = NaiveDate::from_ymd_opt(year, month, 1).expect("valid date");
    let to_sunday = (7 - first.weekday().num_days_from_sunday()) % 7;
    first + Duration::days(i64::from(to_sunday + 7 * (n - 1)))
}

fn utc_at(date: NaiveDate, hour: u32) -> DateTime<Utc> {
    Utc.from_utc_datetime(&date.and_hms_opt(hour, 0, 0).expect("valid time"))
}

/// Hours to add to UTC to get Eastern time: -4 in daylight time, else -5.
pub fn et_offset_hours(moment: DateTime<Utc>) -> i64 {
    let year = moment.year();
    let starts = utc_at(nth_sunday(year, 3, 2), 7);
    let ends = utc_at(nth_sunday(year, 11, 1), 6);
    if moment >= starts && moment < ends {
        -4
    } else {
        -5
    }
}

/// Eastern wall-clock date and time of a UTC moment.
pub fn to_et(moment: DateTime<Utc>) -> NaiveDateTime {
    moment.naive_utc() + Duration::hours(et_offset_hours(moment))
}

/// The UTC moment of an Eastern wall-clock time (not valid inside the 2:00
/// to 3:00 hour on the morning clocks change, which Archie never uses).
pub fn et_to_utc(date: NaiveDate, at: NaiveTime) -> DateTime<Utc> {
    let local = date.and_time(at);
    let daylight = Utc.from_utc_datetime(&(local + Duration::hours(4)));
    if et_offset_hours(daylight) == -4 {
        daylight
    } else {
        Utc.from_utc_datetime(&(local + Duration::hours(5)))
    }
}

pub fn hm(hour: u32, minute: u32) -> NaiveTime {
    NaiveTime::from_hms_opt(hour, minute, 0).expect("valid time")
}

