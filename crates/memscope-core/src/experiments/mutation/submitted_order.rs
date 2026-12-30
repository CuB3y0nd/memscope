//! Verify the submitted memory block and its unchanged surroundings.

use std::collections::HashSet;
use std::ops::Range;

use memscope_protocol::experiment::{AnswerInput, SubmittedMemory};
use serde_json::{Value, json};
use sqlx::{FromRow, PgConnection};

use super::Companion;

#[derive(FromRow)]
struct Fragment {
    count: i32,
    retrieved: i32,
    index: i64,
    recall: i64,
    rank: i32,
    native_id: String,
    text: String,
}

/// Compare the literal request around one contiguous memory block and all
/// its unchanged identities and bodies in their original relative order.
#[derive(Debug, PartialEq, Eq)]
pub(super) struct SurroundingInput {
    request: Value,
    remaining: Vec<(String, String)>,
}

/// Load the full mapping only for requests whose edited spans do not align.
/// Require one native result, one exact slot per fragment, and no omissions
/// from the mapping. The caller already verified the edited slot and body.
pub(super) async fn around_edit(
    tx: &mut PgConnection,
    position: i64,
    request: &Value,
    edited: &[&str],
) -> Result<Option<SurroundingInput>, sqlx::Error> {
    Ok(normalize(request, fragments(tx, position).await?, edited))
}

/// Return only bounded, fully mapped inputs eligible for an origin lookup.
pub(super) async fn companions(
    tx: &mut PgConnection,
    position: i64,
    request: &Value,
    edited: &[&str],
) -> Result<Vec<Companion>, sqlx::Error> {
    let fragments = fragments(tx, position).await?;
    let Some(messages) = request.get("messages").and_then(Value::as_array) else {
        return Ok(Vec::new());
    };
    if !bounded(&fragments) || locations(messages, &fragments, edited).is_none() {
        return Ok(Vec::new());
    }
    Ok(fragments
        .into_iter()
        .filter(|fragment| !edited.contains(&fragment.native_id.as_str()))
        .filter_map(|fragment| {
            Some(Companion {
                recall_position: usize::try_from(fragment.rank).ok()?,
                native_id: fragment.native_id,
                body: fragment.text,
            })
        })
        .collect())
}

/// Project only the proven native hits that actually reached the model.
pub(super) async fn released_input(
    tx: &mut PgConnection,
    position: i64,
    request: &Value,
    edited: &[&str],
) -> Result<Option<AnswerInput>, sqlx::Error> {
    let fragments = fragments(tx, position).await?;
    let Some(retrieved) = fragments
        .first()
        .and_then(|row| usize::try_from(row.retrieved).ok())
    else {
        return Ok(None);
    };
    let Some(messages) = request.get("messages").and_then(Value::as_array) else {
        return Ok(None);
    };
    if !bounded(&fragments) || locations(messages, &fragments, edited).is_none() {
        return Ok(None);
    }
    let submitted = fragments
        .into_iter()
        .map(|row| {
            Some(SubmittedMemory {
                recall_position: usize::try_from(row.rank).ok()?,
                edited: edited.contains(&row.native_id.as_str()),
                text: row.text,
                shared_excerpt: None,
            })
        })
        .collect::<Option<Vec<_>>>();
    Ok(submitted.map(|submitted| AnswerInput {
        retrieved,
        submitted,
        review: None,
    }))
}

fn bounded(fragments: &[Fragment]) -> bool {
    fragments.first().is_some_and(|first| {
        usize::try_from(first.retrieved)
            .is_ok_and(|retrieved| retrieved <= 20 && fragments.len() <= retrieved)
    }) && fragments.iter().map(|row| row.text.len()).sum::<usize>() <= 16 * 1024
}

