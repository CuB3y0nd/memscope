//! Verify business reference time against an authorized immutable task entry.

mod input;

use std::sync::LazyLock;

use jiff::Timestamp;
use jiff::civil::Date;
use jiff::tz::{Offset, TimeZone, TimeZoneDatabase};
use memscope_protocol::observation::{BusinessTime, CapturedText};
use serde_json::value::RawValue;

/// Use the locked time zone data instead of differences in host databases.
static TIME_ZONES: LazyLock<TimeZoneDatabase> = LazyLock::new(TimeZoneDatabase::bundled);

/// Check wire bounds and require exactly one selector for each supplied value.
///
/// Whether the selected input actually supports the claim is determined at read.
pub(crate) fn valid_declaration(time: &BusinessTime) -> bool {
    (time.date.is_some() || time.instant.is_some())
        && time.date.as_deref().is_none_or(valid_date)
        && time
            .instant
            .as_deref()
            .is_none_or(|value| instant_fields(value).is_some())
        && time.timezone.as_deref().is_none_or(|zone| {
            !zone.is_empty() && zone.len() <= 64 && !zone.chars().any(char::is_control)
        })
        && components(time).into_iter().all(|(value, pointer)| {
            value.is_some() == pointer.is_some() && pointer.is_none_or(input::valid_pointer)
        })
}

/// Verify only the same authorized task start and its complete captured input.
///
/// Other sources, events, and partial captures leave the claim unverified. No
/// current task state, backend read, or clock participates in the verification.
pub(crate) fn matches_task_input(
    time: &BusinessTime,
    source: &str,
    event_id: &str,
    input: &CapturedText,
) -> bool {
    let CapturedText::Available { text } = input else {
        return false;
    };
    time.basis.source_id == source
        && time.basis.event_id == event_id
        && serde_json::from_str::<&RawValue>(text).is_ok_and(|document| {
            components(time).into_iter().all(|(value, pointer)| {
                pointer.is_none_or(|path| {
                    input::string_at(document, path)
                        .is_some_and(|actual| Some(actual.as_ref()) == value)
                })
            })
        })
        && consistent(time)
}

/// Compare a linked, complete task input field to the exact captured message.
pub(crate) fn matches_message(input: &CapturedText, pointer: &str, message: &str) -> bool {
    let CapturedText::Available { text } = input else {
        return false;
    };
    valid_pointer(pointer)
        && serde_json::from_str::<&RawValue>(text).is_ok_and(|input| {
            input::string_at(input, pointer).is_some_and(|value| value == message)
        })
}

/// Validate a bounded selector into the original task input.
pub(crate) fn valid_pointer(pointer: &str) -> bool {
    input::valid_pointer(pointer)
}

/// Pair each reported component with its original input selector.
fn components(time: &BusinessTime) -> [(Option<&str>, Option<&str>); 3] {
    let fields = &time.basis.fields;
    [
        (time.date.as_deref(), fields.date.as_deref()),
        (time.instant.as_deref(), fields.instant.as_deref()),
        (time.timezone.as_deref(), fields.timezone.as_deref()),
    ]
}

/// Require a real calendar date in `YYYY-MM-DD` form.
pub(crate) fn valid_date(value: &str) -> bool {
    value.len() == 10
        && !value.starts_with("0000")
        && value.bytes().enumerate().all(|(index, byte)| match index {
            4 | 7 => byte == b'-',
            _ => byte.is_ascii_digit(),
        })
        && value.parse::<Date>().is_ok()
}

/// Validate an offset-qualified timestamp and retain its date and written offset.
///
/// The wire format admits exact input independently of the timezone library's
/// representable conversion range.
fn instant_fields(value: &str) -> Option<(&str, &str)> {
    let (calendar, rest) = value.split_at_checked(10)?;
    let (clock, fraction_and_offset) = rest.split_at_checked(9)?;
    if !valid_date(calendar)
        || !clock.bytes().enumerate().all(|(index, byte)| match index {
            0 => byte == b'T',
            3 | 6 => byte == b':',
            _ => byte.is_ascii_digit(),
        })
        || &clock[1..3] > "23"
        || &clock[4..6] > "59"
        || &clock[7..] > "59"
    {
        return None;
    }
    let offset = if let Some(fraction) = fraction_and_offset.strip_prefix('.') {
        let length = fraction.bytes().take_while(u8::is_ascii_digit).count();
        if !(1..=9).contains(&length) {
            return None;
        }
        &fraction[length..]
    } else {
        fraction_and_offset
    };
    numeric_offset(offset)?;
    Some((calendar, offset))
}

/// Read a numeric UTC offset in `±HH:MM` form or UTC `Z`.
fn numeric_offset(value: &str) -> Option<Offset> {
    if value == "Z" {
        return Some(Offset::UTC);
    }
    let &[sign, h1, h2, b':', m1, m2] = value.as_bytes() else {
        return None;
    };
    let direction = match sign {
        b'+' => 1,
        b'-' => -1,
        _ => return None,
    };
    if ![h1, h2, m1, m2].iter().all(u8::is_ascii_digit) {
        return None;
    }
    let hours = i32::from(h1 - b'0') * 10 + i32::from(h2 - b'0');
    let minutes = i32::from(m1 - b'0') * 10 + i32::from(m2 - b'0');
    if hours > 23 || minutes > 59 {
        return None;
    }
    Offset::from_seconds(direction * (hours * 3600 + minutes * 60)).ok()
}

/// Resolve a known timezone or fixed offset without reading host files.
fn time_zone(value: &str) -> Option<TimeZone> {
    if value == "-00:00" {
        return None;
    }
    numeric_offset(value)
        .map(TimeZone::fixed)
        .or_else(|| TIME_ZONES.get(value).ok())
        .filter(|zone| !zone.is_unknown())
}

/// Compare jointly reported date and instant in their evidenced timezone.
///
/// A separately supplied zone defines the calendar interpretation. With only
/// an instant offset, use that offset. Never invent a timezone for date-only
/// evidence or a local offset that the timestamp explicitly leaves unknown.
fn consistent(time: &BusinessTime) -> bool {
    let zone = time.timezone.as_deref().and_then(time_zone);
    if time.timezone.is_some() && zone.is_none() {
        return false;
    }
    let (Some(date), Some(instant_text)) = (time.date.as_deref(), time.instant.as_deref()) else {
        return true;
    };
    let Some((calendar, offset)) = instant_fields(instant_text) else {
        return false;
    };
    let Some(zone) = zone else {
        // RFC 3339 uses `-00:00` for a known instant with unknown local offset.
        return offset != "-00:00" && date == calendar;
    };
    instant_text.parse::<Timestamp>().is_ok_and(|timestamp| {
        date.parse::<Date>()
            .is_ok_and(|date| zone.to_datetime(timestamp).date() == date)
    })
}
