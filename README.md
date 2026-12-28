# OpenMeeting AI

**Google Meet에서 질문할 때 필요한 발언만 고르는 로컬 도구** · 한국어 프로토타입

참석자 동의 후 회의 발언을 로컬에 모읍니다. 질문을 적으면 관련된 발언을 찾아 미리 보여줍니다. 복사한 텍스트를 본인의 ChatGPT, Claude 또는 Gemini에 직접 붙여 넣어 사용합니다. 선택적으로 본인의 ChatGPT 구독을 연결해 응답을 스트리밍할 수 있습니다. 봇 입장과 회의 음성 송출은 아직 지원하지 않습니다.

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

## 실험 기능 · 내 ChatGPT 구독 사용

[Codex 병행 작업 프롬프트](docs/CODEX.md) · [실제 Meet 및 계정 시험표](docs/VERIFY.md)

수동 복사 모드가 기본입니다. 아래 명령은 계정 연결을 선택한 사람이 본인 데스크톱에서 실행합니다. PR이 병합되기 전에는 저장소를 복제한 뒤 `git switch feat/meet-local-stt-chatgpt`로 이동하세요. 이미 가상 환경을 활성화했다면 설치 단계부터 진행하세요.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-chatgpt.txt
python server.py --chatgpt
```

- Windows PowerShell에서는 가상 환경을 만든 후 `.venv\Scripts\python.exe -m pip install -r requirements-chatgpt.txt`, `.venv\Scripts\python.exe server.py --chatgpt`를 실행해도 됩니다.
- 서버가 자동으로 연 로컬 탭에서 **Continue with ChatGPT**를 선택합니다. 기본 브라우저를 Chrome으로 설정하세요. 새로 고침하면 구독 제어 권한을 잃으므로 이 경우 서버를 종료하고 다시 시작합니다. 실행 URL은 공유하지 마세요.
- OpenAI의 [공식 구독 연결](https://developers.openai.com/siwc/token-sharing-open-source) 대상 계정에서 직접 인증하고 플랜 사용을 승인합니다. 로그인과 모델 목록 조회만으로는 추론이 발생하지 않습니다. 앱의 화면을 보면서 본인의 요청을 직접 전송해야 합니다. 다른 참가자가 자신의 요청을 이 계정으로 처리하는 용도로 사용할 수 없습니다.
- 미리보기에서 선택한 발췌와 질문 전체가 보입니다. 검토 후 **미리보기 전송**을 누르고 한 번 더 승인하면 그 텍스트만 선택 모델에 보냅니다. 원격 오디오, 자동 요약, 대화 이력, 도구는 전송하지 않습니다. 응답은 화면에 표시되며 Meet에 자동 발언하지 않습니다.
- 실제 계정의 구독 한도 또는 사용 가능한 크레딧이 차감될 수 있습니다. 앱의 유료 API 키 전환과 자동 재시도는 없습니다. 화면의 횟수는 현재 연결에서 모델 응답을 요청한 시도 수입니다. 응답에 포함된 토큰 수는 [구독 사용량](https://chatgpt.com/settings/usage)과 별개입니다. 연결은 실제 계정 검증 전 단계입니다.
- 호스트 식별자, 계정 구분자 및 등록 ID는 사용자 홈의 `~/.openmeeting-ai/registrations.json`에 보관합니다. 토큰은 프로세스 메모리에만 둡니다. 계정 전환은 로그아웃 후에 합니다. 회의 종료는 연결을 유지합니다. 로그아웃하면 전사를 중지하고 회의 기록, 질문, 응답도 지웁니다. 원격 해제는 한 번만 시도합니다. 해제 여부를 확인하지 못한 경우 ChatGPT 설정에서 직접 확인하세요.
- 로그인만 허용한 경우 **구독 사용 권한 승인**으로 별도 동의할 수 있습니다. 로그인과 토큰 갱신 시 [계정별 모델 목록](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)을 확인합니다. 선택한 모델이 사라지면 전송을 중단합니다.
- **응답 중단**은 추가 출력을 멈춥니다. 이미 전송한 요청의 차감을 취소할 수는 없습니다. 전송 후에는 질문을 수정하고 다시 승인해야 다음 요청이 가능합니다.
- [인증·권한·한도 오류](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)가 발생하면 전송을 중지합니다. 인증 실패(401) 시 계정을 다시 연결하고, 정책 제한(403) 시 워크스페이스 권한을 확인하세요. 한도 초과(429) 시 **Manage usage**에서 한도를 확인한 뒤 **모델 목록 다시 확인**을 누르세요. 목록 조회는 질문을 다시 보내지 않습니다.
- 전사와 함께 사용하려면 아래의 로컬 모델 준비 후 `python server.py --model models/base --chatgpt`를 실행합니다. 실회의 공유 전 외부 AI에 발췌문을 보낼 수 있는지도 확인하세요.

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
- 서버는 127.0.0.1에서만 동작합니다. 16kHz 단일 채널 음성을 0.5초 정적 또는 8초 단위로 나누어 메모리에서 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)로 한국어 전사합니다. 느린 PC에서는 구간이 누락되거나 문장이 잘릴 수 있습니다. 마이크와 실제 Meet 환경의 음성 품질은 별도 검증이 필요합니다.
- ‘최신 발언 반영’을 누르면 작성 중인 질문에 최근 기록을 다시 적용합니다. 금액·날짜·정정 사항·민감정보·발언에 포함된 지시문을 직접 확인하세요. 선택한 탭의 모든 재생음이 들어올 수 있습니다. 현재 화자 구분과 봇 발화 감지는 없습니다.
- 기록은 창의 메모리에 최근 1,200개까지 유지하고 화면에는 최근 60개를 보여줍니다. 한 발언은 2,000자 이하입니다. 동의 철회나 종료 시 기록을 비우고 캡처를 중지합니다. 이미 복사하거나 다른 서비스에 붙여 넣은 사본은 별도 관리해야 합니다.

## 분량과 사용량

| 모드 | 회의에서 추가하는 내용 | 추가 상한 |
|---|---|---:|
| 질문만 | 없음 | 0 B |
| 절약 | 관련 발언 최대 1개 | 180 B |
| 확장 | 관련 발언 최대 3개 | 480 B |

상한은 줄바꿈을 포함한 UTF-8 바이트입니다. 질문 자체는 자르지 않습니다. 구독 전송 시에는 전체 입력 6,000바이트를 초과하면 전송을 막습니다. 로컬 단어·한글 두 글자 일치와 최근 순위를 이용합니다. 외부 요약, 임베딩, 모델 병렬 요청을 하지 않습니다. 짧은 질문에는 발췌 한 줄도 큰 비중을 차지합니다. 질문만으로 답할 수 있으면 ‘질문만’을 쓰세요.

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
python3 -m pip install -r requirements-chatgpt.txt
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

### 토큰 비교 예시

합성 회의 600개 발언을 대상으로 한 [첫 토큰 측정](https://github.com/jaengstar/openmeeting-ai/actions/runs)에서 o200k_base 본문은 **질문만 8토큰, 같은 발언과 질문을 직접 작성하면 20토큰, 자동 발췌 20토큰, 전체 포함 10,203토큰**이었습니다. 8토큰짜리 질문으로 충분하다면 발췌는 12토큰의 추가 부담입니다.

`node tests/cases.js`는 열 가지 가상 안건에서 담당자·정정된 일정·예산을 묻는 30문항 시험입니다. 자동 발췌를 같은 문장 전체를 직접 입력한 경우 및 ‘입니다.’를 뺀 짧은 입력과 비교합니다. 문장 구조가 규칙적인 합성 실험이므로 실제 회의의 정확도나 비용으로 일반화하지 마세요.
