"""One Joinly browser, controlled only through this process's stdin/stdout."""
import asyncio
import base64
import json
import logging
import re
import sys
from contextlib import suppress


# Joinly treats the waiting room as joined, but its mute() needs the in-call
# controls. Wait here until the host has actually admitted the participant.
LOBBY = ("div >> text=/asking to be let in/i", '[aria-label^="someone lets you in" i]')
REFUSED = "text=/can.t join this|denied your request|no one responded/i"


class Refused(Exception):
    pass


async def shown(locator):
    return await locator.count() > 0 and await locator.first.is_visible()


async def admitted(page, waiting, limit=180, poll=.5):
    leave = page.get_by_role("button", name=re.compile("leave", re.IGNORECASE))
    mic = page.get_by_role("button", name=re.compile(r"^turn (on|off) mic", re.IGNORECASE))
    clock = asyncio.get_running_loop().time
    deadline = clock() + limit
    told = False
    while clock() < deadline:
        if await shown(page.locator(REFUSED)):
            raise Refused
        lobby = any([await shown(page.locator(x)) for x in LOBBY])
        if not lobby and await shown(leave) and await shown(mic):
            return
        if lobby and not told:
            told = True
            waiting()
        await asyncio.sleep(poll)
    raise TimeoutError


async def admit_provider(provider, waiting):
    # The pinned Joinly commit exposes no public page or admission state.
    await admitted(provider._page, waiting)


async def play(provider, data, rate):
    writer = provider.audio_writer
    fmt = writer.audio_format
    if fmt.byte_depth != 2 or rate != fmt.sample_rate:
        raise ValueError("PCM format mismatch")
    # Joinly paces writes internally. Do not accumulate a long uncancellable buffer.
    step = writer.chunk_size
    for pos in range(0, len(data), step):
        await writer.write(data[pos:pos + step])
    await asyncio.sleep(.12)


async def run(provider, read, emit, admit=admit_provider):
    task = entering = None
    volume_on = False
    joined = in_page = False
    generation = 0

    # Runs beside the reader so that EOF or leave can end a long lobby wait.
    async def enter(job, url, name):
        nonlocal joined, in_page
        try:
            await asyncio.wait_for(provider.join(url=url, name=name), 90)
            in_page = True
            await admit(provider, lambda: emit(job, "waiting"))
            await provider.mute()
            joined = True
            emit(job, "muted")
        except Refused:
            emit(job, "refused")
        except TimeoutError:
            emit(job, "timeout")
        except Exception:
            emit(job, "error")

    async def audio(job, data, rate):
        try:
            await asyncio.wait_for(play(provider, data, rate), 35)
            emit(job, "played")
        except asyncio.CancelledError:
            emit(job, "stopped")
            raise
        except Exception:
            emit(job, "error")

    async def stop():
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    try:
        while True:
            msg = await read()
            if not msg:
                break
            op, job = msg["op"], msg["id"]
            if op == "join" and entering is None:
                entering = asyncio.create_task(enter(job, msg["url"], msg["name"]))
            elif op == "leave":
                await stop()
                emit(job, "leaving")
                break
            elif not joined:
                emit(job, "error")
            elif op in ("stop", "mute", "unmute"):
                await stop()
                generation = msg["generation"]
                if op == "mute":
                    volume_on = False
                    await provider.mute()
                elif op == "unmute":
                    await provider.unmute()
                    volume_on = True
                emit(job, "ready" if volume_on else "muted")
            elif op == "play" and volume_on and msg["generation"] == generation and (
                    task is None or task.done()):
                pcm = base64.b64decode(msg["pcm"], validate=True)
                if not pcm or len(pcm) % 2 or len(pcm) > 1440000:
                    raise ValueError("invalid PCM")
                task = asyncio.create_task(audio(job, pcm, 24000))
            else:
                emit(job, "error")
    finally:
        await stop()
        if entering and not entering.done():
            entering.cancel()
            with suppress(asyncio.CancelledError):
                await entering
        if in_page:
            with suppress(Exception):
                await asyncio.wait_for(provider.leave(), 4)


async def main():
    from joinly.providers.browser import BrowserMeetingProvider

    reader = asyncio.StreamReader(limit=2100000)
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)

    async def read():
        raw = await reader.readline()
        return json.loads(raw) if raw else None

    def emit(job, state):
        print("OM:" + json.dumps([job, state]), flush=True)

    # Bypass MeetingSession so no transcription, LLM, camera feed or MCP server starts.
    async with BrowserMeetingProvider(writer_byte_depth=2) as provider:
        await run(provider, read, emit)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(main())
