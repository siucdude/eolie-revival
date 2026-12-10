@AGENTS.md

## Claude Code specifics

- `AGENTS.md` (imported above) is the single source of truth for all tools. Put
  shared knowledge there, not here.
- Run the smoke test from `AGENTS.md` before saying a change works, and also
  exercise the touched feature with `python3 run_local.py`.
- Before writing code against GTK4 / libadwaita / WebKitGTK 6 APIs, check that the
  API exists with a quick introspection call, for example
  `python3 -c "import gi; gi.require_version('WebKit','6.0'); from gi.repository import WebKit; print(hasattr(WebKit.NetworkSession,'download_uri'))"`.
