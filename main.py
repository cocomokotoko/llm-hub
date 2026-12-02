#!/usr/bin/env python3
"""LLM Hub - main entry point.

A small local app that:
1. Downloads and installs GGUF models (Hugging Face).
2. Runs them locally via llama-cpp-python.
3. Gives the model FULL ACCESS to a local memory database
   (SQLite with a vector table) through an agent loop with tools.

Usage:
    python main.py pull <model-url>          # download a GGUF model
    python main.py list                      # list installed models
    python main.py chat <model-name>         # chat with DB tool access
"""

import argparse
import sys

import db
import downloader


def cmd_pull(url: str) -> None:
    path = downloader.download_model(url)
    print(f"Installed model at: {path}")


def cmd_list() -> None:
    for m in db.list_models():
        print(f"- {m['name']}  ({m['file_path']}, {m['size_bytes']} bytes)")


def cmd_chat(model_name: str) -> None:
    conn = db.connect()
    model_path = db.get_model_path(conn, model_name)
    if model_path is None:
        print(f"Model '{model_name}' not installed. Use 'pull' first.")
        sys.exit(1)
    conn.close()
    from agent import chat_loop  # heavy import only when needed
    chat_loop(model_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM Hub")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pull = sub.add_parser("pull", help="Download a GGUF model")
    p_pull.add_argument("url")

    sub.add_parser("list", help="List installed models")

    p_chat = sub.add_parser("chat", help="Chat with a model (DB tool access)")
    p_chat.add_argument("model")

    args = parser.parse_args()
    if args.cmd == "pull":
        cmd_pull(args.url)
    elif args.cmd == "list":
        cmd_list()
    elif args.cmd == "chat":
        cmd_chat(args.model)


if __name__ == "__main__":
    main()
