#!/usr/bin/env python3
"""
make_pptx.py — daily_expressions.md → 월간 Daily Expressions PPT (8월 판과 같은 디자인)

슬라이드 구성 (8월 "Daily-Expressions-7yr-3 AUG.pptx" 그대로):
  1. 표지  "DAILY EXPRESSIONS / 7yr-3 | Let's read together! / J·US INSTITUTE"
  2. 날짜마다 2장
     - 티저: "DAY N · Sept. 3rd" + 큰 이모지 + 핵심 표현(주황 굵게) + "Repeat after me!"
     - 대화: 상단 남색 바(DAY N   Sept. 3rd) + A 말풍선(하늘) + B 말풍선(살구) + 하단 "이모지   핵심 표현"
       (핵심 표현은 문장 안에서 주황 굵게)
  3. 마무리 "Great job! / See you next time 👋"

핵심 표현은 daily_expressions.md 의 설명 줄  **'Turn over a new leaf'**는 ...  에서 따온다.
문장 안에서 통째로 못 찾으면(예: learn ... by heart) 단어 묶음으로 나눠서 각각 굵게 칠한다(8월 13일차 방식).

사용:
  pip install python-pptx
  python make_pptx.py --month 2026-09                      # → pptx/Daily-Expressions-7yr-3 SEP.pptx
  python make_pptx.py --month 2026-09 --class-name 7yr-3 --out pptx
"""

import argparse
import datetime as dt
import re
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Emu, Pt

# ---- 8월 판에서 뽑은 색·폰트·좌표 (EMU) ----
NAVY = RGBColor(0x1F, 0x2D, 0x5A)
ORANGE = RGBColor(0xF2, 0x6B, 0x1F)
BLUE = RGBColor(0x1B, 0x6F, 0xC7)
GRAY = RGBColor(0x8A, 0x93, 0xA6)
ICE = RGBColor(0xA8, 0xC6, 0xF0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CREAM = RGBColor(0xFF, 0xF7, 0xE8)
SKY = RGBColor(0xE8, 0xF3, 0xFF)
FONT = "Comic Sans MS"
EMOJI_FONT = "Segoe UI Emoji"
SLIDE_W, SLIDE_H = 12191695, 6858000

DATE_HEADER = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*$")
LINE_PREFIX = re.compile(r"^([AB])\s*:\s*(.*)$")
NOTE_KEY = re.compile(r"\*\*['‘]([^'’]+)['’]\*\*")
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF\U0001F1E6-\U0001F1FF️‍⃣]+"
)
MONTH_ABBR = {1: "Jan.", 2: "Feb.", 3: "Mar.", 4: "Apr.", 5: "May", 6: "Jun.", 7: "Jul.",
              8: "Aug.", 9: "Sept.", 10: "Oct.", 11: "Nov.", 12: "Dec."}


# ---------------------------------------------------------------- 파싱

def parse_expressions(md_path: Path) -> dict:
    """{'2026-09-03': {'A': raw, 'B': raw, 'note': raw}} — 이모지 포함 원문 그대로."""
    entries, cur = {}, None
    for raw in md_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        m = DATE_HEADER.match(line)
        if m:
            cur = m.group(1)
            entries[cur] = {"A": "", "B": "", "note": ""}
            continue
        if cur is None or not line or line.startswith("("):
            continue
        if line.startswith("**"):
            entries[cur]["note"] = line
            continue
        pm = LINE_PREFIX.match(line)
        if pm:
            entries[cur][pm.group(1)] = pm.group(2).strip()
    return {d: v for d, v in entries.items() if v["A"] and v["B"]}


def strip_emoji(text: str) -> str:
    return re.sub(r"\s+", " ", EMOJI_RE.sub("", text)).strip()


def first_emoji(text: str) -> str:
    m = EMOJI_RE.search(text)
    return m.group(0) if m else ""


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def date_label(d: str) -> str:
    date = dt.date.fromisoformat(d)
    return f"{MONTH_ABBR[date.month]} {ordinal(date.day)}"


def key_phrase(note: str) -> str:
    m = NOTE_KEY.search(note)
    return m.group(1).strip() if m else ""


def _find_word(text: str, chunk: str, start: int = 0):
    """단어 경계를 지켜서 chunk를 찾는다 (easier 안의 'as' 같은 오매칭 방지). (시작, 끝) 또는 None."""
    m = re.compile(r"(?<!\w)" + re.escape(chunk) + r"(?!\w)", re.IGNORECASE).search(text, start)
    return (m.start(), m.end()) if m else None


