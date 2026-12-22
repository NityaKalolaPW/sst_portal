# Admin issues and user notifications

The user explicitly requested admin-written issues that notify other users and delegated the delivery choice. This implementation uses in-app notifications. It does not send email, browser push or external messages.

## Behavior

- An administrator enters a title, details and optional HTTPS source URL, then selects **Publish & notify everyone**.
- The server verifies the administrator role and stores the issue once in the workspace database. Retrying the same publication after an uncertain network response does not create a duplicate.
- Every signed-in user can see the issue. Other users have an unread notification; the author's own publication is treated as already read. Existing history is also visible to newly provisioned users.
- A user selects **Mark as read** explicitly. This changes only that user's read state and does not mean the issue is resolved or an operational action was completed.
- Open, visible app sessions check for updates every 10 seconds and on focus. Offline or signed-out users see persistent history after returning. No guarantee of operating-system delivery is claimed.
- Search titles, details and publisher names; filter unread posts; page through older updates in groups of 50. The notification badge counts all unread issues, irrespective of the current search/page.
- Publications are immutable in this version. Editing, resolution, replacement, expiry, categories, severity, escalation deadlines and acknowledgement workflows remain outside this confirmed slice.

## Local access setup

Local sessions have real server-enforced roles; there is no client-side role switch or public signup. They are a development access mechanism, not PW Google SSO. Users are provisioned by the operator of this local workspace.

Create an admin access link (choose your own name; do not overwrite an existing link file):

```powershell
python scripts/manage_users.py invite --name "Workspace admin" --role admin --output local/admin-access.txt
```

Create an agent account:

```powershell
python scripts/manage_users.py invite --name "Agent display name" --role agent --output local/agent-access.txt
```

Open the appropriate private link in a browser. To test multiple users on one machine, use separate browser profiles/private sessions. Tabs within the same browser profile share the same signed-in account.

For an existing user's next sign-in, retain their identity and read history:

```powershell
python scripts/manage_users.py list
python scripts/manage_users.py invite --user-id 2 --output local/returning-access.txt
```

Use the actual ID from `list`; the number above is illustrative. Reissuing invalidates older unused access links for that user. No links are automatically sent to anyone.

Access links are single-use, expire after 24 hours and carry their token in a URL fragment, not the HTTP request URL. The app removes the fragment immediately and exchanges it for an HttpOnly, SameSite=Strict session cookie. Sessions expire after 12 hours and logout invalidates the current session. Raw invite/session tokens are not stored in the database. These durations are engineering defaults for the local preview, not business SLAs.

## Persistence and boundary

The Python standard-library SQLite store is `local/announcements.sqlite3`, ignored by Git and inaccessible through static routes. It is separate from source-sheet exports and other projects. It stores only local user names/roles, hashed access/session tokens, issue content and per-user read state. No student records, payments or entitlements are collected.

Only the newly authorized announcement endpoints accept application writes. The source directory, spreadsheets, forms and original documents remain read-only. Server-side role checks, parameterized SQL, bounded JSON requests, same-origin/custom-header checks and text-only rendering protect this local feature.

The server still binds to 127.0.0.1. Users must connect to the same running server for shared updates; another person's localhost points to their own machine. Real team rollout needs private hosting, HTTPS, PW identity/vendor access, operational monitoring and deployment design. Do not expose the Python development server to the internet. OS notification permissions and background push are not required for the current feature.

No real issues are seeded. A blank feed is expected until an administrator publishes an actual update. Synthetic test broadcasts are confined to temporary test databases.

## Validation

Tests cover admin/agent authorization, role-spoof rejection, two-user broadcast delivery, independent read state, persistence across store restart, offline history, token expiry/replay/logout, reissued access, idempotent publication, validation, search/unread filters and pagination. HTTP tests cover cookies, Host/Origin/custom-header checks and input limits. Browser visual/manual acceptance remains outstanding when no browser is available in the session.
