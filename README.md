# OpenMeeting AI

> [개발 상태](docs/DEVELOPMENT_STATUS.md) · [구조](docs/ARCHITECTURE.md) · [구독 지원 범위와 결정](docs/DECISIONS.md)

> **ABCD 검증 전용** · [로컬 실기 체크리스트](docs/LOCAL_CHECKS.md)

> **이전 통합 테스트** · [PC 설치, 두 기기 시험 절차와 검증 결과](docs/INTEGRATION.md) · `python run_meet.py --setup` 후 `python run_meet.py`
**Google Meet에서 질문할 때 필요한 발언만 고르는 로컬 도구** · 한국어 프로토타입

참석자 동의 후 회의 발언을 로컬에 모읍니다. 질문을 적으면 관련된 발언을 찾아 미리 보여줍니다. 복사한 텍스트를 본인의 ChatGPT, Claude 또는 Gemini에 직접 붙여 넣어 사용합니다. 선택적으로 본인의 ChatGPT 구독을 연결해 응답을 스트리밍할 수 있습니다. 이 브랜치에서는 마이크 질문, 한국어 음성 답변, 선택적 Joinly 참가자 송출과 Eco 압축을 시험할 수 있습니다.

## 1분 체험

Python 3.10 이상과 Node.js 22 이상을 사용합니다. 처음에는 npm으로 토크나이저와 빌드 도구를 설치합니다. 빌드 후에는 Python만으로 로컬 검색과 토큰 계산을 오프라인에서 실행할 수 있습니다.

```sh
git clone https://github.com/jaengstar/openmeeting-ai.git
cd openmeeting-ai
npm ci --ignore-scripts
npm run build
python3 server.py
```

