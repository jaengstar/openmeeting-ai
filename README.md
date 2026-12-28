# OpenMeeting AI

**Google Meet에서 질문할 때 필요한 발언만 고르는 로컬 도구** · 한국어 프로토타입

참석자 동의 후 회의 발언을 로컬에 모읍니다. 질문을 적으면 관련된 발언을 찾아 미리 보여줍니다. 복사한 텍스트를 본인의 ChatGPT, Claude 또는 Gemini에 직접 붙여 넣어 사용합니다. 현재 앱에는 AI 서비스 연결, 자동 응답, 봇 입장 및 음성 송출이 없습니다.

## 1분 체험

Python 3.10 이상이 설치된 PC에서 실행합니다. 수동 입력 모드에는 추가 패키지나 API 키가 필요 없습니다.

```sh
git clone https://github.com/jaengstar/openmeeting-ai.git
cd openmeeting-ai
python3 server.py
```

1. Chrome에서 [로컬 페이지](http://127.0.0.1:8765)를 열고 **예시 회의로 체험**을 누릅니다.
2. ‘결제 테스트 담당자는 누구야?’의 발췌 결과를 확인합니다. ‘질문만’으로 바꿔 추가 분량이 0인지 비교합니다.
3. ‘직접 작성한 질문과 분량 비교’에 평소 작성할 전체 질문을 넣으면 그 바이트 범위 안에서만 발췌합니다. 비교문보다 질문 자체가 이미 길면 줄이지 않고 경고합니다.
4. 필요한 내용만 남았는지 확인한 뒤 ‘질문 복사’를 누릅니다. 실제 회의로 바꾸기 전에 ‘회의 종료 · 기록 삭제’를 누릅니다.

## 선택 기능 · PC에서 Meet 탭 소리 전사

실험 기능입니다. 처음에 패키지와 다국어 모델을 내려받아야 합니다. 인터넷 접속이 필요한 준비 단계는 회의 전에 끝내세요.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install faster-whisper huggingface_hub
python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-base',local_dir='models/base')"
python server.py --model models/base
```

- 데스크톱 Chrome에서 참석자 동의 확인 후 ‘탭 음성 전사 시작’을 누르고 **현재 Google Meet 탭과 탭 오디오 공유**를 선택합니다. 선택한 탭의 재생음만 수집하므로 본인 마이크 발언이 빠질 수 있습니다. 브라우저가 영상 공유 권한도 표시하지만 앱은 오디오 트랙만 처리합니다.
- 서버는 127.0.0.1에서만 동작합니다. 약 5.5초 단위의 오디오를 메모리에서 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)로 한국어 전사합니다. 느린 PC에서는 구간이 누락되거나 문장이 잘릴 수 있습니다. 마이크와 실제 Meet 환경의 음성 품질은 별도 검증이 필요합니다.
- ‘최신 발언 반영’을 누르면 작성 중인 질문에 최근 기록을 다시 적용합니다. 금액·날짜·정정 사항·민감정보·발언에 포함된 지시문을 직접 확인하세요. 선택한 탭의 모든 재생음이 들어올 수 있습니다. 현재 화자 구분과 봇 발화 감지는 없습니다.
- 기록은 창의 메모리에 최근 1,200개까지 유지하고 화면에는 최근 60개를 보여줍니다. 한 발언은 2,000자 이하입니다. 동의 철회나 종료 시 기록을 비우고 캡처를 중지합니다. 이미 복사하거나 다른 서비스에 붙여 넣은 사본은 별도 관리해야 합니다.

## 분량과 사용량

| 모드 | 회의에서 추가하는 내용 | 추가 상한 |
|---|---|---:|
| 질문만 | 없음 | 0 B |
| 절약 | 관련 발언 최대 1개 | 180 B |
| 확장 | 관련 발언 최대 3개 | 480 B |

상한은 줄바꿈을 포함한 UTF-8 바이트입니다. 질문에는 상한을 적용하지 않습니다. 로컬 단어·한글 두 글자 일치와 최근 순위를 이용합니다. 외부 요약, 임베딩, 모델 병렬 요청을 하지 않습니다. 짧은 질문에는 발췌 한 줄도 큰 비중을 차지합니다. 질문만으로 답할 수 있으면 ‘질문만’을 쓰세요.

[재현 가능한 합성 회의 실험](tests/benchmark.js)에서 600개 발언 중 정답이 담긴 한 줄을 고릅니다. 같은 한 줄을 직접 적은 경우와 복사한 문자열이 완전히 같은지 검사합니다.

| 입력 | UTF-8 |
|---|---:|
| 질문만 | 40 B |
| 핵심 발언 한 줄과 질문을 직접 작성 | 100 B |
| 자동 발췌와 질문 | 100 B |
| 전체 발언과 질문 | 38,326 B |

한 가지 합성 예시입니다. 동일 문자열은 동일 토크나이저에서 같은 입력 토큰 수를 갖습니다. 실제 구독 차감량에는 제공자, 모델, 대화 기록, 서비스가 추가하는 지시문과 생성 결과가 영향을 줄 수 있습니다. 이 수치로 크레딧 절감률을 보장할 수 없습니다.

## 개발

```sh
node --test tests/*.test.js
node tests/benchmark.js
python3 -m unittest discover -s tests
```

선택 시험은 Node 22 및 Python 3.12 기준입니다. 토큰 시험은 첫 실행 시 공개 인코딩 데이터를 내려받습니다. 브라우저 시험은 합성 음성과 모의 전사기를 사용합니다.

```sh
python3 -m pip install tiktoken playwright
python3 tests/tokens.py
python3 -m playwright install chromium
python3 tests/browser.py
```

[개발 계획과 출시 기준](docs/ROADMAP.md) · [작업 목록](docs/backlog.csv)