def split_runs(text: str, phrase: str) -> list:
    """text를 [(조각, 강조여부)] 로 나눈다.
    통째로 있으면 모든 자리를 강조. 없으면 단어 묶음으로 나눠 순서대로 찾되,
    표현의 단어를 전부 찾은 경우에만 강조한다(일부만 맞으면 강조하지 않음)."""
    if not phrase:
        return [(text, False)]
    if _find_word(text, phrase):
        return _mark_all(text, phrase)
    words = phrase.split()
    runs, cursor, i = [], 0, 0
    while i < len(words):
        found = None
        for j in range(len(words), i, -1):
            hit = _find_word(text, " ".join(words[i:j]), cursor)
            if hit:
                found = (hit[0], hit[1], j)
                break
        if not found:
            return [(text, False)]          # 전부 못 찾으면 강조 없음
        s, e, j = found
        if s > cursor:
            runs.append((text[cursor:s], False))
        runs.append((text[s:e], True))
        cursor, i = e, j
    if cursor < len(text):
        runs.append((text[cursor:], False))
    return runs


def _mark_all(text: str, phrase: str) -> list:
    runs, cursor = [], 0
    while True:
        hit = _find_word(text, phrase, cursor)
        if not hit:
            break
        s, e = hit
        if s > cursor:
            runs.append((text[cursor:s], False))
        runs.append((text[s:e], True))
        cursor = e
    if cursor < len(text):
        runs.append((text[cursor:], False))
    return runs


# ---------------------------------------------------------------- 슬라이드 그리기

