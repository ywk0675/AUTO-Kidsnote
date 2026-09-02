#!/usr/bin/env python3
"""
make_audio.py — daily_expressions.md → ElevenLabs TTS → audio/<N>월/<YYYY-MM-DD>.mp3

한 달치 Daily Expression(A/B 대화)을 날짜별 음원 파일로 만든다.
외부 패키지 없음(표준 라이브러리만). mp3 변환은 ffmpeg가 있을 때만, 없으면 wav로 저장.

사용 예:
  set ELEVENLABS_API_KEY=xi-...            (Windows)   /  export ELEVENLABS_API_KEY=... (mac/linux)
  python make_audio.py --month 2026-09                     # audio/9월/2026-09-03.mp3 ...
  python make_audio.py --month 2026-09 --dry-run           # API 호출 없이 읽을 문장만 출력
  python make_audio.py --date 2026-09-03 --voice-a Hope    # 하루만, 목소리 지정(이름 또는 voice_id)
  python make_audio.py --list-voices                       # 계정에서 쓸 수 있는 목소리 목록

규칙(스펠링비 작업에서 검증된 것 그대로):
  - 한 생성 = 한 문장. A/B를 묶어서 한 번에 뽑지 않는다(<break> 태그 무시·문장 누락 사고 방지).
  - 결과 PCM은 캐시(audio/.cache)에 저장해 재실행 시 크레딧을 다시 쓰지 않는다.
  - 너무 짧거나 비어 있는 생성은 한 번 자동 재시도하고, 그래도 짧으면 경고를 남긴다.
"""

import argparse
import array
import os
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

API_BASE = os.environ.get("ELEVENLABS_API_BASE", "https://api.elevenlabs.io/v1")  # 테스트용 재지정 가능
DEFAULT_MODEL = "eleven_multilingual_v2"      # 문장 단위 품질이 가장 안정적
DEFAULT_VOICE = "Hope"                        # 이름 또는 voice_id. 계정에 없으면 --list-voices로 고른다
SAMPLE_RATE = 24000                           # pcm_24000 (모든 요금제에서 사용 가능)
OUTPUT_FORMAT = f"pcm_{SAMPLE_RATE}"

DATE_HEADER = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*$")
LINE_PREFIX = re.compile(r"^([AB])\s*:\s*(.*)$")

# 이모지·기호 제거용 (텍스트에 남아 있으면 TTS가 읽거나 멈칫한다)
EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"   # 대부분의 이모지
    "\U00002600-\U000027BF"   # 기타 기호(☀ ✅ ✏ 등)
    "\U00002B00-\U00002BFF"
    "\U0001F1E6-\U0001F1FF"   # 국기
    "️‍⃣"      # variation selector, ZWJ, keycap
    "]+"
)


# ---------------------------------------------------------------- 파싱

def parse_expressions(md_path: Path) -> dict:
    """{'2026-09-03': {'A': '...', 'B': '...', 'note': '...'}} 형태로 반환."""
    entries = {}
    current = None
    for raw in md_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        m = DATE_HEADER.match(line)
        if m:
            current = m.group(1)
            entries[current] = {"A": "", "B": "", "note": ""}
            continue
        if current is None or not line:
            continue
        if line.startswith("("):          # 한국어 번역 줄
            continue
        if line.startswith("**"):         # 관용 표현 설명 줄
            entries[current]["note"] = line
            continue
        pm = LINE_PREFIX.match(line)
        if pm:
            entries[current][pm.group(1)] = clean_text(pm.group(2))
    # A/B가 모두 있는 날짜만
    return {d: v for d, v in entries.items() if v["A"] and v["B"]}


def clean_text(text: str) -> str:
    text = EMOJI_RE.sub("", text)
    text = text.replace("**", "")
    text = text.replace("—", ", ").replace("–", ", ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ---------------------------------------------------------------- ElevenLabs API

class ElevenLabs:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self._voices = None

    def _request(self, method: str, path: str, body=None, accept="application/json"):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            API_BASE + path,
            data=data,
            method=method,
            headers={
                "xi-api-key": self.api_key,
                "Content-Type": "application/json",
                "Accept": accept,
            },
        )
        last_err = None
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    return resp.read()
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                if e.code in (429, 500, 502, 503, 504):
                    last_err = f"HTTP {e.code}: {detail}"
                    time.sleep(2 ** attempt)
                    continue
                raise SystemExit(f"ElevenLabs 오류 HTTP {e.code} ({path}): {detail}")
            except urllib.error.URLError as e:
                last_err = str(e)
                time.sleep(2 ** attempt)
        raise SystemExit(f"ElevenLabs 요청 실패 ({path}): {last_err}")

    def voices(self) -> list:
        if self._voices is None:
            self._voices = json.loads(self._request("GET", "/voices"))["voices"]
        return self._voices

    def resolve_voice(self, name_or_id: str) -> tuple:
        """이름 또는 voice_id → (voice_id, name)."""
        for v in self.voices():
            if v["voice_id"] == name_or_id:
                return v["voice_id"], v["name"]
        for v in self.voices():
            if v["name"].strip().lower() == name_or_id.strip().lower():
                return v["voice_id"], v["name"]
        names = ", ".join(sorted(v["name"] for v in self.voices()))
        raise SystemExit(f"목소리 '{name_or_id}'를 찾지 못했습니다. 사용 가능: {names}")

    def tts_pcm(self, text: str, voice_id: str, model: str) -> bytes:
        body = {
            "text": text,
            "model_id": model,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0,
                               "use_speaker_boost": True},
        }
        return self._request(
            "POST",
            f"/text-to-speech/{voice_id}?output_format={OUTPUT_FORMAT}",
            body=body,
            accept="audio/pcm",
        )


