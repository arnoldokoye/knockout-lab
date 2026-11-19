"""Run `codex exec` with no inherited user context, and prove it.

Each call gets a fresh CODEX_HOME that holds only a symlink to the existing
login (the credential is never read or copied), an empty working directory in
the per-user system temp folder, no user config, no exec-policy rules, no MCP
servers, no hooks, plugins, apps, skills or tools, and a deny-root filesystem
profile with network off. `verify_prompt_input` renders the exact model-visible
prompt under the same settings and fails closed if any context marker appears.
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

DISABLED_FEATURES = (
    "apps", "plugins", "remote_plugin", "plugin_sharing", "hooks", "browser_use",
    "browser_use_external", "browser_use_full_cdp_access", "computer_use",
    "in_app_browser", "multi_agent", "goals", "image_generation", "skill_search",
    "tool_suggest", "shell_tool", "unified_exec", "workspace_dependencies",
    "worktrees", "mentions_v2", "skill_mcp_dependency_install", "web_search",
)
PERMISSIONS = (
    'permissions.sealed={filesystem={":root"="deny",":minimal"="read",'
    '":workspace_roots"={"."="read"},":tmpdir"="deny",":slash_tmp"="deny"},'
    "network={enabled=false}}"
)
# Words that must never appear in the model-visible prompt of a sealed call.
# Codex's own base instructions mention SKILL.md, AGENTS.md and an example
# `mcp__ologs__...` tool name generically; those are vendor text, so the markers
# target actual loaded context: names, repos, skill lists, real MCP tools,
# AGENTS.md bodies and memories.
FORBIDDEN_MARKERS = (
    "arnold", "okoye", "claude", "anthropic", "psu.edu", "penn state",
    "internship-hunter", "jobhunt", "hothand", "knockout-lab", "duet",
    "conv-index", "agent-mail", "(file: r0/", "skill roots",
    "mcp__codex_apps", "mcp__conv", "mcp__claude", "instructions for /",
    "<user_instructions>", "memory_summary", "/users/",
)


def _temp_root():
    try:
        root = os.confstr("CS_DARWIN_USER_TEMP_DIR")
    except (ValueError, OSError, AttributeError):
        root = None
    return root or tempfile.gettempdir()


def _codex_bin():
    return os.environ.get("CODEX_BIN") or shutil.which("codex") or "codex"


def _permissions(codex_bin):
    binary = Path(shutil.which(codex_bin) or codex_bin).absolute()
    paths = {str(binary.parent), str(Path(os.path.realpath(binary)).parents[1])}
    extra = "".join(f",{json.dumps(path)}=\"read\"" for path in sorted(paths))
    return PERMISSIONS.replace("},network=", extra + "},network=", 1)


def _config_args(codex_bin):
    args = ["-c", "mcp_servers={}", "-c", "skills.include_instructions=false",
            "-c", 'default_permissions="sealed"',
            "-c", _permissions(codex_bin)]
    for feature in DISABLED_FEATURES:
        args += ["-c", f"features.{feature}=false"]
    return args


class _Sealed:
    def __enter__(self):
        auth = Path("~/.codex/auth.json").expanduser()
        if not auth.is_file():
            raise RuntimeError("codex login required")
        root = _temp_root()
        self.home = tempfile.mkdtemp(prefix="kh-", dir=root)
        self.cwd = tempfile.mkdtemp(prefix="kc-", dir=root)
        (Path(self.home) / "auth.json").symlink_to(auth)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_HOME")}
        self.env["CODEX_HOME"] = self.home
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.home, ignore_errors=True)
        shutil.rmtree(self.cwd, ignore_errors=True)


def render_prompt_input(model, effort, probe="PING"):
    codex_bin = _codex_bin()
    with _Sealed() as box:
        cmd = [codex_bin, "debug", "prompt-input", "-c", f'model="{model}"',
               "-c", f'model_reasoning_effort="{effort}"', *_config_args(codex_bin), probe]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                                cwd=box.cwd, env=box.env)
    if result.returncode != 0:
        raise RuntimeError(f"prompt-input failed: {result.stderr.strip()[-800:]}")
    return result.stdout


def verify_prompt_input(model, effort):
    """Return (bytes, hits). Raises if any forbidden marker is model-visible."""
    rendered = render_prompt_input(model, effort)
    lowered = rendered.lower()
    hits = {marker: lowered.count(marker.lower()) for marker in FORBIDDEN_MARKERS
            if marker.lower() in lowered}
    if hits:
        raise RuntimeError(f"sealed prompt leaks context: {hits}")
    return len(rendered), rendered


def run(prompt, model, effort, timeout=240, output_schema=None):
    """Run one sealed codex exec; return (last_message_text, stderr_tail).

    output_schema: optional path to a JSON Schema. It is copied into the temp
    home (never the model's workspace) and passed as --output-schema.
    """
    codex_bin = _codex_bin()
    with _Sealed() as box:
        out = Path(box.home) / "last_message.txt"
        schema_args = []
        if output_schema is not None:
            schema_copy = Path(box.home) / "output_schema.json"
            shutil.copyfile(output_schema, schema_copy)
            schema_args = ["--output-schema", str(schema_copy)]
        cmd = [codex_bin, "exec", "--skip-git-repo-check", "--ephemeral",
               "--ignore-user-config", "--ignore-rules", "-m", model,
               "-c", f'model_reasoning_effort="{effort}"', *_config_args(codex_bin),
               *schema_args, "-o", str(out), "-"]
        result = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                timeout=timeout, cwd=box.cwd, env=box.env)
        if result.returncode != 0:
            raise RuntimeError(f"codex exited {result.returncode}: {result.stderr.strip()[-800:]}")
        text = out.read_text(encoding="utf-8").strip() if out.exists() else result.stdout.strip()
    return text, result.stderr[-2000:]
