#!/usr/bin/env python3
"""LLM Hub CLI - nieuwste versie - Windows .exe met auto-update.

Commands:
    python main.py preset list               # beschikbare presets tonen
    python main.py preset apply klein        # preset installeren (model downloaden)
    python main.py pull <model-url>          # GGUF-model downloaden
    python main.py list                      # geinstalleerde modellen
    python main.py chat <model-name>         # chatten met DB- en GitHub-tools
    python main.py key create <naam>         # API-sleutel (eenmalig zichtbaar)
    python main.py key list                  # sleutels (alleen prefix)
    python main.py key revoke <prefix>       # sleutel intrekken
    python main.py connector status          # connector-status tonen
    python main.py connector github <token>  # GitHub-token instellen (lokaal)
    python main.py update                    # auto-update check (nieuwste .exe)
"""

import argparse
import sys

import apikey
import connectors
import db
import downloader
import preset
import updater


def cmd_preset(args) -> None:
    if args.preset_cmd == "list":
        print("Beschikbare presets (nieuwste versie, Windows):")
        for name, cfg in preset.list_presets().items():
            print(f"- {name}: ctx {cfg['ctx_size']}, model {cfg['model_url'].rsplit('/', 1)[-1]}")
        print("Toepassen: python main.py preset apply <naam>")
    elif args.preset_cmd == "apply":
        try:
            cfg = preset.get_preset(args.name)
        except KeyError as exc:
            print(exc)
            sys.exit(1)
        print(f"Preset '{args.name}' wordt geïnstalleerd...")
        path = downloader.download_model(cfg["model_url"])
        conn = db.connect()
        preset.apply_preset(conn, args.name, str(path), path.stat().st_size,
                            path.name)
        conn.close()
        print(f"Klaar! Chat met: python main.py chat {path.name}")


def cmd_pull(url: str) -> None:
    path = downloader.download_model(url)
    print(f"Installed model at: {path}")


def cmd_list() -> None:
    conn = db.connect()
    for m in db.list_models(conn):
        print(f"- {m['name']}  ({m['file_path']}, {m['size_bytes']} bytes)")
    conn.close()


def cmd_chat(model_name: str) -> None:
    conn = db.connect()
    model_path = db.get_model_path(conn, model_name)
    conn.close()
    if model_path is None:
        print(f"Model '{model_name}' not installed. Use 'preset apply' or 'pull' first.")
        sys.exit(1)
    from agent import chat_loop  # heavy import only when needed
    chat_loop(model_path)


def cmd_key(args) -> None:
    conn = db.connect()
    if args.key_cmd == "create":
        raw = apikey.create_key(conn, args.name)
        print("API key created. Copy it NOW - it is not shown again:")
        print(raw)
    elif args.key_cmd == "list":
        rows = apikey.list_keys(conn)
        if not rows:
            print("No API keys yet. Create one with 'key create <naam>'.")
        for r in rows:
            status = "active" if r["revoked_at"] is None else "revoked"
            print(f"- [{status}] {r['name']}  {r['key_prefix']}...  "
                  f"(created {r['created_at']})")
    elif args.key_cmd == "revoke":
        n = apikey.revoke_key(conn, args.prefix)
        print("Revoked." if n else "No active key found with that prefix.")
    conn.close()


def cmd_connector(args) -> None:
    if args.connector_cmd == "status":
        print(connectors.github_status())
    elif args.connector_cmd == "github":
        print(connectors.set_github_token(args.token))
        print("De AI kan GitHub nu gebruiken via de gh_* tools tijdens het chatten.")


def cmd_update() -> None:
    print(updater.check_and_download())


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM Hub")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_preset = sub.add_parser("preset", help="Beheer LLM-presets")
    preset_sub = p_preset.add_subparsers(dest="preset_cmd", required=True)
    preset_sub.add_parser("list", help="Presets tonen")
    p_apply = preset_sub.add_parser("apply", help="Preset installeren")
    p_apply.add_argument("name", help="klein | gebalanceerd | kwaliteit")

    p_pull = sub.add_parser("pull", help="Download a GGUF model")
    p_pull.add_argument("url")

    sub.add_parser("list", help="List installed models")

    p_chat = sub.add_parser("chat", help="Chat with a model (DB + connector tools)")
    p_chat.add_argument("model")

    p_key = sub.add_parser("key", help="Manage API keys")
    key_sub = p_key.add_subparsers(dest="key_cmd", required=True)
    p_key_create = key_sub.add_parser("create", help="Create an API key")
    p_key_create.add_argument("name", help="Name/label for the key")
    key_sub.add_parser("list", help="List API keys (prefix only)")
    p_key_revoke = key_sub.add_parser("revoke", help="Revoke an API key")
    p_key_revoke.add_argument("prefix", help="Key prefix (first 8 characters)")

    p_conn = sub.add_parser("connector", help="Connectors beheren (o.a. GitHub)")
    conn_sub = p_conn.add_subparsers(dest="connector_cmd", required=True)
    conn_sub.add_parser("status", help="Connector-status tonen")
    p_gh = conn_sub.add_parser("github", help="GitHub-token instellen")
    p_gh.add_argument("token", help="GitHub Personal Access Token")

    sub.add_parser("update", help="Check for a newer version and download it")

    args = parser.parse_args()
    if args.cmd == "preset":
        cmd_preset(args)
    elif args.cmd == "pull":
        cmd_pull(args.url)
    elif args.cmd == "list":
        cmd_list()
    elif args.cmd == "chat":
        cmd_chat(args.model)
    elif args.cmd == "key":
        cmd_key(args)
    elif args.cmd == "connector":
        cmd_connector(args)
    elif args.cmd == "update":
        cmd_update()


if __name__ == "__main__":
    main()
