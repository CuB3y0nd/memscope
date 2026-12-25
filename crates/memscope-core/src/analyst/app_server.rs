//! Bounded newline-delimited RPC with one request in flight.

use std::{io, time::Duration};

use serde::Serialize;
use serde_json::Value;
use tokio::io::{AsyncBufReadExt, AsyncRead, AsyncWrite, AsyncWriteExt, BufReader};
use tokio::time;

/// Failure to complete an App Server operation.
#[derive(Debug, thiserror::Error)]
pub enum AppServerError {
    /// The peer returned a valid RPC error. Keep its code without logging peer content.
    #[error("App Server rejected the request with code {code}")]
    Rejected {
        /// Error code returned by App Server.
        code: i64,
    },
    /// The operation did not finish before the configured deadline.
    #[error("App Server operation timed out")]
    Timeout,
    /// Writing to or reading from the underlying connection failed.
    #[error("App Server connection failed")]
    Io(#[from] io::Error),
    /// Encoding or decoding a JSON frame failed.
    #[error("Invalid App Server JSON")]
    Json(#[from] serde_json::Error),
    /// A frame exceeded the configured maximum, including its newline.
    #[error("App Server frame exceeded the configured limit")]
    FrameTooLarge,
    /// The peer closed its stream before finishing a frame.
    #[error("App Server stream ended inside a frame")]
    TruncatedFrame,
    /// The peer closed the stream without sending a required reply.
    #[error("App Server stream ended before replying")]
    UnexpectedEof,
    /// The incoming message did not have the shape of a notification or reply.
    #[error("Invalid App Server message")]
    InvalidMessage,
    /// No consumer accepted a notification. Continuing could use stale state.
    #[error("App Server notification was not handled")]
    UnhandledNotification,
    /// A request from the peer would require client-side approval or execution.
    #[error("App Server sent an unsupported server request")]
    ServerRequest,
    /// A reply did not match the sole request in flight.
    #[error("App Server replied to request {received} while waiting for {expected}")]
    ReplyId {
        /// The matching request ID.
        expected: u64,
        /// The unexpected ID on the wire.
        received: u64,
    },
    /// An extra reply arrived after the final operation.
    #[error("App Server sent an unsolicited reply")]
    UnsolicitedReply,
    /// The connection must be replaced after an interrupted exchange.
    #[error("App Server connection is no longer usable")]
    Closed,
    /// Every request ID on this connection has been used.
    #[error("App Server request IDs exhausted")]
    RequestIdsExhausted,
}

/// The consumer must process one bounded frame synchronously or decline it.
type NotificationHandler = Box<dyn FnMut(&str, Option<&Value>) -> bool + Send>;

/// Connection to one Codex App Server stdio session.
///
/// A caller normally sends `initialize` and `initialized` first. Calls execute in
/// order and deliver notifications to the registered consumer. Server-initiated requests fail the exchange.
/// Use a new connection after a timeout, transport or protocol failure, or if
/// the caller cancels a request after it starts.
pub struct AppServer<R, W> {
    /// Buffered read side, shared across responses and shutdown.
    input: BufReader<R>,
    /// Preserve a partial frame if a turn deadline interrupts an idle read.
    partial: Vec<u8>,
    /// Write side with half-close support for graceful shutdown.
    output: W,
    /// Deadline for each operation, including writing and flushing the request.
    timeout: Duration,
    /// Maximum JSON frame size, including the newline.
    max_frame: usize,
    /// Last emitted request ID, starting before ID 1.
    request_id: u64,
    /// Cleared before writing so detaching an in-flight future invalidates the connection.
    usable: bool,
    /// Same notification policy during requests and final stream draining.
    handler: NotificationHandler,
}

/// Borrow the parameters while encoding the outbound frame.
#[derive(Serialize)]
struct Request<'a> {
    /// Request correlation ID, omitted for notifications.
    #[serde(skip_serializing_if = "Option::is_none")]
    id: Option<u64>,
    /// App Server protocol method name.
    method: &'a str,
    /// Parameters specific to the method.
    params: &'a Value,
}

/// A single server-initiated tool request. The caller must check its Thread,
/// Turn, call identifier and authorization before returning a bounded reply.
/// Dropping the call closes the RPC session to further exchanges.
pub struct ToolCall<'a, R, W> {
    client: &'a mut AppServer<R, W>,
    id: u64,
    /// Raw arguments for the host's authorized tool dispatcher.
    pub params: Value,
}

impl<R: AsyncRead + Unpin, W: AsyncWrite + Unpin> ToolCall<'_, R, W> {
    /// Reply once, using the ID supplied by this connection.
    ///
    /// # Errors
    /// Refuses oversized replies and closes on interrupted or failed writes.
    pub async fn reply(self, result: Value) -> Result<(), AppServerError> {
        let frame = serde_json::json!({"id":self.id,"result":result});
        time::timeout(self.client.timeout, self.client.send(frame))
            .await
            .map_err(|_| AppServerError::Timeout)??;
        self.client.usable = true;
        Ok(())
    }
}

