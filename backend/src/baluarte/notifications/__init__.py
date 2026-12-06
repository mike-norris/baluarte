"""Notifications: the few things people must act on, sent to email and a chat webhook (FR-024).

Off by default: nothing leaves Baluarte until an administrator configures a channel
(docs/NOTIFICATIONS.md). TLS is always verified, secrets are sealed and never returned, and
messages carry no personal data.
"""
