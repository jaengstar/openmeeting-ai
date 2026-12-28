"""Admission checks in real Chrome against synthetic pages. Not proof of Meet compatibility."""
import asyncio
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meet_worker import Refused, admitted

CALL = '<button aria-label="Turn off microphone"></button><button aria-label="Leave call">x</button>'
LOBBY = '<div><div>Asking to be let in...</div></div>'


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = await browser.new_page()
        told = []

        # The waiting room can already show both call controls.
        await page.set_content(LOBBY + CALL)
        task = asyncio.create_task(admitted(page, lambda: told.append(1), limit=10, poll=.05))
        await asyncio.sleep(.6)
        assert not task.done() and told == [1]
        await page.set_content(CALL)
        await asyncio.wait_for(task, 3)

        await page.set_content("<p>Someone in the call denied your request to join</p>")
        try:
            await admitted(page, lambda: None, limit=3, poll=.05)
            raise AssertionError("refusal not detected")
        except Refused:
            pass

        await page.set_content(LOBBY)
        try:
            await admitted(page, lambda: None, limit=.3, poll=.05)
            raise AssertionError("lobby accepted")
        except TimeoutError:
            pass
        await browser.close()
    print("PASS - lobby, admission, refusal and timeout are distinct")


asyncio.run(main())
