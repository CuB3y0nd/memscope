//! Interpret the qualified stock additive extraction request from Mem0.

use serde::Deserialize;
use sha2::{Digest, Sha256};

use super::{InputRole, InputSlot};
use crate::evidence::business_time::valid_date;
use crate::evidence::content::digest_matches;

/// The tested native release owns this grammar. Other releases need their
/// own qualification even when an individual request happens to look similar.
pub(super) const PROFILE: (&str, &str) = ("mem0", "2.2.1");

// The profile's stock ADDITIVE_EXTRACTION_PROMPT. A customized or changed
// prompt can give input sections different semantics and must be requalified.
const ADDITIVE_PROMPT: &str = "ad19187a37813ef77ee156e714c0650e6ec749e0264bdc07d499bc9b24115155";
const SECTIONS: [(&str, InputRole); 6] = [
    ("Summary", InputRole::Summary),
    ("Last k Messages", InputRole::RecentMessages),
    ("Recently Extracted Memories", InputRole::RecentMemories),
    ("Existing Memories", InputRole::ExistingMemories),
    ("New Messages", InputRole::Conversation),
    ("Observation Date", InputRole::ObservationDate),
];

/// The exact pair of role-bearing messages sent by the stock boundary.
#[derive(Deserialize)]
struct Request<'a> {
    #[serde(borrow)]
    messages: Vec<Message<'a>>,
    #[serde(default)]
    stream: bool,
    response_format: ResponseFormat<'a>,
    #[serde(flatten)]
    options: std::collections::BTreeMap<String, serde_json::Value>,
}

/// The stock extraction requests a JSON object without custom schema text.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ResponseFormat<'a> {
    #[serde(rename = "type")]
    kind: &'a str,
}

/// The pinned request uses simple role and text content only.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Message<'a> {
    role: &'a str,
    content: std::borrow::Cow<'a, str>,
}

/// Project real data sections and their observed roles, in original order.
///
/// Parse only the verified template, with explicit final date and output
/// boundaries. Embedded headings and custom instructions leave the request
/// unresolved. The system prompt and processing clock are governing metadata,
/// while Observation Date supplies the original context for relative dates.
pub(super) fn inputs(body: &str) -> Option<Vec<InputSlot>> {
    let request: Request<'_> = serde_json::from_str(body).ok()?;
    let [system, input] = request.messages.as_slice() else {
        return None;
    };
    if request.stream
        || request.response_format.kind != "json_object"
        || !request.options.keys().all(|key| {
            matches!(
                key.as_str(),
                "model"
                    | "temperature"
                    | "top_p"
                    | "max_tokens"
                    | "max_completion_tokens"
                    | "seed"
                    | "presence_penalty"
                    | "frequency_penalty"
                    | "store"
                    | "reasoning_effort"
            )
        })
        || system.role != "system"
        || input.role != "user"
        || !digest_matches(&Sha256::digest(system.content.as_bytes()), ADDITIVE_PROMPT)
    {
        return None;
    }
    let text = input.content.strip_suffix("\n\n# Output:")?;
    let text = text.strip_prefix("## ")?;
    let mut sections = text.split("\n\n## ");
    let mut slots = Vec::with_capacity(SECTIONS.len());
    for (name, role) in SECTIONS {
        let (label, text) = sections.next()?.split_once('\n')?;
        if label != name
            || (role == InputRole::Conversation && text.trim().is_empty())
            || (role == InputRole::ObservationDate && !valid_date(text))
        {
            return None;
        }
        slots.push(InputSlot {
            role,
            text: text.to_owned(),
        });
    }
    let clock = sections.next()?.strip_prefix("Current Date\n")?;
    (valid_date(clock) && sections.next().is_none()).then_some(slots)
}
