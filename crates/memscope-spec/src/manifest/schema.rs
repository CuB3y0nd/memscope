//! Static validation of the restricted JSON Schema declarations MemSpec accepts.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

use memscope_protocol::Generation;
use serde::de::{self, MapAccess, Visitor};
use serde::{Deserialize, Deserializer};
use serde_json::value::RawValue;
use thiserror::Error;

/// Why a schema file did not describe a supported MemSpec type.
#[derive(Debug, Error)]
pub(super) enum SchemaError {
    /// Malformed JSON, repeated fields, or unsupported declaration keywords.
    #[error(transparent)]
    Syntax(#[from] serde_json::Error),
    /// Inconsistent combination of supported declaration keywords.
    #[error("{0}")]
    Shape(String),
}

/// Check the bounded schema document without decoding any business records.
pub(super) fn check_schema(source: &str) -> Result<(), SchemaError> {
    serde_json::from_str::<SchemaNode>(source)?
        .validate()
        .map_err(SchemaError::Shape)
}

/// Recognize static scalar and domain identity types in a fact table key.
pub(super) fn fact_key_type(name: &str) -> bool {
    matches!(name, "String" | "Bool" | "Int" | "Decimal")
        || (name != "Criterion" && domain_base_type(name).is_some())
}

/// Match domain annotations to their JSON representation, without granting trust.
fn domain_base_type(name: &str) -> Option<BaseType> {
    match name {
        "Criterion" | "Timestamp" | "SnapshotRef" | "RunId" | "InvocationId" => {
            Some(BaseType::String)
        }
        "PrincipalRef" | "MemoryKey" => Some(BaseType::Object),
        _ => None,
    }
}

/// Keywords of one declared schema node. Other keywords are rejected on read.
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct SchemaNode {
    /// Required base or nullable JSON type.
    #[serde(rename = "type")]
    declared_type: TypeDeclaration,
    /// Named fields of a closed object.
    #[serde(default, deserialize_with = "present")]
    properties: Option<Properties>,
    /// Names the decoder can require to be present in that object.
    #[serde(default, deserialize_with = "present")]
    required: Option<Vec<String>>,
    /// Object schemas must explicitly set this to false.
    #[serde(default, deserialize_with = "present")]
    additional_properties: Option<bool>,
    /// Element schema shared by every item in a declared array.
    #[serde(default, deserialize_with = "present")]
    items: Option<Box<Self>>,
    /// Literal enum values parsed losslessly for numeric precision checks.
    #[serde(rename = "enum", default, deserialize_with = "present")]
    enum_values: Option<Vec<Box<RawValue>>>,
    /// Domain type whose identity or authority must be resolved separately.
    #[serde(rename = "x-memspec-type", default, deserialize_with = "present")]
    domain: Option<String>,
}

/// Require the expected value type when an optional keyword appears.
fn present<'de, D: Deserializer<'de>, T: Deserialize<'de>>(
    deserializer: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(deserializer).map(Some)
}

impl SchemaNode {
    /// Check keyword combinations and recursively validate child declarations.
    fn validate(&self) -> Result<(), String> {
        let (base, nullable) = self
            .declared_type
            .base_type()
            .ok_or("type must be a supported base type or its two-element union with null")?;
        if let Some(domain) = &self.domain {
            let expected = domain_base_type(domain)
                .ok_or_else(|| format!("unknown x-memspec-type {domain:?}"))?;
            if expected != base {
                return Err(format!(
                    "x-memspec-type {domain:?} has the wrong JSON base type"
                ));
            }
        }
        if base == BaseType::Object {
            self.validate_object()?;
        } else if self.properties.is_some()
            || self.required.is_some()
            || self.additional_properties.is_some()
        {
            return Err("properties, required and additionalProperties require an object".into());
        }
        match (base, &self.items) {
            (BaseType::Array, Some(items)) => {
                items
                    .validate()
                    .map_err(|error| format!("items: {error}"))?;
            }
            (BaseType::Array, None) => return Err("array schemas must declare items".into()),
            (_, Some(_)) => return Err("items requires an array".into()),
            (_, None) => {}
        }
        if let Some(values) = &self.enum_values
            && (!base.supports_enum()
                || values.is_empty()
                || !values
                    .iter()
                    .all(|value| base.admits_literal(value, nullable)))
        {
            return Err(
                "enum must list values matching one base scalar type and its declared nullability"
                    .into(),
            );
        }
        Ok(())
    }

    /// Check a finite named object without allowing missing or repeated field declarations.
    fn validate_object(&self) -> Result<(), String> {
        let properties = self
            .properties
            .as_ref()
            .ok_or("object schemas must declare properties")?;
        if self.additional_properties != Some(false) {
            return Err("object schemas must set additionalProperties to false".into());
        }
        let mut required = BTreeSet::new();
        for field in self.required.iter().flatten() {
            if !properties.0.contains_key(field) {
                return Err(format!("required property {field:?} is not declared"));
            }
            if !required.insert(field.as_str()) {
                return Err(format!("duplicate required property {field:?}"));
            }
        }
        self.validate_domain_fields(&properties.0, &required)?;
        for (field, schema) in &properties.0 {
            schema
                .validate()
                .map_err(|error| format!("property {field:?}: {error}"))?;
        }
        Ok(())
    }

