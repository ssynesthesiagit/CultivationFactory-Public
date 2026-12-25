"""The command lines of the model accounts that programs on this computer are signed in to."""
from __future__ import annotations

ACCOUNT_CLI_PRESETS: dict[str, tuple[str, list[str]]] = {
    "claude": ("Claude account", [
        "claude", "-p", "--tools", "", "--no-session-persistence", "--strict-mcp-config",
        "--setting-sources", "", "--output-format", "text",
    ]),
    "codex": ("ChatGPT account (Codex)", [
        "codex", "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
        # Keep account auth but don't load user MCP servers or enable access tools.
        "--ignore-user-config", "--ignore-rules", "--disable", "shell_tool",
        "--disable", "apps", "--disable", "plugins", "--disable", "browser_use",
        "--disable", "computer_use", "--disable", "multi_agent", "--disable", "image_generation",
        "-c", 'web_search="disabled"', "-",
    ]),
}
