# Telegram Bridge

An MCP server that lets [Claude Code](https://docs.anthropic.com/en/docs/claude-code) pause mid-task and ask you questions on Telegram — then resume once you reply.

Send notifications, ask free-text questions, or present clickable button choices. Works with multiple concurrent Claude sessions.

## Features

- **`send_telegram_message`** — Send notifications (fire & forget)
- **`ask_telegram_question`** — Ask a question and wait for a text reply
- **`ask_telegram_choice`** — Ask a question with inline keyboard buttons

## How it works

```
┌──────────────────────────────────────────────┐
│               DAEMON (single process)        │
│                                              │
│  ┌────────────┐    ┌──────────────────────┐  │
│  │ Telegram   │◄──►│  TCP Server :19876   │  │
│  │ Bot (poll) │    │                      │  │
│  └────────────┘    │  Session 1 → Future  │  │
│                    │  Session 2 → Future  │  │
│                    └──────────────────────┘  │
└──────────────────────────────────────────────┘
       ▲                   ▲      ▲
       │ Telegram API      │      │ TCP (JSON)
       ▼                   │      │
  ┌─────────┐         ┌───┴──┐ ┌─┴────┐
  │You (on  │         │ MCP  │ │ MCP  │
  │Telegram)│         │Sess 1│ │Sess 2│
  └─────────┘         └──────┘ └──────┘
                      Claude 1  Claude 2
```

A single **daemon** holds the Telegram bot connection and a TCP server on `localhost:19876`. Each Claude Code instance runs its own **MCP session** that connects to the daemon via TCP. The daemon routes replies back to the correct session by `message_id`.

The daemon is **auto-started** on the first tool call if it isn't already running.

## Setup

### Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

### 1. Create a Telegram Bot

1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` and follow the prompts
3. Copy the bot token (e.g. `123456:ABC-DEF...`)

### 2. Get your Chat ID

1. Message [@userinfobot](https://t.me/userinfobot) on Telegram
2. It will reply with your chat ID (a number like `123456789`)

### 3. Send your bot a message

Send any message to your new bot on Telegram. This is required so the bot can message you back (Telegram bots can't initiate conversations).

### 4. Configure Claude Code

Add to your project's `.mcp.json` (or `~/.claude/mcp.json` for global config):

```json
{
  "mcpServers": {
    "telegram-bridge": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/telegram-bridge", "telegram-bridge"],
      "env": {
        "TELEGRAM_BOT_TOKEN": "your-bot-token",
        "TELEGRAM_CHAT_ID": "your-chat-id"
      }
    }
  }
}
```

Replace `/path/to/telegram-bridge` with the absolute path to where you cloned this repo.

### Optional environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `TIMEOUT_MINUTES` | `5` | How long to wait for a reply before timing out |
| `TELEGRAM_BRIDGE_PORT` | `19876` | TCP port for daemon ↔ session communication |

## Usage

Once configured, Claude Code can use the tools automatically. You can also ask Claude to use them explicitly:

> "Send me a message on Telegram when the build is done"

> "Ask me on Telegram which database migration strategy to use"

### Tools

#### `send_telegram_message`

Sends a one-way notification. Supports Markdown.

```
message: "Build completed successfully. 42 tests passed."
```

#### `ask_telegram_question`

Sends a question and blocks until you reply. You can reply by:
- **Replying directly** to the question message (always routes to the correct question)
- **Sending a new message** (resolves the most recent pending question)

```
message: "The API returns both XML and JSON. Which format should I parse?"
timeout_minutes: 10  # optional
```

#### `ask_telegram_choice`

Sends a question with inline keyboard buttons. Tap a button to respond instantly.

```
message: "Which deployment target?"
options: ["staging", "production", "both"]
timeout_minutes: 5  # optional
```

You can also ignore the buttons and type a custom reply instead.

## Multiple concurrent sessions

The daemon + session architecture ensures multiple Claude instances work correctly in parallel:

- Each question gets a unique `message_id` from Telegram
- **Reply to a specific message** → routed to the session that asked it
- **Button tap** → always routed correctly via `message_id`
- **Free text message** (no reply) → resolves the most recent pending question

## Security

- The TCP server binds to `127.0.0.1` only — not accessible from the network
- Every request is authenticated with a token derived from your bot token (SHA-256 hash)
- Only processes that know the bot token can communicate with the daemon
- The bot only accepts messages from your configured `TELEGRAM_CHAT_ID`
- TCP message size is capped at 1 MB, timeouts are capped at 30 minutes

## Running the daemon manually

The daemon starts automatically, but you can also run it manually:

```bash
TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... uv run telegram-bridge-daemon
```

## Development

```bash
git clone https://github.com/llmpilot/telegram-bridge.git
cd telegram-bridge
uv sync
```

## License

[MIT](LICENSE)

## Credits

Inspired by [claude-slack-bridge](https://github.com/tomeraitz/claude-slack-bridge) and [agent-reachout](https://github.com/vibe-with-me-tools/agent-reachout).
