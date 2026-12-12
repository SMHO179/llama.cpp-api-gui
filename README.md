# llama.cpp-api-gui

A lightweight desktop client for running and interacting with local LLMs through [llama.cpp](https://github.com/ggml-org/llama.cpp).

Built with Python and PyQt6, featuring a minimal interface, Persian RTL support, and the **AradVf** Persian typeface.

## Features

- Connect to local llama.cpp servers
- OpenAI-compatible API integration
- Minimal dark interface
- Persian language and RTL support
- **AradVf Persian font integration**
- Configurable API endpoint and model
- Conversation history
- Slash command system with Fish-like completion and Persian UI messages

## Slash Commands

Type `/` in the input to open the suggestion popup. Keep typing to filter it.
Use `Up`/`Down` to move, `Tab` or `Right` to accept a suggestion, `Enter` to
run the command, and `Ctrl+Enter` to send a normal message. The `Send` button
still works as before.

| Command | Description |
| --- | --- |
| `/help` | Show all commands and their usage |
| `/clear` | Clear the visible chat history (the API history is kept) |
| `/reset` | Start a new conversation |
| `/model [name]` | Show or change the current model |
| `/models` | Fetch the model list from the API asynchronously |
| `/system [text]` | Show or change the system prompt |
| `/temperature [0-2]` | Show or change the temperature |
| `/context` | Show approximate context usage |
| `/stats` | Show conversation statistics |
| `/copy` | Copy the last assistant answer to the clipboard |
| `/read` | Pick a text file and put its content in the input (nothing is sent automatically) |

`/read` accepts `txt`, `md`, `py`, `go`, `json`, `yaml`, `yml` and `log` files
up to 512 KiB. Arguments are parsed with shell-like quoting, so values
containing spaces can be quoted, for example `/model "my model"`.

Commands are registered in `commands/registry.py`, parsed in
`commands/dispatcher.py`, completed in `commands/completer.py`, and model
discovery runs in `workers/api_worker.py`. Adding a command only requires a
new `Command(...)` registration in `ChatWindow.register_commands()`.

## Tests

```bash
python -m unittest discover -s tests -v
```

## Requirements

- Python 3.11+
- PyQt6
- A running llama.cpp server

## Getting Started

```bash
git clone https://github.com/SMHO179/llama.cpp-api-gui.git
cd llama.cpp-api-gui

pip install -r requirements.txt
```

Start your llama.cpp server, then run the application.

for example :
```bash
llama server -hf Qwen/Qwen3-8B-GGUF:Q4_K_M -ngl 20 -c 8192 --port 1234
```

## Fonts

This project uses **AradVf**, a Persian variable typeface, to provide a better Persian typography experience.

## License

MIT License
