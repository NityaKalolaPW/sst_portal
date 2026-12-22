# Local pilot review

This checklist is ready for an SST reviewer with a browser. The items below remain pending until a person performs them; automated test results do not constitute pilot acceptance.

Start with the README commands and open http://127.0.0.1:8765. The directory uses the local source snapshot. Admin issues are shared persistently among users of this same local server; PW SSO, remote hosting and external push/email are not configured.

## Agent lookup checks

| Check | Expected behavior | Result / reviewer notes |
| --- | --- | --- |
| Open Forms directory | 16 forms; each has a name, source purpose, fill-by label and original form link | Pending |
| Select Filled by Agent | 7 forms; student-only forms excluded | Pending |
| Select Filled by Student | 9 forms; agent-only forms excluded | Pending |
| Combine Batch group with Student | 4 forms, with source instructions preserved | Pending |
| Search for same price | Same-price shift form appears; view instructions identifies Agent as filler | Pending |
| Search for unrelated nonsense, then clear filters | Honest no-match state, then directory results return | Pending |
| Open Escalation contacts | 71 entries across category, language, board, product, Tech and ECOM mappings | Pending |
| Search ACCA | No resolved contact asserted; both conflicting rows remain in the source-review register | Pending |
| View Warehouse | L1/L2 retained; generic L3 placeholder displayed as not supplied | Pending |
| View Post Delivery | Responsibility distinctions retained in full contact details | Pending |
| Open form instructions and source link | Full original purpose visible; source link points to correct tab and row | Pending |
| Inspect a tracker title without a URL | Honest unavailable-link message; no invented link | Pending |
| Open an original form | Correct destination opens in a new tab; do not submit the form during this review | Pending |
| Inspect observation timestamp | IST observation time shown separately from source-file modification time | Pending |

## Browser and keyboard checks

- At desktop and narrow mobile widths, check readable text, accessible filters and no horizontal page overflow.
- Navigate with Tab and Shift+Tab; confirm visible focus indicators and descriptive link/button names.
- Press `/` outside an input to focus search. Typing `/` in search must remain normal text entry.
- Open details using the keyboard; confirm focus stays within the native dialog. Press Escape and confirm focus returns to the opening button.
- Confirm source descriptions and names appear as text, including angle brackets and line breaks where supplied.
- Confirm there are no mock incidents, operational metrics, generated policy replies or fake sign-in controls.

## Feedback to collect

Record the search term, directory entry/source row, expected information and observed behavior. Keep student records, payment information and credentials out of feedback. Source-content corrections remain separate from application defects; the original sources are read-only during this review.

Before planning a shared pilot, resolve the relevant questions in open-decisions.md: pilot scope/content versions, disputed contacts, and PW hosting/SSO/vendor access. This checklist creates no new policy, operational SLA or approval role.

## Admin issue notifications

Use separately provisioned local admin and agent access links from announcements.md, in distinct browser profiles. All items below require manual browser validation and remain pending.

1. Admin sees Publish an issue; agent does not. Agent API calls attempting to publish must be rejected.
2. Admin publishes a clearly labelled synthetic validation issue only in a disposable test workspace. Do not seed test incidents into the actual source workspace.
3. Two agent sessions on the same server see the notice and badge within the visible-session refresh interval (10 seconds).
4. One agent marks it read; only their badge clears. The other agent retains an unread notification.
5. Close and reopen an agent session; history/read state remains. A user who was offline sees the update after returning.
6. Search updates and filter unread; confirm badge still reflects total unread across all pages.
7. Logout; issue content is cleared from view and publishing is unavailable. Reissue access for the same user ID and confirm read history remains.
