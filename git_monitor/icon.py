"""Reproducible multi-resolution Git Monitor icon."""
import argparse
from pathlib import Path
import struct

from .theme import COLORS, rgb

DARK, PANEL, PINK, LIME, PLUM = (rgb(COLORS[x]) + (255,) for x in ('Background', 'Panel', 'Accent', 'Outline', 'Selection'))

SIZES=(16,20,24,32,48,64,128,256)
def rgba(x,y):
    # Official dark-purple, pink Git fork and lime status accent.
    dx=max(abs(x-.5)-.32,0)
    dy=max(abs(y-.5)-.32,0)
    if dx*dx+dy*dy > .155*.155:return (0,0,0,0)
    t=max(0,min(1,(x+y)/2))
    c=tuple(round(a+(b-a)*t) for a,b in zip(PANEL,DARK))
    if dx*dx+dy*dy > .137*.137:
        c=LIME
    def near(px,py,r):
        return (x-px)**2+(y-py)**2<=r*r
    def segment(ax,ay,bx,by,r):
        vx=bx-ax;vy=by-ay
        u=max(0,min(1,((x-ax)*vx+(y-ay)*vy)/(vx*vx+vy*vy)))
        return near(ax+u*vx,ay+u*vy,r)
    if segment(.30,.25,.30,.74,.041) or segment(.30,.57,.60,.38,.041) or segment(.60,.38,.60,.25,.041):
        c=PINK
    for px,py in ((.30,.25),(.30,.74),(.60,.25)):
        if near(px,py,.090):c=PINK
        if near(px,py,.043):c=PLUM
    if near(.74,.74,.152):c=DARK
    if near(.74,.74,.112):c=LIME
    if near(.71,.71,.030):c=(221,255,192,255)
    return c

def dib(n):
    scale=3
    out=bytearray()
    mask=bytearray()
    stride=((n+31)//32)*4
    for row in range(n-1,-1,-1):
        maskrow=bytearray(stride)
        for col in range(n):
            sums=[0,0,0,0]
            for sy in range(scale):
                for sx in range(scale):
                    p=rgba((col+(sx+.5)/scale)/n,(row+(sy+.5)/scale)/n)
                    sums[0]+=p[0]*p[3];sums[1]+=p[1]*p[3];sums[2]+=p[2]*p[3];sums[3]+=p[3]
            a=round(sums[3]/(scale*scale))
            if sums[3]:
                r,g,b=(round(sums[i]/sums[3]) for i in range(3))
            else:
                r=g=b=0
                maskrow[col//8]|=128>>(col%8)
            out.extend((b,g,r,a))
        mask.extend(maskrow)
    return struct.pack("<IiiHHIIiiII",40,n,n*2,1,32,0,len(out),0,0,0,0)+out+mask


def icon_bytes():
    entries, images = [], []
    offset = 6 + 16 * len(SIZES)
    for size in SIZES:
        data = dib(size)
        dim = 0 if size == 256 else size
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        images.append(data)
        offset += len(data)
    return struct.pack("<HHH", 0, 1, len(SIZES)) + b"".join(entries) + b"".join(images)


def main():
    parser = argparse.ArgumentParser(description="Generate the application icon")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_bytes(icon_bytes())


if __name__ == "__main__":
    main()
