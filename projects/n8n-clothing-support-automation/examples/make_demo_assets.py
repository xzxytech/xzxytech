"""Generate the README display assets (architecture + demo run).

Usage:  python examples/make_demo_assets.py

Requires Pillow (``pip install pillow``); the demo itself stays
dependency-free.  Everything drawn here is synthetic demo content --
the demo-run image renders the real output of ``examples/run_demo.py``
logic on the sample set, it is not a screenshot of a live store.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from support_router import (  # noqa: E402
    MockShopifyOrderStore,
    load_knowledge_base,
    route_batch,
    summarise,
)

ASSETS = ROOT / "assets"
BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
TEXT = (230, 237, 243)
MUTED = (139, 148, 158)
GREEN = (63, 185, 80)
AMBER = (210, 153, 34)
RED = (248, 81, 73)
BLUE = (88, 166, 255)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]
MONO_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
]


def font(size, mono=False, bold=False):
    candidates = MONO_CANDIDATES if mono else FONT_CANDIDATES
    for path in candidates:
        p = Path(path)
        if bold:
            bold_path = p.with_name(p.stem + "-Bold" + p.suffix)
            if bold_path.exists():
                return ImageFont.truetype(str(bold_path), size)
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def box(draw, xy, title, lines, accent):
    x0, y0, x1, y1 = xy
    draw.rounded_rectangle(xy, radius=14, fill=PANEL, outline=BORDER, width=2)
    draw.rounded_rectangle((x0, y0, x0 + 8, y1), radius=4, fill=accent)
    draw.text((x0 + 24, y0 + 16), title, font=font(28, bold=True), fill=TEXT)
    for i, line in enumerate(lines):
        draw.text((x0 + 24, y0 + 62 + i * 34), line,
                  font=font(24), fill=MUTED)


def arrow(draw, start, end, label=None):
    draw.line([start, end], fill=MUTED, width=3)
    ex, ey = end
    draw.polygon([(ex, ey), (ex - 12, ey - 7), (ex - 12, ey + 7)], fill=MUTED)
    if label:
        draw.text(((start[0] + end[0]) // 2 - 60, start[1] - 36), label,
                  font=font(22), fill=MUTED)


def architecture_image():
    img = Image.new("RGB", (1600, 980), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 44), "n8n Clothing Support Automation",
           font=font(44, bold=True), fill=TEXT)
    d.text((60, 104), "Guard-railed demo - synthetic data, no real store",
           font=font(26), fill=AMBER)
    box(d, (60, 170, 460, 330), "Channel webhook",
        ["IG / webchat / helpdesk", "normalize + idempotency key"], BLUE)
    box(d, (560, 170, 960, 330), "Classify + guardrails",
        ["intent + confidence gate 0.70", "refund / human escalate"], BLUE)
    box(d, (1060, 170, 1540, 330), "Shopify lookup (MOCK)",
        ["order number + e-mail must match", "mismatch = generic refusal, no leak"], AMBER)
    arrow(d, (460, 250), (560, 250))
    arrow(d, (960, 250), (1060, 250))
    box(d, (560, 440, 960, 600), "Auto-reply (approved)",
        ["knowledge-base replies only", "verified order status"], GREEN)
    box(d, (1060, 440, 1540, 600), "Human handoff ticket",
        ["priority: urgent / high / normal / low", "customer fallback acknowledgement"], RED)
    arrow(d, (760, 330), (760, 440))
    d.line([(1300, 330), (1300, 440)], fill=MUTED, width=3)
    d.polygon([(1300, 440), (1293, 428), (1307, 428)], fill=MUTED)
    d.text((1130, 372), "unverified / escalate", font=font(22), fill=MUTED)
    box(d, (60, 710, 760, 870), "Audit log",
        ["intent - action - reason - priority", "e-mail / phone redacted"], BLUE)
    box(d, (840, 710, 1540, 870), "Error workflow",
        ["alerts ops on any failure", "sends customer fallback, never silence"], AMBER)
    d.line([(760, 600), (760, 640), (410, 640), (410, 710)], fill=MUTED, width=3)
    d.line([(1300, 600), (1300, 640), (1190, 640), (1190, 710)], fill=MUTED, width=3)
    d.text((60, 920), "Send/ticket nodes ship disabled - importing can never message a real customer.",
           font=font(24), fill=MUTED)
    img.save(ASSETS / "architecture.png")


def demo_run_image():
    kb = load_knowledge_base(ROOT / "data" / "knowledge_base.json")
    store = MockShopifyOrderStore.from_json(ROOT / "data" / "mock_orders.json")
    samples = json.loads((ROOT / "data" / "sample_messages.json").read_text())
    results = route_batch(samples, kb, order_store=store)
    lines = []
    for sample, result in zip(samples, results):
        marker = "AUTO " if result.action.value == "auto_reply" else "HUMAN"
        text = sample["text"]
        if len(text) > 62:
            text = text[:59] + "..."
        lines.append((marker, f"{result.intent.value:<17} conf={result.confidence:.2f}  {text}"))
        detail = result.reason
        if result.priority is not None:
            detail += f"  [priority: {result.priority.value}]"
        lines.append(("", f"-> {detail}"))
    summary = summarise(results)
    lines.append(("", ""))
    lines.append(("", json.dumps({k: summary[k] for k in
                                   ("total", "auto_reply", "human_handoff",
                                    "auto_reply_rate")})))
    height = 150 + len(lines) * 34 + 60
    img = Image.new("RGB", (1600, height), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 40), "Demo run - synthetic sample messages",
           font=font(38, bold=True), fill=TEXT)
    d.text((60, 92), "python examples/run_demo.py   (mock Shopify orders, example.com e-mails)",
           font=font(24, mono=True), fill=AMBER)
    y = 150
    for marker, line in lines:
        if marker:
            color = GREEN if marker.strip() == "AUTO" else RED
            d.text((60, y), f"[{marker}]", font=font(24, mono=True), fill=color)
            d.text((190, y), line, font=font(24, mono=True), fill=TEXT)
        else:
            d.text((190, y), line, font=font(24, mono=True), fill=MUTED)
        y += 34
    img.save(ASSETS / "demo-run.png")


def main():
    ASSETS.mkdir(exist_ok=True)
    architecture_image()
    demo_run_image()
    print("wrote", ASSETS / "architecture.png")
    print("wrote", ASSETS / "demo-run.png")


if __name__ == "__main__":
    main()
