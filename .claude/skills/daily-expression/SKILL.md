---
name: daily-expression
description: >
  J.US Institute 7yr-3 반 월간 Daily Expression 제작 파이프라인. 학습지 사진(DAILY EXPRESSIONS 표)을 받아
  (1) daily_expressions.md에 날짜별 A/B 대화 + 한글 번역 + 관용구 설명을 전사하고,
  (2) ElevenLabs TTS로 날짜별 음원(audio/N월/YYYY-MM-DD.mp3)을 만들고,
  (3) 8월 판과 같은 디자인의 PPT(pptx/Daily-Expressions-7yr-3 MON.pptx)를 만든다.
  Trigger: "데일리 익스프레션", "daily expression 만들자", "N월 표현 음원", "학습지 사진 + 월 이름", "일레븐랩스로 읽어줘".
---

# Daily Expression 월간 제작 스킬

알림장자동이(`C:\projects\알림장자동이`, GitHub `ywk0675/AUTO-Kidsnote`) 안에서 돌아간다.
한 달에 한 번, 학습지 사진 한 장을 받아 세 가지를 만든다. (2026-09 제작에서 확정된 흐름)

| 산출물 | 위치 | 만드는 것 |
| --- | --- | --- |
| 표현 목록 | `daily_expressions.md` 끝에 `## YYYY-MM-DD` 블록 추가 | 손으로 전사 (아래 규칙) |
| 음원 | `audio/N월/YYYY-MM-DD.mp3` (+ `manifest.json`) | `python make_audio.py --month YYYY-MM` |
| PPT | `pptx/Daily-Expressions-7yr-3 MON.pptx` | `python make_pptx.py --month YYYY-MM` |

알림장 스크립트는 `daily_expressions.md`의 해당 날짜 블록을 "오늘의 영어 표현" 칸에 그대로 넣으므로
**전사 형식이 곧 알림장 형식**이다. 형식을 바꾸지 않는다.

## 1. 전사 규칙 (`daily_expressions.md`)

```
## 2026-09-03
A: I want to study harder this semester. How can I turn over a new leaf? 📚
(이번 학기에는 더 열심히 공부하고 싶어. 어떻게 하면 새롭게 시작할 수 있을까?)
B: Start with better study habits and finish your work on time. ✅
(더 좋은 공부 습관부터 시작하고, 할 일을 제시간에 끝내 봐.)
**'Turn over a new leaf'**는 '새 마음으로 새롭게 시작하다'라는 뜻의 관용 표현이에요! 🍃
```

- 헤더는 `## YYYY-MM-DD` 하나뿐. 월 소제목을 넣지 않는다(파서가 날짜 헤더만 읽음). 블록 사이 빈 줄 한 줄.
- 영어는 학습지 그대로(오타도 그대로 읽되 사용자에게 알린다). 각 영어 줄 끝에 이모지 하나.
- 괄호 줄은 아이 눈높이의 자연스러운 한국어 번역. 반말 대화체.
- 마지막 줄 `**'핵심 표현'**는/은 '뜻'이라는 뜻이에요! 이모지` — **모든 날짜에 넣는다.**
  학습지에 굵은 관용구가 없는 날도 핵심 표현 하나를 정한다(예: 'Stay calm', 'Would you rather').
  이 따옴표 안 문구가 PPT 티저 슬라이드 제목과 문장 안 강조(주황 굵게)에 그대로 쓰인다.
  - 문장 안에서 통째로 없는 표현(learn ... by heart)은 스크립트가 단어 묶음으로 나눠 강조하므로 그대로 둬도 된다.
- 학습지 날짜는 수업일만 있다(주 3~4일). 없는 날짜는 만들지 않는다.
- 전사 후 `python make_audio.py --month YYYY-MM --dry-run` 으로 날짜 수와 문장을 눈으로 대조한다.

## 2. 음원 (`make_audio.py`, ElevenLabs API)

