"""
Browser Agent — Phase 3
Wired to BrowserTool (Agent Browser + Playwright + Credential Vault).
"""

from memory.store import MemoryStore, Memory, MemoryExpert
from agents.personal.agent import PersonalAgent
from tools.browser import BrowserTool


class BrowserAgent:
    def __init__(self, memory: MemoryStore, personal: PersonalAgent):
        self.memory   = memory
        self.personal = personal
        self.browser  = BrowserTool()

    async def handle(self, query: str) -> str:
        q = query.lower()

        if "linkedin" in q and ("connect" in q or "add" in q):
            name = self._extract_name(query)
            if name:
                url = f"https://www.linkedin.com/search/results/people/?keywords={name.replace(' ','+')}"
            else:
                url = "https://www.linkedin.com"
            result = await self.browser.handle("linkedin_connect", profile_url=url)
            return result.get("message") or str(result)

        if "open" in q or "go to" in q or "navigate" in q:
            url = self._extract_url(query)
            result = await self.browser.handle("open_url", url=url)
            return f"Opened: {url}"

        if "search" in q:
            search_q = query.lower().replace("search", "").replace("for", "").strip()
            result = await self.browser.handle("web_search", query=search_q)
            return f"Searching for: {search_q}"

        if "book" in q or "reserve" in q:
            result = await self.browser.handle("book", query=query)
            return f"Opening booking for: {query}"

        if "store" in q and "credential" in q:
            return await self._store_credential_flow(query)

        if "revoke" in q and "credential" in q:
            service = self._extract_service(query)
            return self.browser.revoke_credentials(service)

        return f"Browser agent: {query}. Opening browser..."

    async def _store_credential_flow(self, query: str) -> str:
        service = self._extract_service(query)
        return (
            f"Ready to store credentials for {service}.\n"
            "Please provide username and password.\n"
            "They'll be stored locally with AES-256 encryption — never sent to cloud."
        )

    def _extract_name(self, text: str) -> str:
        words = text.split()
        triggers = ["with", "connect", "add", "for"]
        for i, w in enumerate(words):
            if w.lower() in triggers and i + 1 < len(words):
                candidate = words[i + 1].strip(".,?!")
                if candidate[0].isupper():
                    # Try to get full name
                    if i + 2 < len(words) and words[i+2][0].isupper():
                        return f"{candidate} {words[i+2].strip('.,?!')}"
                    return candidate
        return ""

    def _extract_url(self, text: str) -> str:
        words = text.split()
        for w in words:
            if "." in w and ("http" in w or ".com" in w or ".io" in w or ".org" in w):
                return w if w.startswith("http") else f"https://{w}"
        return "https://google.com"

    def _extract_service(self, text: str) -> str:
        known = ["linkedin", "twitter", "instagram", "facebook",
                 "github", "gmail", "spotify", "netflix"]
        t = text.lower()
        for s in known:
            if s in t:
                return s
        return "unknown"

    def store_credentials(self, service: str, username: str, password: str,
                          allowed_actions: list = None) -> str:
        return self.browser.vault.store(service, username, password, allowed_actions)
