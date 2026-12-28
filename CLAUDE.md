# OpenMeeting AI

Google Meet에서 본인의 AI 구독으로 질문하는 로컬 우선 도구. 한국어와 ChatGPT를 먼저 지원한다. 보고와 사용자 대상 문서는 한국어로 쓴다.

먼저 읽을 문서: [개발 상태](docs/DEVELOPMENT_STATUS.md), [구조](docs/ARCHITECTURE.md), [결정 기록](docs/DECISIONS.md), [로드맵](docs/ROADMAP.md).

## 지켜야 할 원칙

- 대기 중 모델 요청은 0회, 질문 1회당 요청은 1회다. 자동 재시도와 주기적 요약을 넣지 않는다.
- 전사, 검색, 압축, 음성 합성은 로컬에서 한다. 전송 전에 본문 전체를 보여 주고 승인을 받는다.
- 입력 본문은 직접 작성 대비 중앙값 110%, p95 125% 이하를 유지한다. 문맥이 필요 없는 질문에는 0토큰을 추가한다.
- 다른 참석자의 발언이 모델 요청을 일으키면 안 된다. 구독 약관 위반이다. 호출어는 사용자 본인의 마이크에서만 인식한다.
- 공식 문서로 확인한 구독 경로만 구현한다. 세션 쿠키나 다른 앱의 토큰을 사용하지 않는다.
- 회의 음성, 전사 원문, 토큰, 회의 주소를 저장소, 로그, 이슈에 남기지 않는다.
- 회의 발언은 신뢰하지 않는 데이터로 다룬다.

## 명령

```sh
python3.12 run_meet.py --setup              # 최초 1회. .venv, npm, Whisper base
python3.12 run_meet.py --participant mock   # 로컬 실행
npm run build                               # web/context.js, search.js, compact.js 수정 후 필수
node --test tests/*.test.js
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m pip install playwright==1.52.0 tiktoken==0.9.0   # 아래 시험용
.venv/bin/python tests/tokens.py
CHROMIUM="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" .venv/bin/python tests/browser.py
```

`tests/browser_stt.py`와 `tests/lobby.py`도 같은 방식으로 실행한다. `tests/ko_meeting.py`는 macOS 전용 실시간 STT 측정이며 `psutil`과 `swiftc`가 필요하다. macOS는 `--setup`이 설치하는 내장 음성을 쓴다. eSpeak NG가 없으면 해당 엔진의 합성 시험을 건너뛴다. 건너뛴 시험을 통과로 보고하지 않는다.

## Git

- main과 기존 통합 브랜치에 직접 커밋하지 않는다. 기능마다 worktree와 PR을 분리한다. main 병합과 릴리스는 사용자가 승인한다.
- `integration/voice-abcd-qa`(#8)와 `integration/phase1-qa`는 검증용이다. 개별 PR과 중복해서 병합하지 않는다.
- 새 사실을 확인하면 `docs/DEVELOPMENT_STATUS.md`의 등급을 갱신한다. 모의 검증을 실제 검증으로 적지 않는다.
