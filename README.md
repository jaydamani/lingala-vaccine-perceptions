# lingala-vaccine-perceptions

A Pipecat AI voice agent built with a cascade pipeline (STT → LLM → TTS).

## Configuration

- **Bot Type**: Web
- **Transport(s)**: SmallWebRTC
- **Pipeline**: Cascade
  - **STT**: Gemini Transcribe Live
  - **LLM**: Google Gemini
  - **TTS**: ElevenLabs
- **Features**:
  - Transcription

## Setup

### Server

1. **Navigate to server directory**:

   ```bash
   cd server
   ```

2. **Install dependencies**:

   ```bash
   uv sync
   ```

3. **Configure environment variables**:

   ```bash
   cp .env.example .env
   # Edit .env and add your API keys
   ```

4. **Run the bot**:

   ```bash
   uv run bot.py
   ```

   The runner serves every transport; the caller selects which one (a web/mobile
   client picks its transport when it connects; a telephony provider connects to
   `/ws`). To talk to the bot locally, open http://localhost:7860/client. It runs
   over SmallWebRTC, a dev dependency that the Docker image (`uv sync --no-dev`)
   leaves out.

## Testing with evals

This project includes behavioral evals: scripted conversations that drive the bot headless — no live call needed. Starter scenarios live in `server/evals/`; edit them as your bot takes shape and copy them to add more.

The eval tooling is a dev dependency: `uv sync` installs it, and the Docker image, which syncs with `--no-dev`, leaves it out. A deployed bot needs nothing extra: `create_transport()` in `bot.py` builds the eval transport when the harness connects.

From `server/`, run the bot, then drive scenarios against it from a second terminal (the bot stays up across runs):

```bash
uv run bot.py
# In another terminal:
uv run pipecat eval run evals/starter_text.yaml -v    # fast text-mode check
uv run pipecat eval run evals/starter_audio.yaml -v   # full audio round trip (local models, no API keys)
```

`eval:` criteria are scored by a judge LLM — a local Ollama by default (`ollama pull gemma4:12b`). The comments in the scenario files cover the schema and how to use an OpenAI judge instead.

### Client

1. **Navigate to client directory**:

   ```bash
   cd client
   ```

2. **Install dependencies**:

   ```bash
   npm install
   ```

3. **Configure environment variables**:

   ```bash
   cp env.example .env.local
   # Edit .env.local if needed (defaults to localhost:7860)
   ```

   > **Note:** Environment variables in Vite are bundled into the client and exposed in the browser. For production applications that require secret protection, consider implementing a backend proxy server to handle API requests and manage sensitive credentials securely.


4. **Run development server**:

   ```bash
   npm run dev
   ```

5. **Open browser**:

   http://localhost:5173

## Project Structure

```
lingala-vaccine-perceptions/
├── server/              # Python bot server
│   ├── bot.py           # Main bot implementation
│   ├── evals/           # Behavioral eval scenarios
│   ├── pyproject.toml   # Python dependencies
│   ├── env.example      # Environment variables template
│   ├── .env             # Your API keys (git-ignored)
│   ├── Dockerfile       # Container image for Pipecat Cloud
│   └── pcc-deploy.toml  # Pipecat Cloud deployment config
├── client/              # Vanilla application
│   ├── src/             # Client source code
│   ├── package.json     # Node dependencies
│   └── ...
├── .gitignore           # Git ignore patterns
└── README.md            # This file
```

## Deploying to Pipecat Cloud

Deploying uses the Pipecat CLI's Pipecat Cloud plugin. Install the CLI with it:

```bash
uv tool install "pipecat-ai[cli]" --with pipecatcloud
```

This project is configured for deployment to Pipecat Cloud. You can learn how to deploy to Pipecat Cloud in the [Pipecat Quickstart Guide](https://docs.pipecat.ai/getting-started/quickstart#step-2-deploy-to-production).

Refer to the [Pipecat Cloud Documentation](https://docs.pipecat.ai/pipecat-cloud/introduction) to learn more about configuring, deploying, and managing your agents in Pipecat Cloud.

## Building with an AI coding agent

This project is ready for Claude Code, Codex, or another coding agent: `AGENTS.md` tells the agent how to extend, run, and test this bot.

### The Context Hub

The **Pipecat Context Hub** is a local index of Pipecat docs, examples, and API source that your agent queries over MCP, so it writes current APIs instead of outdated ones from its training data. `pipecat init` registers its MCP server with the coding agents it finds, unless you passed `--no-context-hub`; if yours isn't set up, run `pipecat context-hub install --no-refresh`. Build the index once, before your first session (a few minutes and about 900 MB):

```bash
pipecat context-hub refresh
```

The MCP server won't start against an empty index, and MCP servers load at session start, so restart a session that was already open. Re-run the same command after you upgrade Pipecat to pick up newer content. For an editor without a CLI, such as Cursor, VS Code, or Zed, `pipecat context-hub install --print-config` prints the config to paste. See the [Pipecat Context Hub docs](https://docs.pipecat.ai/api-reference/context-hub) for the full setup.

### Your first prompt: write a spec, not a wish

Your transport and services are already in place, so describe what the bot should do. A prompt like this gets a working bot on the first pass. Copy it and edit:

```text
Make this bot a voice assistant for my flower shop, Field & Flower, that
takes customer orders.

The bot should be able to:
  - list the available bouquets
  - check if a specific flower is in stock
  - add a flower to the order
  - get a summary of the order
  - set the delivery details
  - place the order
  - end the conversation

When the conversation starts, the bot greets the user with exactly:
"This is Field & Flower, your local flower shop. How can I help you today?"

This is a demo: use a mock backend for the flower data, and "place the
order" only needs to log the order.
```

- **List the capabilities.** Each line becomes a tool the bot can call; vague verbs become vague tools.
- **Quote wording that matters.** If a greeting, name, or phrase must be exact, give it verbatim; otherwise the LLM improvises.
- **Say what's mock and what's real**, so the agent builds the backend you asked for and nothing more.
- **Change services or transports in plain words** ("use a different TTS"); the agent swaps them in the existing bot.

Once the first version works, iterate one feature at a time. The agent checks its own work with the eval harness (see [Testing with evals](#testing-with-evals)), so "run the evals" is a fair ask after any change. It stops and asks for API keys rather than inventing them.

## Learn More

- [Pipecat Documentation](https://docs.pipecat.ai/)
- [Pipecat GitHub](https://github.com/pipecat-ai/pipecat)
- [Pipecat Examples](https://github.com/pipecat-ai/pipecat-examples)
- [Discord Community](https://discord.gg/pipecat)