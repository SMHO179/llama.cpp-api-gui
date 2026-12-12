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