/// Peer messages the sequential client can process.
enum Incoming {
    /// Permitted only while the caller is actively driving a Turn.
    Tool(u64, Value),
    /// A peer notification in wire order, with omitted parameters distinct from null.
    Notification(String, Option<Value>),
    /// A request reply includes the echoed ID and its outcome.
    Reply {
        /// The request ID supplied by the peer.
        id: u64,
        /// A successful result or a valid remote rejection.
        result: Result<Value, AppServerError>,
    },
}

impl<R, W> AppServer<R, W>
where
    R: AsyncRead + Unpin,
    W: AsyncWrite + Unpin,
{
    /// Wrap the read and write halves of an already connected stdio stream.
    ///
    /// `timeout` applies separately to each request, notification write and
    /// final drain. `max_frame` includes the delimiter in each direction.
    /// Until `on_notification` is set, any notification fails the exchange.
    pub fn new(input: R, output: W, timeout: Duration, max_frame: usize) -> Self {
        Self {
            input: BufReader::new(input),
            partial: Vec::new(),
            output,
            timeout,
            max_frame,
            request_id: 0,
            usable: true,
            handler: Box::new(|_, _| false),
        }
    }

    /// Install a nonblocking notification consumer before sending a request.
    ///
    /// Return false on an unhandled state change or a full downstream queue.
    /// The current exchange fails and no further requests can be dispatched.
    /// The transport retains no unbounded notification history.
    pub fn on_notification(
        &mut self,
        handler: impl FnMut(&str, Option<&Value>) -> bool + Send + 'static,
    ) {
        self.handler = Box::new(handler);
    }

    /// Send a request and return the result of the matching reply.
    ///
    /// # Errors
    ///
    /// Returns a transport or protocol error, an RPC rejection, or a timeout
    /// if the peer does not finish the exchange within the operation deadline.
    pub async fn request(&mut self, method: &str, params: &Value) -> Result<Value, AppServerError> {
        if !self.usable {
            return Err(AppServerError::Closed);
        }
        let id = self
            .request_id
            .checked_add(1)
            .ok_or(AppServerError::RequestIdsExhausted)?;
        self.request_id = id;
        self.usable = false;
        let reply = time::timeout(self.timeout, async {
            self.send(Request {
                id: Some(id),
                method,
                params,
            })
            .await?;
            self.receive_reply(id).await
        })
        .await
        .map_err(|_| AppServerError::Timeout)??;
        self.usable = true;
        reply
    }

    /// Send and flush a notification without waiting for a reply.
    ///
    /// # Errors
    ///
    /// Returns an error if the connection is closed, if the frame cannot be
    /// sent, or if the write does not finish before the deadline.
    pub async fn notify(&mut self, method: &str, params: &Value) -> Result<(), AppServerError> {
        if !self.usable {
            return Err(AppServerError::Closed);
        }
        self.usable = false;
        time::timeout(
            self.timeout,
            self.send(Request {
                id: None,
                method,
                params,
            }),
        )
        .await
        .map_err(|_| AppServerError::Timeout)??;
        self.usable = true;
        Ok(())
    }

    /// Receive a tool call or process a notification during a Turn. The caller owns the
    /// Turn deadline and can cancel this read to issue `turn/interrupt`.
    ///
    /// # Errors
    /// Rejects replies outside a request, unsupported peer requests, closed
    /// streams and messages rejected by the installed notification policy.
    pub async fn next_event(&mut self) -> Result<Option<ToolCall<'_, R, W>>, AppServerError> {
        if !self.usable {
            return Err(AppServerError::Closed);
        }
        let result = match self.receive().await {
            Ok(Some(Incoming::Tool(id, params))) => {
                self.usable = false;
                return Ok(Some(ToolCall {
                    client: self,
                    id,
                    params,
                }));
            }
            Ok(Some(Incoming::Notification(method, params))) => {
                dispatch(&mut self.handler, &method, params.as_ref())
            }
            Ok(Some(Incoming::Reply { .. })) => Err(AppServerError::UnsolicitedReply),
            Ok(None) => Err(AppServerError::UnexpectedEof),
            Err(error) => Err(error),
        };
        self.usable = result.is_ok();
        result.map(|()| None)
    }

    /// Close the write side and prove the peer's remaining output ends cleanly.
    ///
    /// # Errors
    ///
    /// Returns an error if the connection was invalidated, if trailing frames
    /// are invalid, contain a reply or an unhandled notification, or if the
    /// peer keeps its stream open.
    pub async fn finish(self) -> Result<(), AppServerError> {
        if !self.usable {
            return Err(AppServerError::Closed);
        }
        let Self {
            mut input,
            mut partial,
            mut output,
            mut handler,
            timeout,
            max_frame,
            ..
        } = self;
        time::timeout(timeout, async move {
            output.shutdown().await?;
            drop(output);
            while let Some(message) = receive(&mut input, &mut partial, max_frame).await? {
                match message {
                    Incoming::Tool(..) => return Err(AppServerError::ServerRequest),
                    Incoming::Reply { .. } => return Err(AppServerError::UnsolicitedReply),
                    Incoming::Notification(method, params) => {
                        dispatch(&mut handler, &method, params.as_ref())?;
                    }
                }
                tokio::task::coop::consume_budget().await;
            }
            Ok(())
        })
        .await
        .map_err(|_| AppServerError::Timeout)?
    }

    /// Write and flush one bounded JSON frame without a JSON-RPC version header.
    async fn send(&mut self, request: impl Serialize) -> Result<(), AppServerError> {
        let mut frame = serde_json::to_vec(&request)?;
        if frame.len() >= self.max_frame {
            return Err(AppServerError::FrameTooLarge);
        }
        frame.push(b'\n');
        self.output.write_all(&frame).await?;
        self.output.flush().await?;
        Ok(())
    }

    /// Process notifications until the peer returns the exact requested reply.
    async fn receive_reply(
        &mut self,
        expected: u64,
    ) -> Result<Result<Value, AppServerError>, AppServerError> {
        while let Some(message) = self.receive().await? {
            if let Incoming::Tool(..) = message {
                return Err(AppServerError::ServerRequest);
            }
            if let Incoming::Reply { id, result } = message {
                return if id == expected {
                    Ok(result)
                } else {
                    Err(AppServerError::ReplyId {
                        expected,
                        received: id,
                    })
                };
            }
            if let Incoming::Notification(method, params) = message {
                dispatch(&mut self.handler, &method, params.as_ref())?;
            }
            // A peer sending continuous notifications must not starve the timer.
            tokio::task::coop::consume_budget().await;
        }
        Err(AppServerError::UnexpectedEof)
    }

    /// Decode one envelope after checking its incoming size and delimiter.
    async fn receive(&mut self) -> Result<Option<Incoming>, AppServerError> {
        receive(&mut self.input, &mut self.partial, self.max_frame).await
    }
}

