# Changelog

## 1.9.5

- Show the latest invoice amount in RON instead of its internal identifier. Update the optional new-invoice automation to observe the identifier attribute.
- Bundle a local integration icon for Home Assistant versions with local branding support.

## 1.9.4

- Verify TLS, keep authentication out of process arguments and verbose logs, and bound request time. Renew sessions once on authentication errors and pause briefly after HTTP 429.
- Separate credit, reported balance, payable amount and last invoice amount. Preserve unknown rather than substituting zero; retain valid cached data with freshness indicators.
- Scope each Lovelace card to one contract and render upstream values as text.
- Add contract selection, native reauthentication, redacted diagnostics and optional notification examples.
- Require Home Assistant 2025.12.0 or later. Migration removes persisted session tokens and preserves existing identifiers. Replace manually installed card resources separately.