# ---------------------------------------------------------------- PCM 가공 (16-bit mono)

def pcm_to_samples(pcm: bytes) -> array.array:
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if sys.byteorder != "little":
        a.byteswap()
    return a


def samples_to_pcm(a: array.array) -> bytes:
    if sys.byteorder != "little":
        a = array.array("h", a)
        a.byteswap()
    return a.tobytes()


def trim_silence(a: array.array, rate: int, thresh: int = 250,
                 head_ms: int = 60, tail_ms: int = 120) -> array.array:
    """앞뒤 무음 제거(10ms 창 피크 기준). 앞 60ms / 뒤 120ms 여유는 남긴다."""
    win = max(1, rate // 100)
    n = len(a)
    if n == 0:
        return a
    first = None
    last = None
    for i in range(0, n, win):
        peak = max(abs(s) for s in a[i:i + win])
        if peak > thresh:
            if first is None:
                first = i
            last = i + win
    if first is None:
        return array.array("h")
    start = max(0, first - rate * head_ms // 1000)
    end = min(n, last + rate * tail_ms // 1000)
    return a[start:end]


def silence(rate: int, seconds: float) -> array.array:
    return array.array("h", [0]) * int(rate * seconds)


def fade(a: array.array, rate: int, ms: int = 10) -> array.array:
    k = min(len(a) // 2, rate * ms // 1000)
    for i in range(k):
        g = i / k
        a[i] = int(a[i] * g)
        a[-1 - i] = int(a[-1 - i] * g)
    return a


def assemble(parts: list, rate: int, lead: float, gap: float, tail: float) -> array.array:
    """parts = [samples_A, samples_B, ...] → lead + A + gap + B + ... + tail"""
    out = silence(rate, lead)
    for i, p in enumerate(parts):
        if i:
            out += silence(rate, gap)
        out += p
    out += silence(rate, tail)
    return out


def write_wav(path: Path, a: array.array, rate: int):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples_to_pcm(a))


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # pip install imageio-ffmpeg (선택)
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return ""


def wav_to_mp3(ffmpeg: str, wav: Path, mp3: Path):
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav),
         "-codec:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", str(mp3)],
        check=True,
    )


# ---------------------------------------------------------------- 메인