1. Chrome에서 [로컬 페이지](http://127.0.0.1:8765)를 열고 **예시 회의로 체험**을 누릅니다.
2. ‘결제 테스트 담당자는 누구야?’의 발췌 결과를 확인합니다. ‘Direct · 질문만’으로 바꿔 추가 분량이 0인지 비교합니다.
3. ‘직접 작성한 질문과 분량 비교’에 평소 작성할 전체 질문을 넣으면 그 토큰 범위 안에서만 발췌합니다. 비교문보다 질문 자체가 이미 길면 줄이지 않고 경고합니다.
4. 필요한 내용만 남았는지 확인한 뒤 ‘질문 복사’를 누릅니다. 실제 회의로 바꾸기 전에 ‘회의 종료 · 기록 삭제’를 누릅니다.

## 실험 기능 · 내 ChatGPT 구독 사용

[Codex 병행 작업 프롬프트](docs/CODEX.md) · [실제 Meet 및 계정 시험표](docs/VERIFY.md)

수동 복사 모드가 기본입니다. 아래 명령은 계정 연결을 선택한 사람이 본인 데스크톱에서 실행합니다. 위의 빌드를 먼저 완료하세요. 이미 가상 환경을 활성화했다면 설치 단계부터 진행하세요.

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
python -m pip install faster-whisper==1.2.1 av==16.1.0 huggingface_hub
python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-base',local_dir='models/base')"
python server.py --model models/base
```

- 데스크톱 Chrome에서 참석자 동의 확인 후 ‘탭 음성 전사 시작’을 누르고 **현재 Google Meet 탭과 탭 오디오 공유**를 선택합니다. 선택한 탭의 재생음만 수집하므로 본인 마이크 발언이 빠질 수 있습니다. 브라우저가 영상 공유 권한도 표시하지만 앱은 오디오 트랙만 처리합니다.
- 서버는 127.0.0.1에서만 동작합니다. 16kHz 단일 채널 음성을 0.5초 정적 또는 8초 단위로 나누어 메모리에서 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)로 한국어 전사합니다. 느린 PC에서는 구간이 누락되거나 문장이 잘릴 수 있습니다. 마이크와 실제 Meet 환경의 음성 품질은 별도 검증이 필요합니다.
- ‘최신 발언 반영’을 누르면 작성 중인 질문에 최근 기록을 다시 적용합니다. 금액·날짜·정정 사항·민감정보·발언에 포함된 지시문을 직접 확인하세요. 선택한 탭의 모든 재생음이 들어올 수 있습니다. 현재 화자 구분과 봇 발화 감지는 없습니다.
- 기록은 창의 메모리에 최근 1,200개까지 유지하고 화면에는 최근 60개를 보여줍니다. 한 발언은 2,000자 이하입니다. 동의 철회나 종료 시 기록을 비우고 캡처를 중지합니다. 이미 복사하거나 다른 서비스에 붙여 넣은 사본은 별도 관리해야 합니다.

## 분량과 사용량

| 모드 | 질문에 더할 수 있는 본문 토큰 |
|---|---:|
| Direct | 0 |
| Eco (기본) | 50 |
| Balanced | 150 |
| Deep | 500 |

- 추가 분량은 줄바꿈을 포함한 최종 입력 토큰 수에서 질문 토큰 수를 뺀 값입니다. 비교문이 있으면 두 한도 중 낮은 쪽을 사용합니다. 선택한 근거가 다 들어가지 않으면 경고하고 복사와 전송을 막습니다. 발췌 범위를 늘리거나 비교문을 조정하세요. 질문만 보낼 때는 Direct를 선택하세요. 구독 전송에는 기존의 전체 6,000바이트 제한도 적용됩니다.
- 복사 대상 모델이나 연결 계정에서 선택한 모델에 맞춰 브라우저에서 `gpt-tokenizer`로 계산합니다. GPT-4o·4.1·5와 o1·o3·o4 계열은 `o200k_base`, GPT-4·3.5 Turbo는 `cl100k_base`입니다. 알 수 없는 모델은 `o200k_base`로 추정해 표시합니다. 다른 서비스에 붙여 넣을 때는 실제 토큰 수가 달라질 수 있습니다. 제공자가 추가하는 지시문, 대화 기록, 출력, 추론 및 구독 차감량은 계산에 포함되지 않습니다.
- 조사와 띄어쓰기를 고려한 한글 두 글자 단위와 단어로 BM25 점수를 계산합니다. 안건과 담당자·날짜·금액 등 질문 속성을 대조해 정정과 취소를 우선하며 ‘원래’, ‘변경 전후’, ‘방금’을 구분합니다. 명시적인 주어가 없는 정정은 바로 앞 발언과 함께 고릅니다. 일반적인 설명 요청 등에는 발췌를 생략합니다. 넓은 범위의 정리 요청은 상위 6개 후보를 사용하므로 전문이 필요하면 별도로 확인하세요. 생략된 주어, 부정, 복잡한 번복, 전사 오류는 오판할 수 있습니다.
- 같은 대화에 계속 붙여 넣을 때만 ‘같은 대화에 이어서 복사’를 켜세요. 현재 회의에서 복사에 성공한 발언 번호를 기억합니다. 새 대화이거나 이전 복사문을 붙여 넣지 않았다면 끄세요. 구독 전송은 매번 독립된 요청이라 필요한 근거를 다시 포함합니다. 질문 이력과 비교문은 전송하지 않습니다. 회의 종료 시 기록을 지웁니다.
- 발췌와 예산 계산에는 외부 임베딩, 자동 요약, 모델 호출이 없습니다. 토큰 수만으로 실제 크레딧 차감을 예측할 수 없습니다.

## 로컬 검증

`web/context.js`나 `web/search.js`를 수정하면 브라우저 시험 및 서버 실행 전에 `npm run build`를 다시 실행하세요. 생성된 `web/context.bundle.js`는 커밋하지 않습니다. CI 기준은 Node.js 22와 Python 3.12입니다.

```sh
npm ci --ignore-scripts
npm run build
python3 -m pip install -r requirements-chatgpt.txt
node --test tests/*.test.js
node tests/benchmark.js
node tests/cases.js
python3 -m unittest discover -s tests
python3 -m pip install tiktoken==0.9.0 playwright==1.52.0
python3 tests/tokens.py
python3 -m playwright install chromium
python3 tests/browser.py
```

패키지와 브라우저를 준비한 뒤에는 시험에 인터넷이 필요 없습니다. Python `tiktoken`은 npm 패키지에 포함된 두 사전의 해시를 확인하고, JS가 계산한 질문·발췌 포함 입력·전문 토큰 수를 검산합니다. 브라우저 시험은 합성 음성, 모의 전사기와 모의 구독 서비스를 사용합니다.

### 한국어 가상 회의 27개, 질문 115개

[평가 자료](tests/meetings.js)에 발췌 결과와 별도로 직접 작성한 짧은 배경과 필수 발언 번호를 지정했습니다. 검색에는 질문과 회의만 제공합니다. [기준 구현](tests/legacy.js)은 `34cb128`의 기본 모드입니다. 필수 발언을 빠뜨리거나 지난 결정 등 다른 발언을 더하면 실패입니다. 회의가 필요 없는 6문항은 보존율에서 제외하며 모두 질문만 남아야 합니다.

| 평가 | 기존 방식 | BM25 단독 | BM25 + 한국어·시간 규칙 (Eco) |
|---|---:|---:|---:|
| 한 줄 정답의 정확한 선택 | 81/103 | 80/103 | 103/103 |
| 여러 줄 포함 필수 발언 일치 | 81/109 | 단일 후보만 평가 | 109/109 |

| Eco 자동 입력 ÷ 직접 입력 (115문항) | 중앙값 | p95 |
|---|---:|---:|
| o200k_base | 107.14% | 130.77% |
| cl100k_base | 105.71% | 127.03% |

직접 입력은 짧은 배경과 질문, 자동 입력은 선택한 발언 원문과 같은 질문입니다. [토큰 시험](tests/tokens.py)은 전체와 필수 발언이 있는 문항 각각의 중앙값 110% 이하, 보존율 90% 이상을 검사합니다. 개발에 사용한 합성 자료의 결과입니다. 원문을 유지하면서 일부 긴 발언은 [로드맵](docs/ROADMAP.md)의 추가 목표인 p95 125%를 넘었습니다. 실제 회의와 구독 차감은 미검증입니다.

[600개 발언 비교](tests/benchmark.js)에서는 o200k_base 기준 질문만 8토큰, 같은 발언을 직접 붙인 입력과 자동 입력 각 20토큰, 전문 포함 10,203토큰입니다. 최초 색인과 초기화 이후의 미리보기 지연도 함께 출력합니다.

[개발 계획과 출시 기준](docs/ROADMAP.md) · [작업 목록](docs/backlog.csv)