def rect(slide, x, y, w, h, fill, rounded=False):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
                                 Emu(x), Emu(y), Emu(w), Emu(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def textbox(slide, x, y, w, h, runs, size, color=NAVY, align=PP_ALIGN.CENTER, font=FONT):
    """runs = [(text, bold)] 또는 [(text, bold, color)]"""
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.auto_size = MSO_AUTO_SIZE.SHAPE_TO_FIT_TEXT
    p = tf.paragraphs[0]
    p.alignment = align
    for item in runs:
        text, bold = item[0], item[1]
        rcolor = item[2] if len(item) > 2 else color
        r = p.add_run()
        r.text = text
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.name = font
        r.font.color.rgb = rcolor
    return tb


def shape_text(shp, text, size, color=WHITE, bold=True):
    tf = shp.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.name = FONT
    r.font.color.rgb = color


def cover_slide(prs, layout, class_name):
    s = prs.slides.add_slide(layout)
    rect(s, 0, 0, SLIDE_W, SLIDE_H, NAVY)
    textbox(s, 914400, 2011680, 10332720, 1463040, [("DAILY EXPRESSIONS", True)], 66, WHITE)
    textbox(s, 914400, 3566160, 10332720, 822960, [(f"{class_name}   |   Let's read together!", False)], 30, ICE)
    textbox(s, 914400, 5760720, 10332720, 548640, [("J·US INSTITUTE", False)], 16, GRAY)


def teaser_slide(prs, layout, n, d, emoji, phrase):
    s = prs.slides.add_slide(layout)
    rect(s, 0, 0, SLIDE_W, SLIDE_H, CREAM)
    textbox(s, 548640, 411480, 5486400, 640080, [(f"DAY {n}  ·  {date_label(d)}", False)], 20, GRAY, PP_ALIGN.LEFT)
    textbox(s, 5084064, 1371600, 2011680, 2011680, [(emoji, False)], 96, NAVY, font=EMOJI_FONT)
    textbox(s, 731520, 3108960, 10698480, 2011680, [(phrase, True)], 60, ORANGE)
    textbox(s, 731520, 5669280, 10698480, 548640, [("Repeat after me!", False)], 22, GRAY)


def dialogue_slide(prs, layout, n, d, a_runs, b_runs, emoji, phrase):
    s = prs.slides.add_slide(layout)
    rect(s, 0, 0, SLIDE_W, SLIDE_H, WHITE)
    bar = rect(s, 0, 0, SLIDE_W, 1051560, NAVY)
    shape_text(bar, f"DAY {n}   {date_label(d)}", 24)
    rect(s, 640080, 1554480, 10881360, 1920240, SKY, rounded=True)
    textbox(s, 914400, 1600200, 914400, 1828800, [("A", True)], 40, BLUE)
    textbox(s, 1737360, 1645920, 9509760, 1737360,
            [(t, b, ORANGE if b else NAVY) for t, b in a_runs], 34, NAVY, PP_ALIGN.LEFT)
    rect(s, 640080, 3749039, 10881360, 1920240, CREAM, rounded=True)
    textbox(s, 914400, 3794760, 914400, 1828800, [("B", True)], 40, ORANGE)
    textbox(s, 1737360, 3840480, 9509760, 1737360,
            [(t, b, ORANGE if b else NAVY) for t, b in b_runs], 34, NAVY, PP_ALIGN.LEFT)
    textbox(s, 640080, 5897880, 10881360, 548640, [(f"{emoji}   {phrase}", False)], 22, GRAY, font=EMOJI_FONT)


def closing_slide(prs, layout):
    s = prs.slides.add_slide(layout)
    rect(s, 0, 0, SLIDE_W, SLIDE_H, NAVY)
    textbox(s, 914400, 2377440, 10332720, 1828800, [("Great job!", True)], 72, WHITE)
    textbox(s, 914400, 3931920, 10332720, 914400, [("See you next time 👋", False)], 30, ICE)


# ---------------------------------------------------------------- 메인

def build(entries: dict, dates: list, class_name: str, out_path: Path) -> list:
    prs = Presentation()
    prs.slide_width = Emu(SLIDE_W)
    prs.slide_height = Emu(SLIDE_H)
    blank = prs.slide_layouts[6]

    cover_slide(prs, blank, class_name)
    plan = []
    for n, d in enumerate(dates, 1):
        e = entries[d]
        a_text, b_text = strip_emoji(e["A"]), strip_emoji(e["B"])
        phrase = key_phrase(e["note"])
        a_runs = split_runs(a_text, phrase)
        b_runs = split_runs(b_text, phrase)
        a_hit = any(b for _, b in a_runs)
        b_hit = any(b for _, b in b_runs)
        if phrase and not (a_hit or b_hit):
            print(f"[경고] {d}: 핵심 표현 '{phrase}'을 A/B 문장에서 찾지 못함 — 강조 없이 진행")
        # 티저에 보일 표현: 문장에 실제로 쓰인 형태(대소문자)로. 첫 번째 자리 하나만.
        src_runs = a_runs if a_hit else b_runs
        bold_parts = [t for t, b in src_runs if b]
        if not bold_parts:
            shown = phrase
        elif _find_word("".join(t for t, _ in src_runs), phrase):
            shown = bold_parts[0]                 # 통째로 있는 경우: 첫 자리 그대로
        else:
            shown = " ".join(bold_parts)          # 나눠 찾은 경우: 조각을 이어서 (start on the right foot)
        emoji = first_emoji(e["A"] if a_hit or not b_hit else e["B"]) or first_emoji(e["A"] + e["B"]) or "💬"
        teaser_slide(prs, blank, n, d, emoji, shown)
        dialogue_slide(prs, blank, n, d, a_runs, b_runs, emoji, shown)
        plan.append({"day": n, "date": d, "label": date_label(d), "emoji": emoji, "phrase": shown,
                     "A": a_text, "B": b_text})
    closing_slide(prs, blank)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return plan


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--md", default="daily_expressions.md")
    ap.add_argument("--month", required=True, help="YYYY-MM (예: 2026-09)")
    ap.add_argument("--class-name", default="7yr-3")
    ap.add_argument("--out", default="pptx", help="출력 폴더 (기본 pptx/)")
    ap.add_argument("--name", help="파일명 지정 (기본: Daily-Expressions-{class} {MON}.pptx)")
    args = ap.parse_args()

    entries = parse_expressions(Path(args.md))
    dates = sorted(d for d in entries if d.startswith(args.month))
    if not dates:
        raise SystemExit(f"{args.md}에 {args.month} 항목이 없습니다.")

    mon = dt.date.fromisoformat(dates[0]).strftime("%b").upper()
    name = args.name or f"Daily-Expressions-{args.class_name} {mon}.pptx"
    out_path = Path(args.out) / name
    plan = build(entries, dates, args.class_name, out_path)

    for p in plan:
        print(f"DAY {p['day']:>2}  {p['label']:<10} {p['emoji']}  {p['phrase']}")
    print(f"\n{len(plan)}일치, 슬라이드 {2 + 2 * len(plan)}장 → {out_path}")


if __name__ == "__main__":
    main()