def month_dir(out_root: Path, month: str) -> Path:
    return out_root / f"{int(month.split('-')[1])}월"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--md", default="daily_expressions.md", help="표현 목록 파일 (기본 daily_expressions.md)")
    ap.add_argument("--month", help="YYYY-MM  (예: 2026-09)")
    ap.add_argument("--date", action="append", help="YYYY-MM-DD, 여러 번 지정 가능")
    ap.add_argument("--out", default="audio", help="출력 루트 (기본 audio → audio/9월/...)")
    ap.add_argument("--voice-a", default=os.environ.get("ELEVEN_VOICE_A", DEFAULT_VOICE), help="A 목소리 (이름 또는 voice_id)")
    ap.add_argument("--voice-b", default=os.environ.get("ELEVEN_VOICE_B", ""), help="B 목소리 (기본: A와 동일)")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--repeat", type=int, default=1, help="대화를 몇 번 반복해 넣을지 (기본 1)")
    ap.add_argument("--lead", type=float, default=0.3, help="시작 무음(초)")
    ap.add_argument("--gap", type=float, default=0.8, help="A와 B 사이 무음(초)")
    ap.add_argument("--repeat-gap", type=float, default=1.5, help="반복 사이 무음(초)")
    ap.add_argument("--tail", type=float, default=0.5, help="끝 무음(초)")
    ap.add_argument("--format", choices=["mp3", "wav"], default=None, help="기본: ffmpeg 있으면 mp3, 없으면 wav")
    ap.add_argument("--keep-wav", action="store_true", help="mp3 변환 후 wav도 남김")
    ap.add_argument("--force", action="store_true", help="캐시 무시하고 다시 생성")
    ap.add_argument("--dry-run", action="store_true", help="API 호출 없이 문장만 출력")
    ap.add_argument("--list-voices", action="store_true")
    args = ap.parse_args()

    api_key = os.environ.get("ELEVENLABS_API_KEY") or os.environ.get("ELEVEN_API_KEY", "")

    if args.list_voices:
        if not api_key:
            raise SystemExit("ELEVENLABS_API_KEY 환경변수가 필요합니다.")
        for v in ElevenLabs(api_key).voices():
            labels = v.get("labels") or {}
            print(f"{v['voice_id']}  {v['name']:<20} {v.get('category','')}  {labels.get('gender','')} {labels.get('accent','')}")
        return

    if not args.month and not args.date:
        ap.error("--month 또는 --date 중 하나는 필요합니다.")

    md_path = Path(args.md)
    if not md_path.exists():
        raise SystemExit(f"{md_path} 가 없습니다.")
    entries = parse_expressions(md_path)

    if args.date:
        dates = [d for d in args.date if d in entries]
        missing = [d for d in args.date if d not in entries]
        if missing:
            print(f"[경고] {md_path}에 없는 날짜: {', '.join(missing)}")
        month = args.month or (dates[0][:7] if dates else None)
    else:
        dates = sorted(d for d in entries if d.startswith(args.month))
        month = args.month
    if not dates:
        raise SystemExit("만들 날짜가 없습니다.")

    print(f"{len(dates)}일치: {dates[0]} ~ {dates[-1]}")
    if args.dry_run:
        for d in dates:
            print(f"\n[{d}]\n  A: {entries[d]['A']}\n  B: {entries[d]['B']}")
        return

    if not api_key:
        raise SystemExit("ELEVENLABS_API_KEY 환경변수가 필요합니다. (ElevenLabs → Profile → API Keys)")

    ffmpeg = find_ffmpeg()
    fmt = args.format or ("mp3" if ffmpeg else "wav")
    if fmt == "mp3" and not ffmpeg:
        raise SystemExit("mp3로 만들려면 ffmpeg가 필요합니다. (PATH에 ffmpeg 또는 pip install imageio-ffmpeg)")

    el = ElevenLabs(api_key)
    voice_a_id, voice_a_name = el.resolve_voice(args.voice_a)
    if args.voice_b:
        voice_b_id, voice_b_name = el.resolve_voice(args.voice_b)
    else:
        voice_b_id, voice_b_name = voice_a_id, voice_a_name
    print(f"목소리 A={voice_a_name} / B={voice_b_name} / 모델 {args.model} / 출력 {fmt}")

    out_dir = month_dir(Path(args.out), month)
    cache_dir = Path(args.out) / ".cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    def get_line(text: str, voice_id: str) -> array.array:
        key = hashlib.sha1(f"{voice_id}|{args.model}|{OUTPUT_FORMAT}|{text}".encode("utf-8")).hexdigest()
        cpath = cache_dir / f"{key}.pcm"
        if cpath.exists() and not args.force:
            pcm = cpath.read_bytes()
        else:
            pcm = b""
            for attempt in range(2):
                pcm = el.tts_pcm(text, voice_id, args.model)
                if len(pcm) >= SAMPLE_RATE * 2 * 0.3:      # 0.3초 이상이면 정상으로 본다
                    break
                print(f"    [재시도] 생성 결과가 너무 짧음 ({len(pcm)} bytes): {text[:40]}")
            cpath.write_bytes(pcm)
        samples = trim_silence(pcm_to_samples(pcm), SAMPLE_RATE)
        if len(samples) < SAMPLE_RATE * 0.3:
            print(f"    [경고] 확인 필요 — 무음에 가까운 결과: {text}")
        return fade(samples, SAMPLE_RATE)

    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}

    for d in dates:
        e = entries[d]
        target = out_dir / f"{d}.{fmt}"
        print(f"\n[{d}] → {target}")
        print(f"  A: {e['A']}\n  B: {e['B']}")
        a = get_line(e["A"], voice_a_id)
        b = get_line(e["B"], voice_b_id)

        parts = []
        for r in range(args.repeat):
            if r:
                parts.append(silence(SAMPLE_RATE, max(0.0, args.repeat_gap - args.gap)))
            parts += [a, b]
        mixed = assemble(parts, SAMPLE_RATE, args.lead, args.gap, args.tail)

        wav_path = out_dir / f"{d}.wav"
        write_wav(wav_path, mixed, SAMPLE_RATE)
        if fmt == "mp3":
            wav_to_mp3(ffmpeg, wav_path, target)
            if not args.keep_wav:
                wav_path.unlink()
        dur = len(mixed) / SAMPLE_RATE
        print(f"  완료 {dur:.1f}s")
        manifest[d] = {"file": target.name, "seconds": round(dur, 2), "A": e["A"], "B": e["B"],
                       "voice_a": voice_a_name, "voice_b": voice_b_name, "model": args.model}

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(dates)}개 파일 생성 완료 → {out_dir}\nmanifest: {manifest_path}")


if __name__ == "__main__":
    main()
