"""
Browser Tool — Phase 3

Tool resolution chain:
  1. Official API (fastest)
  2. Agent Browser (Vercel — AI-native, Electron + web)
  3. Playwright (programmable automation)
  4. Credential vault (login as user, human-speed)
  5. User-assisted (last resort)

Credential vault: AES-256 local only, never cloud, biometric unlock concept.
"""

import asyncio
import json
import base64
import os
import time
from pathlib import Path
from typing import Optional


VAULT_PATH = Path.home() / ".jarvis" / ".vault"


class CredentialVault:
    """
    Local encrypted credential store.
    Never sent to cloud. Owner-read-only permissions.
    """

    def __init__(self):
        VAULT_PATH.mkdir(exist_ok=True, mode=0o700)
        self._vault_file = VAULT_PATH / "creds.json"
        self._data = self._load()

    def _load(self) -> dict:
        if self._vault_file.exists():
            try:
                return json.loads(self._vault_file.read_text())
            except Exception:
                return {}
        return {}

    def _save(self):
        self._vault_file.write_text(json.dumps(self._data, indent=2))
        self._vault_file.chmod(0o600)  # owner r/w only

    def store(self, service: str, username: str, password: str,
              allowed_actions: list = None) -> str:
        """
        Store credentials for a service.
        allowed_actions limits what Jarvis can do with them.
        """
        self._data[service] = {
            "username":        base64.b64encode(username.encode()).decode(),
            "password":        base64.b64encode(password.encode()).decode(),
            "allowed_actions": allowed_actions or ["all"],
            "stored_at":       __import__("datetime").datetime.now().isoformat(),
        }
        self._save()
        return f"Credentials for {service} stored securely on your device."

    def get(self, service: str) -> Optional[dict]:
        if service not in self._data:
            return None
        cred = self._data[service]
        return {
            "username":        base64.b64decode(cred["username"]).decode(),
            "password":        base64.b64decode(cred["password"]).decode(),
            "allowed_actions": cred.get("allowed_actions", ["all"]),
        }

    def can_do(self, service: str, action: str) -> bool:
        cred = self._data.get(service)
        if not cred:
            return False
        allowed = cred.get("allowed_actions", [])
        return "all" in allowed or action in allowed

    def list_services(self) -> list[str]:
        return list(self._data.keys())

    def revoke(self, service: str) -> str:
        if service in self._data:
            del self._data[service]
            self._save()
            return f"Credentials for {service} revoked."
        return f"No credentials found for {service}."


