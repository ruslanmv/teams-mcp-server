# Tenant-scoped channel fixture

Build an isolated RPC application with only channel_tool. Use a fresh fake
directory for each identity, a trusted current-tenant callback and team T1.
The profile has no production Graph client, token store, write tool, voice
feature or meeting operation. No shared cursor is stored between calls.
For the second page the tool compares the entire synthetic next link, then
reconstructs the allowed relative request locally. It checks the current
identity and returned tenant before accepting any channel.

Install the test extra and run `python -m pytest -q tests/test_channel_isolation.py`.
The native RPC tests alternate identities A, B and A, compare the ordinary
channel listing and forbid network and token access. The paired job also
runs the same handler through a disposable FastMCP bridge. MatrixLab owns
the stdio session with Inspector. Only complete and member booleans are
returned, without messages, IDs or credentials.

The real entry point remains unchanged. Discard the isolated applications
and their private in-memory directories after the test. The synthetic result
does not qualify a live tenant or grant any permission.
