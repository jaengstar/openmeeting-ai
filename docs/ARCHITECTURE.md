# 구조

단일 사용자 PC에서 동작한다. Python 표준 라이브러리 HTTP 서버가 127.0.0.1에만 열리고, Chrome 페이지가 오디오와 화면을 맡는다. 프런트엔드 프레임워크는 없다.

```
Meet 탭 소리 ─ getDisplayMedia ─ voice.js(발화 분할) ─┐
내 마이크 ─ getUserMedia ─ mic.js(누르고 말하기) ─────┴─ POST /stt ─ faster-whisper
                                                          │
          발언 목록(페이지 메모리) ← app.js ←──────────────┘
                 │ search.js(BM25와 규칙) → compact.js → context.js(토큰 예산)
                 ▼
          미리보기 → 사용자 승인 → POST /plan/ask → chatgpt.py → api.openai.com
                                                          │ 스트리밍 답변
          tts.js(문장 대기열) ← plan.js ←─────────────────┘
                 │ POST /tts → tts.py → macOS: tts_macos.py(내장 음성), 그 외: eSpeak NG
                 ├─ 로컬 스피커
                 └─ participant.js → POST /participant/play → meet_bridge.py
                                       └ stdin → Docker: meet_worker.py → Joinly → Meet
```

## 경계

| 경계 | 보호 |
|---|---|
| 브라우저 → 서버 | Host와 Origin 일치, `X-Local-Meeting` 헤더, CSP `default-src 'none'` |
| 구독 제어 | 서버가 연 탭만 받는 `X-Meeting-Key`, 계정별 일회용 전송 티켓 |
| 서버 → OpenAI | PKCE, state, nonce, ID 토큰 서명 검증. 토큰은 프로세스 메모리에만 보관 |
| 서버 → 컨테이너 | stdin과 stdout만 사용. 공개 포트, 호스트 장치, 자격 증명 없음 |

회의 발언은 서버에 저장하지 않는다. 페이지 메모리에만 최대 1,200개를 두고 종료, 동의 철회, 페이지 이탈 때 지운다. 홈의 `.openmeeting-ai/registrations.json`에는 앱 등록 정보와 계정 식별자(`sub`)가 남는다.

## 수명 주기

- 참가자 상태는 `idle → joining → waiting(대기실) → muted ⇄ ready`다. Joinly의 `join()`은 대기실에서도 성공을 반환하므로 `meet_worker.admitted()`가 승인을 따로 확인한다. 이 함수는 고정한 Joinly 커밋의 비공개 속성 `_page`를 읽는다. 커밋을 올리면 다시 확인한다.
- 종료 신호를 받으면 서버가 참가자 퇴장, 진행 중인 답변 취소, 토큰 해제를 시간 제한 안에서 수행한다. `run_meet.py`는 이를 최대 45초 기다린다.
- macOS 음성은 첫 로딩에 1초 이상 걸려 별도 프로세스를 서버 시작 때 띄우고 유지한다. 합성이 12초를 넘거나 실패하면 종료하고 다음 요청에서 다시 시작한다. 내장 음성을 쓸 수 없으면 eSpeak NG를 사용한다.
- 로컬 전사기는 한 번에 한 구간만 처리한다. 탭과 마이크가 `decodePCM()` 대기열을 공유한다.
- AI 송출이 시작되면 처리 중이던 발화를 먼저 전사로 넘긴 뒤 탭 전사를 멈춘다. 송출 종료 700ms 후 재개한다.

## ChatGPT에 묶인 부분

`plan.js`의 화면과 `chatgpt.py`의 OAuth, 모델 목록, 스트리밍이 한 제공자를 전제한다. `context.js`의 토큰 계산도 OpenAI 인코딩만 지원한다. 검색, 승인, 음성 입출력은 제공자와 무관하다.
