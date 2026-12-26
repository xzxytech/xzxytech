# Discord → Trello Workflow Bot (Demo)

Turn a Discord command into a tracked task card, move it through
`todo → doing → done`, and get a daily summary — without copy-pasting between
chat and board.

> **Honest scope:** this is a **self-built demo** using **synthetic data**.
> The Trello board is a local mock (JSON-shaped lists/cards) and Discord
> messages are sample inputs. **No real Discord or Trello account is
> connected, and sending is mock/disabled** — the code only returns the reply
> text a real bot would post. No client results are claimed.

## The problem

Teams agree tasks in Discord, then someone re-types them into Trello — or
nobody does, and the task is lost. Status updates live in chat threads, so
"what is overdue and who owns it?" takes manual digging.

## How it works

```mermaid
flowchart LR
    A["Discord message<br/>!task Fix login @alice due:2026-12-30"] --> B{Role check<br/>manager / admin?}
    B -- no --> C["⛔ Permission denied reply<br/>nothing changes"]
    B -- yes --> D{Idempotency key<br/>seen before?}
    D -- yes --> E["↩️ Duplicate ignored<br/>returns original card"]
    D -- no --> F["Create card in mock board [todo]"]
    F --> G["!move CARD-001 doing / done"]
    G --> H["!report → daily summary<br/>by status, assignee, overdue"]
```

Commands:

| Command | Who | Effect |
|---|---|---|
| `!task <title> @assignee due:YYYY-MM-DD` | manager/admin | Create card in `todo` |
| `!move <CARD-001> <todo\|doing\|done>` | manager/admin | Move card between lists |
| `!board` | anyone | Show all lists/cards |
| `!report [YYYY-MM-DD]` | anyone | Daily summary: totals, per-assignee, overdue, due today |
| `!help` | anyone | Command list |

Duplicate protection: each create is keyed by Discord message ID (or an
explicit `key:<value>` in the command). Re-sending the same command returns
the original card and creates nothing.

## Run it

Python 3.10+, standard library only — zero paid dependencies, no install step.

```bash
python3 demo.py                              # synthetic messages -> mock board + replies
python3 -m unittest discover -s tests -v     # 12 tests
```

## Real demo output

Actual output of `python3 demo.py` on the bundled synthetic messages
(`examples/sample_messages.json`); final board snapshot is written to
`examples/board_snapshot.json`:

```text
[lead_lena / manager] !task Fix checkout login redirect @alice due:2026-12-27
✅ Created CARD-001 in [todo]: Fix checkout login redirect → @alice, due 2026-12-27 (mock board, not real Trello)
------------------------------------------------------------
[lead_lena / manager] !task Draft release notes @bob due:2026-12-26
✅ Created CARD-002 in [todo]: Draft release notes → @bob, due 2026-12-26 (mock board, not real Trello)
------------------------------------------------------------
[lead_lena / manager] !task Review supplier invoice @alice due:2026-12-30
✅ Created CARD-003 in [todo]: Review supplier invoice → @alice, due 2026-12-30 (mock board, not real Trello)
------------------------------------------------------------
[lead_lena / manager] !task Fix checkout login redirect @alice due:2026-12-27
↩️ Duplicate ignored: this command was already processed as CARD-001 (Fix checkout login redirect, todo). No new card created.
------------------------------------------------------------
[intern_ivy / member] !task Book the venue @ivy due:2026-12-29
⛔ Permission denied: @intern_ivy cannot create cards. Required role: manager or admin. No change was made.
------------------------------------------------------------
[lead_lena / manager] !move CARD-001 doing
🔀 Moved CARD-001 (Fix checkout login redirect) to [doing].
------------------------------------------------------------
[ops_omar / admin] !move CARD-002 done
🔀 Moved CARD-002 (Draft release notes) to [done].
------------------------------------------------------------
[intern_ivy / member] !move CARD-003 done
⛔ Permission denied: @intern_ivy cannot move cards. Required role: manager or admin. No change was made.
------------------------------------------------------------
[lead_lena / manager] !board
[todo] (1)
  CARD-003 Review supplier invoice (@alice, due 2026-12-30)
[doing] (1)
  CARD-001 Fix checkout login redirect (@alice, due 2026-12-27)
[done] (1)
  CARD-002 Draft release notes (@bob, due 2026-12-26)
------------------------------------------------------------
[lead_lena / manager] !report 2026-12-27
📋 Daily report — 2026-12-27
Total: 3 | todo: 1 | doing: 1 | done: 1

By assignee:
- @alice: todo 1, doing 1, done 0
- @bob: todo 0, doing 0, done 1

Overdue (0):
- none
Due today (1):
- CARD-001 Fix checkout login redirect (@alice, doing)
------------------------------------------------------------
Mock board snapshot written to examples/board_snapshot.json (3 cards). Sending is mock/disabled: no Discord or Trello account was touched.
```

## Tests

12 automated tests, all passing (`python3 -m unittest discover -s tests -v`):
card creation/parsing, duplicate message ID, explicit idempotency key,
permission denial on create and on move, status moves, unknown card / bad
status, invalid due date, empty title, daily-report counts with
overdue/due-today, board/help/unknown-command/plain-chat handling.

## Limitations of this demo

- Mock board only: in-memory state with a JSON snapshot; no persistence
  across restarts, no real Trello API calls.
- Prefix commands on synthetic input; no Discord gateway, slash commands,
  buttons, or threads.
- Single board, three fixed lists (`todo/doing/done`), one assignee per card.
- No Trello → Discord change notifications (webhook/polling), no hosting,
  retries, or alerting.

## Connecting it for real — what the client provides

1. A Discord application + **bot token** (client-owned, from the Discord
   Developer Portal) and permission to invite the bot to the server.
2. **Trello API key + token** and the target board/list IDs.
3. The role names allowed to create/move cards, and the channel for the
   daily report.
4. A host to run it on (any small VPS/container host the client chooses).

Credentials would live in environment variables, never in code. Production
scope (slash commands, persistence, two-way sync, deployment) is quoted after
seeing the client's board/channel setup.

## Project layout

```text
workflow_bot/core.py        parsing, permissions, idempotency, mock board, report
demo.py                     runs the synthetic sample end to end
examples/sample_messages.json
examples/board_snapshot.json  generated by demo.py
tests/test_bot.py           12 tests
docs/learning-notes.md      structure study of similar open-source bots
docs/client-qa.md           honest client Q&A
```
