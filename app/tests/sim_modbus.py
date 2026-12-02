"""Simulador Modbus TCP para pruebas HIL/SIL (sin PLC real)."""
from __future__ import annotations

import argparse
import asyncio
import struct

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server import StartAsyncTcpServer


async def updater(store: ModbusSlaveContext) -> None:
    i = 0
    while True:
        temp = 230 + (i % 20)              # int16, scale 0.1 -> 23.0..24.9 C
        pres = 1013 + (i % 10)             # uint16, scale 0.01 -> 10.13 bar
        counter = 1000 + i                 # uint32
        flow = 12.5 + (i % 5) * 0.1        # float32
        regs = [
            temp & 0xFFFF,
            pres,
            (counter >> 16) & 0xFFFF,
            counter & 0xFFFF,
            0, 0, 0, 0, 0, 0,              # hueco 4..9
        ]
        raw = struct.pack(">f", flow)
        regs += [int.from_bytes(raw[0:2], "big"), int.from_bytes(raw[2:4], "big")]
        store.setValues(3, 0, regs)        # holding registers
        store.setValues(1, 0, [1 if i % 2 else 0])   # coils
        store.setValues(2, 0, [1 if i % 3 == 0 else 0])  # discrete inputs
        i += 1
        await asyncio.sleep(1.0)


async def main(host: str, port: int) -> None:
    store = ModbusSlaveContext(
        di=ModbusSequentialDataBlock(0, [0] * 200),
        co=ModbusSequentialDataBlock(0, [0] * 200),
        hr=ModbusSequentialDataBlock(0, [0] * 200),
        ir=ModbusSequentialDataBlock(0, [0] * 200),
        zero_mode=True,
    )
    context = ModbusServerContext(slaves={1: store}, single=False)
    asyncio.create_task(updater(store))
    print(f"sim Modbus TCP en {host}:{port} (unit 1)", flush=True)
    await StartAsyncTcpServer(context=context, address=(host, port))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=15020)
    a = ap.parse_args()
    try:
        asyncio.run(main(a.host, a.port))
    except KeyboardInterrupt:
        pass