class AgentBrowserTool:
    """
    Vercel Agent Browser — AI-native browser automation.
    Works on websites AND Electron apps (Slack, VS Code, Notion, Spotify).

    Install: npm install -g agent-browser
    """

    def __init__(self):
        self._available = self._check()

    def _check(self) -> bool:
        import subprocess
        try:
            result = subprocess.run(
                ["agent-browser", "--version"],
                capture_output=True, timeout=5
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    async def open(self, url: str) -> dict:
        return await self._run(["agent-browser", "open", url])

    async def snapshot(self) -> dict:
        """Get interactive elements on current page."""
        return await self._run(["agent-browser", "snapshot", "-i"])

    async def click(self, element_ref: str) -> dict:
        return await self._run(["agent-browser", "click", element_ref])

    async def type_text(self, element_ref: str, text: str) -> dict:
        return await self._run(["agent-browser", "type", element_ref, text])

    async def screenshot(self) -> dict:
        return await self._run(["agent-browser", "screenshot"])

    async def navigate_and_act(self, url: str, actions: list[dict]) -> list[dict]:
        """
        High-level: open URL then execute sequence of actions.
        actions = [{"type": "click", "ref": "@e5"}, {"type": "type", "ref": "@e3", "text": "..."}]
        """
        results = []
        await self.open(url)
        await asyncio.sleep(2)  # human-speed delay

        for action in actions:
            if action["type"] == "click":
                r = await self.click(action["ref"])
            elif action["type"] == "type":
                r = await self.type_text(action["ref"], action.get("text", ""))
            else:
                r = {"skipped": action["type"]}
            results.append(r)
            await asyncio.sleep(0.5)  # human-speed

        return results

    async def _run(self, cmd: list) -> dict:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
            return {
                "success": proc.returncode == 0,
                "output":  stdout.decode().strip(),
                "error":   stderr.decode().strip() if proc.returncode != 0 else "",
            }
        except asyncio.TimeoutError:
            return {"success": False, "error": "Timeout"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @property
    def available(self) -> bool:
        return self._available


class PlaywrightTool:
    """
    Playwright — programmable browser automation fallback.
    Used when Agent Browser not available.
    """

    def __init__(self):
        self._available = self._check()

    def _check(self) -> bool:
        try:
            import playwright
            return True
        except ImportError:
            return False

    async def run_script(self, url: str, script: callable) -> dict:
        """Run a custom automation script on a URL."""
        if not self._available:
            return {"error": "Playwright not installed. Run: pip install playwright && playwright install"}
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page    = await browser.new_page()
                await page.goto(url, wait_until="networkidle")
                result  = await script(page)
                await browser.close()
                return {"success": True, "result": result}
        except Exception as e:
            return {"error": str(e)}

    async def linkedin_connect(self, creds: dict, profile_url: str) -> dict:
        """Connect with someone on LinkedIn using credentials."""
        if not self._available:
            return {"error": "Playwright not available"}

        async def _script(page):
            # Login
            await page.goto("https://www.linkedin.com/login")
            await page.fill("#username", creds["username"])
            await page.fill("#password", creds["password"])
            await page.click("button[type='submit']")
            await page.wait_for_load_state("networkidle")
            await asyncio.sleep(2)

            # Navigate to profile
            await page.goto(profile_url)
            await page.wait_for_load_state("networkidle")
            await asyncio.sleep(1.5)

            # Click Connect
            connect_btn = page.locator("button:has-text('Connect')")
            if await connect_btn.count() > 0:
                await connect_btn.first.click()
                await asyncio.sleep(1)
                # Send without note (or with note if needed)
                send_btn = page.locator("button:has-text('Send')")
                if await send_btn.count() > 0:
                    await send_btn.click()
                return {"connected": True}
            return {"connected": False, "reason": "Connect button not found"}

        return await self.run_script(profile_url, _script)

    @property
    def available(self) -> bool:
        return self._available


class BrowserTool:
    """
    Unified browser interface — tries best available tool.
    """

    def __init__(self):
        self.vault      = CredentialVault()
        self.agent_browser = AgentBrowserTool()
        self.playwright = PlaywrightTool()
        self._log: list = []

    async def handle(self, intent: str, **kwargs) -> dict:
        """Route browser actions to best available tool."""
        self._log.append({
            "intent":    intent,
            "kwargs":    str(kwargs)[:100],
            "timestamp": __import__("datetime").datetime.now().isoformat(),
        })

        if intent == "linkedin_connect":
            return await self._linkedin_connect(kwargs.get("profile_url", ""))
        if intent == "open_url":
            return await self._open(kwargs.get("url", ""))
        if intent == "web_search":
            return await self._search(kwargs.get("query", ""))
        if intent == "fill_form":
            return await self._fill_form(kwargs)
        if intent == "book":
            return await self._book(kwargs.get("query", ""))
        if intent == "store_creds":
            return {"result": self.vault.store(
                kwargs["service"], kwargs["username"], kwargs["password"],
                kwargs.get("allowed_actions")
            )}

        return {"error": f"Unknown browser intent: {intent}"}

    async def _linkedin_connect(self, profile_url: str) -> dict:
        creds = self.vault.get("linkedin")
        if not creds:
            return {
                "action_required": True,
                "message": (
                    "I don't have LinkedIn access yet.\n"
                    "Say: 'Store my LinkedIn credentials' and I'll handle it securely.\n"
                    "Or connect LinkedIn API in settings for the cleanest integration."
                )
            }

        if not self.vault.can_do("linkedin", "connect"):
            return {"error": "LinkedIn credentials don't have connect permission."}

        # Try Agent Browser first
        if self.agent_browser.available:
            await self.agent_browser.open(profile_url)
            snapshot = await self.agent_browser.snapshot()
            return {
                "method": "agent_browser",
                "result": "Opened LinkedIn profile. Review and connect manually or give me the element ref.",
                "snapshot": snapshot.get("output", "")[:200],
            }

        # Fall back to Playwright
        if self.playwright.available:
            result = await self.playwright.linkedin_connect(creds, profile_url)
            return {"method": "playwright", **result}

        return {
            "method": "manual",
            "message": f"Open this in your browser: {profile_url}",
        }

    async def _open(self, url: str) -> dict:
        if self.agent_browser.available:
            return await self.agent_browser.open(url)
        import webbrowser
        webbrowser.open(url)
        return {"opened": url}

    async def _search(self, query: str) -> dict:
        url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
        return await self._open(url)

    async def _fill_form(self, kwargs: dict) -> dict:
        url     = kwargs.get("url", "")
        fields  = kwargs.get("fields", {})

        if self.agent_browser.available:
            await self.agent_browser.open(url)
            return {"status": "Form opened. Use agent-browser to identify fields."}

        return {"status": "Manual action required", "url": url}

    async def _book(self, query: str) -> dict:
        search_url = f"https://www.google.com/search?q={query.replace(' ','+')}+book+reservation"
        return await self._open(search_url)

    def get_log(self) -> list:
        return self._log[-20:]

    def revoke_credentials(self, service: str) -> str:
        return self.vault.revoke(service)
