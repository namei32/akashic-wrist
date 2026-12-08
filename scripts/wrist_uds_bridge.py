#!/usr/bin/env python3
"""轻量宿主转发器：127.0.0.1:12237 (TCP) <-> /home/namei/.akashic/workspace/runtime/wrist.sock (UDS)。"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("wrist_uds_bridge")


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
        pass
    finally:
        try:
            if writer.can_write_eof():
                writer.write_eof()
        except Exception:
            pass


async def handle_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    socket_path: str,
) -> None:
    uds_writer: asyncio.StreamWriter | None = None
    try:
        uds_reader, uds_writer = await asyncio.wait_for(
            asyncio.open_unix_connection(socket_path),
            timeout=2.0,
        )
    except Exception as exc:
        logger.warning("Failed to connect UDS %s: %s", socket_path, exc)
        try:
            client_writer.write(
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 39\r\n"
                b"Connection: close\r\n\r\n"
                b'{"ok":false,"error":"wrist_uds_offline"}'
            )
            await client_writer.drain()
        except Exception:
            pass
        client_writer.close()
        return

    t1 = asyncio.create_task(_pipe(client_reader, uds_writer))
    t2 = asyncio.create_task(_pipe(uds_reader, client_writer))
    try:
        await asyncio.gather(t1, t2)
    finally:
        for w in (uds_writer, client_writer):
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass


async def run_server(host: str, port: int, socket_path: str) -> None:
    server = await asyncio.start_server(
        lambda r, w: handle_client(r, w, socket_path),
        host=host,
        port=port,
        reuse_address=True,
    )
    logger.info("Listening on tcp://%s:%d -> unix://%s", host, port, socket_path)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)
    async with server:
        await stop_event.wait()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=12237)
    ap.add_argument("--socket", default="/home/namei/.akashic/workspace/runtime/wrist.sock")
    args = ap.parse_args()
    asyncio.run(run_server(args.bind, args.port, args.socket))


if __name__ == "__main__":
    main()
