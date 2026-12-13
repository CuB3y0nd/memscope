//! Authenticate local browsing, investigation and independent reference approval.

use serde::Deserialize;

use crate::journal::sources::authorize;
use crate::{Error, Journal};

/// One configured local credential, with an auditable principal identity.
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CheckCredential {
    /// Deployment-assigned independent principal.
    pub principal: String,
    /// Secret used to open the Workbench or submit a management request.
    pub token: String,
}

/// Check authority configured only on the Journal host.
#[derive(Clone, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CheckAccess {
    /// Optional local investigator. Can run checks using approved data.
    pub investigator: Option<CheckCredential>,
    /// Optional independent approver. Can also approve reference material.
    pub approver: Option<CheckCredential>,
}

/// Proven local identity. Only Core authentication can construct external actors.
#[derive(Clone)]
pub struct CheckActor {
    /// Immutable identity used for audit and idempotency.
    pub(super) principal: String,
    /// May register a check for an eligible observation.
    pub(super) can_run: bool,
    /// May establish independent input under approved rule policy.
    pub(super) can_approve: bool,
    /// Local owner can use held data unavailable on ordinary transports.
    pub(super) owner: bool,
}

impl CheckActor {
    /// Owner authority comes from authenticated PostgreSQL administration.
    pub(super) fn owner(principal: String) -> Self {
        Self {
            principal,
            can_run: true,
            can_approve: true,
            owner: true,
        }
    }
}

impl Journal {
    /// Install independent check credentials after rejecting overlap with
    /// the observation and read grants. The SDK never sees this configuration.
    ///
    /// # Errors
    /// Rejects weak or overlapping credentials and ambiguous identities.
    pub fn with_check_access(mut self, access: CheckAccess) -> Result<Self, Error> {
        for credential in [&access.investigator, &access.approver]
            .into_iter()
            .flatten()
        {
            if credential.principal.trim().is_empty()
                || credential.principal.len() > 100
                || credential.principal == "observer"
                || credential.principal.starts_with("database:")
                || !(24..=256).contains(&credential.token.len())
                || credential.token.bytes().any(|b| !b.is_ascii_graphic())
                || self.authorize_read(&credential.token).is_ok()
                || self.sources.ingest(&credential.token).is_ok()
            {
                return Err(Error::InvalidSource);
            }
        }
        if let (Some(investigator), Some(approver)) = (&access.investigator, &access.approver)
            && (investigator.principal == approver.principal
                || authorize(&investigator.token, &approver.token).is_ok())
        {
            return Err(Error::InvalidSource);
        }
        self.check_access = access;
        Ok(self)
    }

    /// Verify credentials through Core before the transport issues a session.
    ///
    /// # Errors
    /// Denies unknown keys, including valid SDK source credentials.
    pub fn check_actor(&self, token: &str) -> Result<CheckActor, Error> {
        for (credential, can_approve) in [
            (&self.check_access.approver, true),
            (&self.check_access.investigator, false),
        ] {
            if let Some(credential) = credential
                && authorize(token, &credential.token).is_ok()
            {
                return Ok(CheckActor {
                    principal: credential.principal.clone(),
                    can_run: true,
                    can_approve,
                    owner: false,
                });
            }
        }
        self.authorize_read(token)?;
        Ok(CheckActor {
            principal: "observer".to_owned(),
            can_run: false,
            can_approve: false,
            owner: false,
        })
    }
}
