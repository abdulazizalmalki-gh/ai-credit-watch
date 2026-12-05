"""Frontend contract tests.

The page is plain HTML/CSS/JS with no build step, so these tests pin down the
seams that a typo would silently break: every element the script looks up must
exist in index.html, and the asset paths must resolve.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")


def test_static_assets_exist_and_are_not_empty():
    for asset in ("index.html", "app.js", "style.css"):
        path = STATIC / asset
        assert path.is_file(), f"{asset} missing"
        assert path.stat().st_size > 200, f"{asset} looks truncated"


def test_every_element_looked_up_by_js_exists_in_html():
    wanted = set(re.findall(r'document\.getElementById\("([^"]+)"\)', JS))
    assert wanted, "expected the script to look up elements by id"
    present = set(re.findall(r'\bid="([^"]+)"', HTML))
    assert wanted <= present, f"ids missing from index.html: {sorted(wanted - present)}"


def test_html_loads_the_assets_that_exist():
    for match in re.findall(r'(?:src|href)="(/static/[^"]+)"', HTML):
        # asset URLs may carry a ?v= cache-buster; the file on disk is the path
        assert (STATIC / Path(match.split("?")[0]).name).is_file(), f"index.html references missing {match}"


def test_frontend_never_renders_a_full_key():
    # Only the masked hint from the API is displayed; the script must not ask for
    # or print anything resembling a raw key.
    assert "key_hint" in JS
    assert not re.search(r"\b(?:sk|sk-or)-[A-Za-z0-9]", JS)


def test_frontend_calls_the_documented_endpoints():
    assert "/api/balances" in JS


def test_emphasized_balance_lines_render_bold():
    """The API's `emphasis` flag must reach the row as the CSS bold class."""
    assert 'b.emphasis ? "strong" : ""' in JS
    assert re.search(r"\.lines li\.strong \.k, \.lines li\.strong \.val \{ font-weight: 700", CSS)


def test_percent_values_render_with_a_percent_sign():
    """A used-% line must read '23.86%', not a bare unitless number."""
    assert 'if (currency === "%")' in JS


def test_frontend_hides_unconfigured_providers():
    """No placeholder card unless the server opts in; the env var is named in the footer."""
    assert "show_unconfigured" in JS
    assert "configured" in JS
    assert 'id="missing"' in HTML


def test_frontend_handles_the_abuse_blocker():
    """The 429 contract: surface it, disable the button, honour retry_after."""
    assert "429" in JS
    assert "retry_after" in JS
    assert "retry in" in JS
    assert 'id="cooldown"' in HTML


# The relay copy button must survive http:// pages, where navigator.clipboard
# is undefined — the execCommand fallback and the select-and-Ctrl+C last resort
# are load-bearing; pin them so a refactor can't silently drop the fallback.
@pytest.mark.parametrize("needle", ["isSecureContext", "execCommand", "press Ctrl+C"])
def test_copy_button_has_non_secure_context_fallback(needle):
    assert needle in JS


def test_windows_relay_command_is_cmd_cross_shell_safe():
    """One command line that works in CMD, PowerShell 5.1 and PowerShell 7+.

    `;` separates statements in PowerShell but not CMD, and `&&` only became a
    PowerShell separator in v7 — so the Windows branch wraps the shared
    `curl … && python …` chain in `cmd /c "…"`. Pin it so a regression back to
    shell-specific syntax fails loudly, and pin that the server URL and pairing
    code stay dynamic (no hardcoded host or code).
    """
    download = re.search(r"const download = `([^`]*)`", JS)
    assert download, "expected a single shared download+run chain"
    chain = download.group(1)
    assert "; " not in chain, "CMD does not chain with ';' — must use &&"
    assert "&&" in chain, "python must run only after a successful download"
    assert chain.startswith("${fetchCmd} ") and " ${runCmd} " in chain
    assert "${origin}/static/link-relay.py" in chain
    assert "--server ${origin}" in chain and "--code ${body.code}" in chain
    # No baked-in host, port or pairing code in the chain.
    assert not re.search(r"https?://\d|\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", chain)
    # Windows wraps that exact chain in cmd /c "…"; other shells use it bare.
    assert re.search(r'const command = win \? `cmd /c "\$\{download\}"` : download;', JS), \
        "Windows command must be cmd /c \"…\" around the shared chain"


def test_secret_like_strings_are_not_hardcoded_in_assets():
    for asset, text in (("index.html", HTML), ("app.js", JS), ("style.css", CSS)):
        assert not re.search(r"(?i)(api[_-]?key|bearer)\s*[:=]\s*[\"'][^\"']{12,}", text), asset


@pytest.mark.parametrize(
    "needle", ["127.0.0.1", "docker run", "CREDIT_WATCH_BIND", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY"]
)
def test_help_block_tells_users_where_keys_go(needle):
    assert needle in HTML
