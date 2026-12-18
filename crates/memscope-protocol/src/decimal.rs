//! Wire conversions for integer identifiers shared with JavaScript clients.

/// Give a numeric newtype lossless string conversions. Require ASCII digits
/// without a sign or leading zeros. Parsing into the inner integer enforces
/// the domain's range, including generations above the signed database limit.
macro_rules! conversions {
    ($identifier:ident) => {
        impl TryFrom<String> for $identifier {
            type Error = &'static str;

            fn try_from(value: String) -> Result<Self, Self::Error> {
                if !value.as_bytes().first().is_some_and(u8::is_ascii_digit)
                    || (value.starts_with('0') && value.len() > 1)
                {
                    return Err("expected a canonical nonnegative decimal string");
                }
                value
                    .parse()
                    .map(Self)
                    .map_err(|_| "invalid decimal or out of range")
            }
        }

        impl From<$identifier> for String {
            fn from(value: $identifier) -> String {
                value.0.to_string()
            }
        }
    };
}

pub(crate) use conversions;
