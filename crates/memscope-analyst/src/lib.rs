//! Host-side client for the Codex App Server stdio protocol.
//!
//! The caller supplies an already connected transport and owns process lifetime
//! and runtime isolation. This crate has no Journal or provider credentials.

mod app_server;

pub use app_server::{AppServer, AppServerError};
