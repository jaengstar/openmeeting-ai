# Codex 병행 개발 가이드

기준은 PR #1의 최신 커밋입니다. 병합 전에는 `feat/meet-local-stt-chatgpt`에서 시작하고 병합 후에는 최신 `main`에서 시작합니다. 서로 다른 작업 트리 두 개에서 아래 A와 B를 각각 실행합니다. 두 트리의 소스 파일은 분리되지만 OS 사용자 홈과 네트워크 포트는 공유할 수 있습니다. A에서는 구독 모드를 켜지 말고 B에서만 계정 등록 정보를 다룹니다.

## A · 회의하는 PC의 로컬 Codex

데스크톱 Chrome과 실제 오디오 장치가 필요한 작업입니다. 실회의 내용은 Codex에 붙여 넣지 않습니다.

```text
jaengstar/openmeeting-ai에서 docs/ROADMAP.md와 docs/VERIFY.md를 읽고 전사 품질을 검증해 줘.
브랜치 작업은 web/voice.js, web/app.js의 오디오 경로,
tools/verify_stt.py, tests/voice.test.js 및 새 전사 테스트에 한정해.
먼저 기존 테스트를 실행하고 격리된 Python 환경에서 faster-whisper를 준비해.
한국어 모델은 로컬에 있으면 재사용하고, 없으면 공개 다국어 base 모델만 준비해.
서버를 --port 8765 --model models/base로 실행하고 ChatGPT는 연결하지 마.
내가 동의받은 테스트 회의에서 Meet 탭 오디오를 공유할 때까지 합성 테스트를 계속해.
마이크나 회의 참가를 대신 승인하지 말고 실제 참가자의 음성·원문은 기록하거나 출력하지 마.
30개 가상 안건 발화의 담당자, 정정된 날짜, 금액이 정확한지 확인하는 절차를 제공해.
동의받은 private-fixtures/manifest.json이 있으면 로컬 평가 도구를 실행하되
Codex에 파일 본문을 가져오지 말고 집계만 사용해. 실제 시험을 못 하면 미검증으로 구분해.
전사 지연 p50·p95, 큐 누락, 의미 보존율을 정리하고 누락이나 지연의 원인을 찾아 최소 수정해.
기존 UI와 /stt 규격을 유지해. 개인 자료를 제외한 코드와 회귀 테스트만 커밋해.
```

## B · 독립 작업 트리 또는 Codex 클라우드

네트워크 연결 없이 실행할 모의 시험입니다. 준비 단계에서 Python 3.12, Node 22, Chromium과 패키지를 설치합니다. 비밀 키나 개인 계정 로그인이 필요하지 않습니다.

```text
jaengstar/openmeeting-ai의 ChatGPT 인증·스트리밍을 검토하고 회귀 테스트를 강화해 줘.
chatgpt.py, web/plan.js, tests/test_plan.py 및 별도 모의 테스트만 수정해.
공식 Sign in with ChatGPT 오픈소스 앱 문서와 docs/VERIFY.md를 기준으로 삼아.
실제 OpenAI 요청, 로그인, 토큰 조회, 개인 계정 파일 읽기 없이 임시 디렉터리와
httpx.MockTransport를 사용해. 등록과 재로그인, 권한 미부여, 잘못된 nonce,
토큰 교체, 401·403·429, 스트림 절단, 로그아웃 도중 요청, 동시 전송을 검증해.
사용자 승인 전 추론 0회, 승인한 질문당 최대 1회, 자동 재시도와 API 키 대체 0회를 확인해.
승인한 미리보기 외 회의 원문이나 다른 계정 문맥이 전송되면 재현 테스트부터 추가해.
에러나 로그에 비밀값을 남기지 마. 객관적인 실패를 고친 후 테스트 결과와 남은 위험을 보고해.
```

## C · 통합 후 로컬 Codex

```text
두 작업의 변경 파일과 테스트를 검토하고 충돌 없이 통합해 줘. 원격 main은 변경하지 마.
README의 테스트를 실행하고 docs/VERIFY.md의 실제 계정 시험을 준비해.
실제 로그인과 승인은 내가 직접 할 거야. 계정 파일, 인증 링크, 토큰을 읽거나 출력하지 마.
같은 PC의 기본 Chrome에서 --port 8766 --chatgpt와 로컬 전사 모델로 앱을 시작해.
회의 전사 중에는 모델 요청이 없는지 확인하고, 가상 안건으로 전송 취소 후
내가 한 번 직접 승인한 질문만 시험해. 추가 요청이나 유료 API 대체는 금지해.
질문만, 같은 맥락 수동 입력, 자동 발췌, 전문 비교는 로컬에서만 해.
실측한 요청 횟수, 입력·출력 토큰, 제공자가 보여 준 차감량과 미확인 사항을 분리해.
개인정보 없이 결과를 정리하고 테스트가 끝나면 로컬 서버를 종료해.
```

[Codex 작업 트리 안내](https://learn.chatgpt.com/docs/environments/git-worktrees) · [오픈소스 앱 로그인 명세](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [모델 호출 명세](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