/// A rejected state transition invalidates both live requests and final draining.
fn dispatch(
    handler: &mut NotificationHandler,
    method: &str,
    params: Option<&Value>,
) -> Result<(), AppServerError> {
    handler(method, params)
        .then_some(())
        .ok_or(AppServerError::UnhandledNotification)
}

/// Decode one bounded envelope from the shared connection reader.
async fn receive<R>(
    input: &mut BufReader<R>,
    frame: &mut Vec<u8>,
    max_frame: usize,
) -> Result<Option<Incoming>, AppServerError>
where
    R: AsyncRead + Unpin,
{
    loop {
        let chunk = input.fill_buf().await?;
        if chunk.is_empty() {
            return if frame.is_empty() {
                Ok(None)
            } else {
                Err(AppServerError::TruncatedFrame)
            };
        }
        let newline = chunk.iter().position(|&byte| byte == b'\n');
        let length = newline.map_or(chunk.len(), |index| index + 1);
        let remaining = max_frame - frame.len();
        if length > remaining || (length == remaining && newline.is_none()) {
            return Err(AppServerError::FrameTooLarge);
        }
        frame.extend_from_slice(&chunk[..length]);
        input.consume(length);
        if newline.is_some() {
            let message = parse_message(serde_json::from_slice(frame)?);
            frame.clear();
            return message.map(Some);
        }
    }
}

/// Validate notification and reply shapes without interpreting method data.
fn parse_message(value: Value) -> Result<Incoming, AppServerError> {
    let Value::Object(mut message) = value else {
        return Err(AppServerError::InvalidMessage);
    };
    if let Some(version) = message.remove("jsonrpc")
        && version != "2.0"
    {
        return Err(AppServerError::InvalidMessage);
    }
    if let Some(method) = message.remove("method") {
        if method == "item/tool/call"
            && message.len() == 2
            && let Some(id) = message.get("id").and_then(Value::as_u64)
            && let Some(params @ Value::Object(_)) = message.remove("params")
        {
            return Ok(Incoming::Tool(id, params));
        }
        if message.contains_key("id") || method == "item/tool/call" {
            return Err(AppServerError::ServerRequest);
        }
        return if let Value::String(method) = method
            && !method.is_empty()
            && !message.contains_key("result")
            && !message.contains_key("error")
        {
            Ok(Incoming::Notification(method, message.remove("params")))
        } else {
            Err(AppServerError::InvalidMessage)
        };
    }
    let id = message
        .get("id")
        .and_then(Value::as_u64)
        .ok_or(AppServerError::InvalidMessage)?;
    let result = match (message.remove("result"), message.remove("error")) {
        (Some(result), None) => Ok(result),
        (None, Some(error)) if error["message"].is_string() => {
            let code = error["code"]
                .as_i64()
                .ok_or(AppServerError::InvalidMessage)?;
            Err(AppServerError::Rejected { code })
        }
        _ => return Err(AppServerError::InvalidMessage),
    };
    Ok(Incoming::Reply { id, result })
}