    /// Match the outer field shape of protocol PrincipalRef and MemoryKey.
    ///
    /// This does not resolve identity or validate the backend-specific native
    /// key variant. A constrained generation value uses the protocol decoder.
    fn validate_domain_fields(
        &self,
        properties: &BTreeMap<String, Self>,
        required: &BTreeSet<&str>,
    ) -> Result<(), String> {
        let Some(domain) = self.domain.as_deref() else {
            return Ok(());
        };
        let fields: &[(&str, BaseType, bool)] = match domain {
            "PrincipalRef" => &[
                ("issuer", BaseType::String, true),
                ("subject", BaseType::String, true),
            ],
            "MemoryKey" => &[
                ("source_id", BaseType::String, true),
                ("native_key", BaseType::Object, true),
                ("generation", BaseType::String, false),
            ],
            _ => return Ok(()),
        };
        for &(name, base, mandatory) in fields {
            let field = properties.get(name);
            if field.is_none() && !mandatory {
                continue;
            }
            if !field.is_some_and(|schema| schema.declared_type.base_type() == Some((base, false)))
                || (mandatory && !required.contains(name))
            {
                return Err(format!(
                    "x-memspec-type {domain} has an incompatible field {name:?}"
                ));
            }
        }
        if let Some(name) = properties
            .keys()
            .find(|key| !fields.iter().any(|(name, _, _)| *name == key.as_str()))
        {
            return Err(format!("x-memspec-type {domain} does not declare {name:?}"));
        }
        if let Some(values) = properties
            .get("generation")
            .and_then(|schema| schema.enum_values.as_ref())
            && values
                .iter()
                .any(|value| serde_json::from_str::<Generation>(value.get()).is_err())
        {
            return Err("MemoryKey generation enum requires canonical decimal strings".into());
        }
        Ok(())
    }
}

/// The type keyword accepts a single base type or a pair with null.
#[derive(Deserialize)]
#[serde(untagged)]
enum TypeDeclaration {
    /// An ordinary value schema.
    Single(BaseType),
    /// Both orders are supported for a nullable value.
    Union([BaseType; 2]),
}

impl TypeDeclaration {
    /// Return the base and nullability when exactly one base type is present.
    fn base_type(&self) -> Option<(BaseType, bool)> {
        match *self {
            Self::Single(BaseType::Null) | Self::Union([BaseType::Null, BaseType::Null]) => None,
            Self::Single(base) => Some((base, false)),
            Self::Union([BaseType::Null, base] | [base, BaseType::Null]) => Some((base, true)),
            Self::Union(_) => None,
        }
    }
}

/// The finite JSON types of the registered Schema subset.
#[derive(Clone, Copy, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "lowercase")]
enum BaseType {
    /// A closed record with declared fields.
    Object,
    /// An ordered collection of a single declared type.
    Array,
    /// A Unicode string.
    String,
    /// A Boolean value.
    Boolean,
    /// A signed 64-bit integer.
    Integer,
    /// A finite fixed-precision decimal.
    Number,
    /// A modifier only allowed alongside one non-null base type.
    Null,
}

impl BaseType {
    /// Whether the base can be restricted by a scalar enum.
    fn supports_enum(self) -> bool {
        matches!(
            self,
            Self::String | Self::Boolean | Self::Integer | Self::Number
        )
    }

    /// Check a literal against its declared scalar type without coercion or rounding.
    fn admits_literal(self, literal: &RawValue, nullable: bool) -> bool {
        let value = literal.get();
        if value == "null" {
            return nullable;
        }
        match self {
            Self::String => serde_json::from_str::<String>(value).is_ok(),
            Self::Boolean => matches!(value, "true" | "false"),
            Self::Integer => value.parse::<i64>().is_ok(),
            Self::Number => decimal_literal(value),
            Self::Object | Self::Array | Self::Null => false,
        }
    }
}

/// Check the exact numeric mantissa and exponent against MemSpec's decimal bounds.
fn decimal_literal(value: &str) -> bool {
    if !matches!(value.as_bytes().first(), Some(b'-' | b'0'..=b'9')) {
        return false;
    }
    let (mantissa, exponent) = value.split_once(['e', 'E']).unwrap_or((value, "0"));
    let Ok(exponent) = exponent.parse::<i64>() else {
        return false;
    };
    let mantissa = mantissa.trim_start_matches('-');
    let (whole, fraction) = mantissa.split_once('.').unwrap_or((mantissa, ""));
    let digits = whole
        .bytes()
        .chain(fraction.bytes())
        .skip_while(|&digit| digit == b'0')
        .count();
    if digits == 0 {
        return true;
    }
    let trailing_zeros = fraction
        .bytes()
        .rev()
        .chain(whole.bytes().rev())
        .take_while(|&digit| digit == b'0')
        .count();
    let scale = (fraction.len() as i64)
        .saturating_sub(trailing_zeros as i64)
        .saturating_sub(exponent);
    let precision = (digits - trailing_zeros) as i64;
    scale <= 9 && precision.saturating_add(scale.saturating_neg().max(0)) <= 18
}

/// The named child schemas of an object, with no repeated JSON keys.
struct Properties(BTreeMap<String, SchemaNode>);

impl<'de> Deserialize<'de> for Properties {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        deserializer.deserialize_map(PropertyVisitor)
    }
}

/// Reject repeated field names before a later declaration can replace one.
struct PropertyVisitor;

impl<'de> Visitor<'de> for PropertyVisitor {
    type Value = Properties;

    fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("an object with unique schema property names")
    }

    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
        let mut properties = BTreeMap::new();
        while let Some((name, value)) = map.next_entry::<String, SchemaNode>()? {
            match properties.entry(name) {
                std::collections::btree_map::Entry::Occupied(entry) => {
                    return Err(de::Error::custom(format_args!(
                        "duplicate schema property {:?}",
                        entry.key()
                    )));
                }
                std::collections::btree_map::Entry::Vacant(entry) => {
                    entry.insert(value);
                }
            }
        }
        Ok(Properties(properties))
    }
}
