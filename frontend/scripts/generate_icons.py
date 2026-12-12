"""Reproducible native PWA icons; no external image assets or dependencies."""
from pathlib import Path
import math
import struct
import zlib

def chunk(kind,data):
    return struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data)&0xffffffff)

def render(size):
    raw=bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            px,py=(x+.5)/size,(y+.5)/size
            rgb=(23,27,35)
            if (px-.5)**2+(py-.35)**2<.12**2 or ((px-.5)/.25)**2+((py-.76)/.22)**2<1 and py<=.76:
                rgb=(255,255,255)
            if (px-.78)**2+(py-.22)**2<.07**2:rgb=(155,198,228)
            raw.extend(rgb)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!IIBBBBB',size,size,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(bytes(raw),9))+chunk(b'IEND',b'')

if __name__=='__main__':
    directory=Path(__file__).resolve().parents[1]/'public'
    for size in (192,512):(directory/f'icon-{size}.png').write_bytes(render(size))