- 키: 환경변수 `ELEVENLABS_API_KEY` (ElevenLabs → Profile → API Keys). 채팅에 붙여넣지 않는다.
- 목소리: **Hope** 하나가 A·B를 모두 읽는다(사용자 확정, 2026-09). 계정에 Hope가 없으면 `--list-voices`로 고르고 `--voice-a` 지정.
- 모델 `eleven_multilingual_v2`, 출력 `pcm_24000` → 무음 트림(앞 60ms/뒤 120ms) → `0.3s + A + 0.8s + B + 0.5s` 조립 → mp3 (ffmpeg 없으면 wav).
- **한 생성 = 한 문장.** A와 B를 한 번에 묶어 뽑지 않는다 (스펠링비 때 `<break>` 무시·문장 누락 사고).
- 생성 결과는 `audio/.cache/*.pcm`에 캐시 → 재실행·부분 재생성 시 크레딧을 다시 쓰지 않는다. 문장을 고치면 자동으로 그 문장만 새로 뽑힌다.
- 0.3초 미만 결과는 자동 1회 재시도 후 경고. 경고가 뜬 날짜는 직접 들어보고 `--force --date YYYY-MM-DD`로 다시 뽑는다.
- 결과 확인: `audio/N월/manifest.json`의 seconds가 3~7초 범위인지, 날짜 수가 md와 같은지.
- **클라우드 세션(Claude Code on the web)에서는 기본 환경("Default - trusted network access")이 `api.elevenlabs.io`를 막는다(403).**
  세션 안에서는 네트워크 정책도, 환경변수도 바꿀 수 없고 브라우저로 elevenlabs.io에 들어갈 수도 없다.
  클라우드에서 뽑으려면 사용자가 먼저 claude.ai → Code → Environments 에서:
  1. 네트워크 접근에 `api.elevenlabs.io` 허용(또는 제한 없음)
  2. 환경변수 `ELEVENLABS_API_KEY` 추가 (키는 elevenlabs.io → Settings → API Keys 에서 발급)
  을 저장하고 **새 세션**을 열어야 한다. 그 세션에서 `curl -sS -o /dev/null -w "%{http_code}" https://api.elevenlabs.io/v1/voices`
  가 401(키 없음) 또는 200이면 열린 것. 키는 채팅에 붙여넣지 않는다.
  로컬(Windows)에서는 아래 두 줄로 바로 된다.

```bat
set ELEVENLABS_API_KEY=...
python make_audio.py --month 2026-09 --dry-run
python make_audio.py --month 2026-09
```

## 3. PPT (`make_pptx.py`, python-pptx)

8월 판 "Daily-Expressions-7yr-3 AUG.pptx"의 디자인을 그대로 코드로 옮긴 것. 바꾸지 말 것:
- 16:9 (12191695×6858000 EMU), 폰트 Comic Sans MS, 이모지는 Segoe UI Emoji.
- 색: 남색 1F2D5A, 주황 F26B1F, 파랑 1B6FC7, 회색 8A93A6, 하늘 A8C6F0/E8F3FF, 크림 FFF7E8.
- 구성: 표지 → 날짜마다 [티저(DAY N · Sept. 3rd, 큰 이모지, 핵심 표현 60pt 주황) + 대화(A 하늘 말풍선 / B 크림 말풍선, 핵심 표현 주황 굵게, 하단 "이모지   핵심 표현")] → "Great job! / See you next time 👋".
- 날짜 표기: `Sept. 3rd`, `Sept. 21st` (월 약어 + 서수). 파일명 월은 대문자 3글자(SEP).
- 티저 이모지는 핵심 표현이 들어 있는 줄(A 또는 B)의 이모지를 쓴다.
- 검증: `markitdown` 로 텍스트 대조, pptx 스킬의 `validate.py` 통과, LibreOffice로 PDF 렌더해 몇 장 눈으로 확인.
  (LibreOffice엔 Comic Sans가 없어 폭이 다르게 보일 수 있다. 실제 PowerPoint 기준으로 34pt 두 줄까지 말풍선에 들어간다.)

```bat
pip install python-pptx
python make_pptx.py --month 2026-09
```

## 4. 완료 보고

실행한 명령과 출력(날짜 수, 파일 목록, manifest의 길이)을 붙인다. "될 것 같다"는 완료가 아니다.
브랜치 `claude/<월>-daily-expression-*` 로 커밋·푸시하고 드래프트 PR을 연다. mp3는 커밋하지 않는다(로컬 `audio/`에만).

## 과거 자산

- 2026-04: `daily_expressions.md` 첫 달(형식의 원본). 알림장 예시 `notices/notice_2026-04-17.md`.
- 2026-05: 구글 슬라이드 "Daily Expressions May Series - Yr 3" (Question/Answer 카드형, 구버전 디자인).
- 2026-08: 드라이브 "Daily-Expressions-7yr-3 AUG.pptx" (현재 디자인의 원본, python-pptx 생성).
- 2026-09: 이 스킬로 제작. 16일치(9/3~9/30).

## 사용자 협업 규칙

- 목소리·속도 변경 요청 시 짧은 샘플 2~3개를 먼저 보내고 고르게 한다.
- 이미 뽑은 음원은 캐시로 재사용, 새로 뽑는 건 최소화.
- 학습지 오타는 그대로 읽되 알려준다.
- 알림장 형식(`daily_expressions.md`)은 CSV/MD를 손으로 고치듯 함부로 바꾸지 않는다. 형식이 곧 발행물이다.