async fn fragments(tx: &mut PgConnection, position: i64) -> Result<Vec<Fragment>, sqlx::Error> {
    sqlx::query_as(
        "SELECT jsonb_array_length(context.observation #> '{payload,memories}') AS count,
                jsonb_array_length(recall.observation #> '{payload,hits}') AS retrieved,
                origin.memory_index AS index, origin.retrieval_position AS recall,
                origin.recall_position AS rank, origin.native_id, origin.recalled_text AS text
         FROM journal_events context
         JOIN verified_context_origins origin ON origin.context_position = context.position
         JOIN journal_events recall ON recall.position = origin.retrieval_position
         CROSS JOIN LATERAL (
             SELECT context.observation #> '{payload,memories}' -> origin.memory_index::int AS fragment
         ) mapped
         WHERE context.position = $1
           AND jsonb_array_length(mapped.fragment -> 'sources') = 1
           AND mapped.fragment #>> '{injected,status}' = 'available'
           AND mapped.fragment #>> '{injected,text}' = origin.recalled_text
         ORDER BY origin.memory_index",
    )
    .bind(position)
    .fetch_all(tx)
    .await
}

fn normalize(
    request: &Value,
    fragments: Vec<Fragment>,
    edited: &[&str],
) -> Option<SurroundingInput> {
    let messages = request.get("messages")?.as_array()?;
    let locations = locations(messages, &fragments, edited)?;
    let (message, first_span) = locations.first()?;
    let content = messages[*message].get("content")?.as_str()?;
    let mut separator = None;
    for pair in locations.windows(2) {
        let [(left, before), (right, after)] = pair else {
            return None;
        };
        if left != right {
            return None;
        }
        let between = content.get(before.end..after.start)?;
        if between.is_empty()
            || !between.chars().all(char::is_whitespace)
            || separator.is_some_and(|previous| previous != between)
        {
            return None;
        }
        separator = Some(between);
    }
    let (_, last_span) = locations.last()?;
    let mut normalized = request.clone();
    *normalized
        .get_mut("messages")?
        .get_mut(*message)?
        .get_mut("content")? = json!([
        &content[..first_span.start],
        separator,
        &content[last_span.end..],
    ]);
    let remaining = fragments
        .into_iter()
        .filter(|fragment| !edited.contains(&fragment.native_id.as_str()))
        .map(|fragment| (fragment.native_id, fragment.text))
        .collect();
    Some(SurroundingInput {
        request: normalized,
        remaining,
    })
}

fn locations(
    messages: &[Value],
    fragments: &[Fragment],
    edited: &[&str],
) -> Option<Vec<(usize, Range<usize>)>> {
    let first = fragments.first()?;
    if usize::try_from(first.count).ok()? != fragments.len()
        || fragments
            .windows(2)
            .any(|pair| pair[0].rank >= pair[1].rank)
    {
        return None;
    }
    let recall = first.recall;
    let mut identities = HashSet::new();
    let mut locations = Vec::with_capacity(fragments.len());
    for (index, fragment) in fragments.iter().enumerate() {
        if usize::try_from(fragment.index).ok()? != index
            || fragment.recall != recall
            || fragment.rank < 0
            || fragment.rank >= first.retrieved
            || !identities.insert(fragment.native_id.as_str())
        {
            return None;
        }
        locations.push(locate(messages, &fragment.text)?);
    }
    if edited.iter().any(|id| !identities.contains(id))
        || locations.windows(2).any(|pair| {
            pair[0].0 > pair[1].0 || (pair[0].0 == pair[1].0 && pair[0].1.end > pair[1].1.start)
        })
    {
        return None;
    }
    Some(locations)
}

/// Require one occurrence across all text messages, including overlaps.
fn locate(messages: &[Value], fragment: &str) -> Option<(usize, Range<usize>)> {
    let first_char = fragment.chars().next()?.len_utf8();
    let mut found = None;
    for (index, content) in messages
        .iter()
        .enumerate()
        .filter_map(|(index, message)| Some((index, message.get("content")?.as_str()?)))
    {
        if let Some(start) = content.find(fragment) {
            if found.is_some() || content[start + first_char..].contains(fragment) {
                return None;
            }
            found = Some((index, start..start + fragment.len()));
        }
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_approved_records_can_move_in_the_submitted_memory_block() {
        let projection = |records: &[(&str, &str)], question: &str, edited: &[&str]| {
            let body = records
                .iter()
                .map(|&(_, body)| body)
                .collect::<Vec<_>>()
                .join("\n\n");
            let request = json!({
                "model": "same-model",
                "messages": [
                    {"role": "system", "content": "Answer the request."},
                    {"role": "user", "content": format!("Memories:\n{body}")},
                    {"role": "user", "content": question},
                ]
            });
            let fragments = records
                .iter()
                .enumerate()
                .map(|(index, (id, text))| Fragment {
                    count: i32::try_from(records.len()).unwrap(),
                    retrieved: i32::try_from(records.len()).unwrap(),
                    index: i64::try_from(index).unwrap(),
                    recall: 6,
                    rank: i32::try_from(index).unwrap(),
                    native_id: (*id).into(),
                    text: (*text).into(),
                })
                .collect();
            normalize(&request, fragments, edited)
        };
        let memo = ("memo", "Memo retained.");
        let limit = ("limit", "Limit retained.");
        let old = ("edit", "Incorrect value.");
        let new = ("edit", "Correct value.");
        let one =
            |records: &[(&str, &str)], question: &str| projection(records, question, &["edit"]);
        let before = one(&[memo, limit, old], "Same request");
        assert!(before.is_some());
        assert_eq!(before, one(&[new, memo, limit], "Same request"));
        assert_ne!(before, one(&[new, limit, memo], "Same request"));
        assert_ne!(before, one(&[new, memo], "Same request"));
        assert_ne!(
            before,
            one(&[new, ("another", memo.1), limit], "Same request")
        );
        assert_ne!(
            before,
            one(&[new, memo, ("limit", "Limit changed.")], "Same request")
        );
        assert_ne!(before, one(&[new, memo, limit], "Changed request"));
        assert!(one(&[new, memo, ("duplicate", memo.1)], "Same request").is_none());

        let two =
            |records: &[(&str, &str)]| projection(records, "Same request", &["edit", "limit"]);
        let before = two(&[memo, limit, old]);
        assert!(before.is_some());
        assert_eq!(before, two(&[new, ("limit", "New limit."), memo]));
        assert!(two(&[new, memo]).is_none());
        assert_ne!(
            before,
            two(&[new, ("limit", "New limit."), ("memo", "Lost.")])
        );
    }
}
