# B · 한국어 음성 답변

## 엔진 선택

| 후보 | 장점 | 제한 |
|---|---|---|
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng/blob/master/docs/languages.md) | 한국어 ko 지원, CPU 실행, 별도 신경망 가중치 없이 [표준 입출력](https://manpages.debian.org/bookworm/espeak-ng/espeak-ng.1.en.html)을 통한 WAV 생성 | 기계적인 음색, 한국어 발음은 실기 청취 필요 |
| [MeloTTS Korean](https://huggingface.co/myshell-ai/MeloTTS-Korean) | 한국어 신경망 음성, 모델 카드 MIT | 모델 다운로드와 한국어 전처리 의존성, 저사양 PC 지연 확인 필요 |
| macOS 내장 음성(Yuna) | 추가 음성 설치 없이 한국어 PCM 생성. 상주 프로세스에서 짧은 문장 약 0.1초 | macOS 전용. pyobjc(MIT) 필요. 기본 음성은 저용량판이라 음질 청취 필요 |
| 브라우저 내장 합성 | 설치 간편 | 운영체제별 로컬 한국어 음성 유무가 다르고 표준 PCM 추출 경로가 없음 |

macOS에서는 `--setup`이 설치하는 pyobjc로 내장 한국어 음성을 사용한다. 설정에서 고품질 한국어 음성을 내려받으면 그 음성을 우선한다. 첫 로딩에 1초 이상 걸리므로 서버 시작 때 미리 준비하고 프로세스를 유지한다. `say` 명령은 문장마다 2초 이상 걸려 사용하지 않는다. pyobjc가 없거나 다른 운영체제이면 eSpeak NG를 사용한다.

eSpeak NG를 사용할 때는 시스템의 실행 파일을 별도 프로세스로 사용한다. 프로젝트에 실행 파일이나 음성 데이터를 포함하지 않는다. [엔진 라이선스](https://github.com/espeak-ng/espeak-ng/blob/master/COPYING)는 GPL이며 향후 재배포 전 별도로 검토한다. MeloTTS는 향후 비교 후보이며 속도와 음질은 직접 비교하기 전까지 확정하지 않는다.

## 설치와 시험

1. Ubuntu에서는 `sudo apt-get install espeak-ng`, macOS에서는 `run_meet.py --setup`만 실행하면 된다. Windows에서는 [공식 설치 파일](https://github.com/espeak-ng/espeak-ng/releases)을 사용하고 실행 파일이 PATH에서 검색되는지 확인한다. 설치 후 새 터미널에서 `espeak-ng --voices=ko`가 한국어를 표시해야 한다.
2. 기존 앱을 시작한다. TTS만 확인할 때는 빌드 후 `python server.py`를 실행하면 된다. 구독 로그인은 필요 없다.
3. **시험 재생**을 누른다. 짧은 예시 문장이 출력된다. 회의 송출 기능이 켜져 있으면 시험 문장도 회의에 나갈 수 있다. 헤드셋을 쓰고 로컬에서 먼저 확인한다.
4. **답변 음성 재생**은 기본 꺼짐이다. 이 설정을 켜고 본인 질문을 한 번 승인하면 응답이 문장 단위로 재생된다. 긴 문장은 약 80자 단위로 자르고 마침표는 소수점과 구분하기 위해 다음 공백까지 기다린다.
5. **음성 정지**는 읽기만 중단한다. **응답 중단**, 회의 종료, 출력 변경, 다음 질문 승인 시 이전 발화도 취소한다. 이미 전송한 구독 요청은 차감될 수 있다. 속도는 다음 합성부터, 볼륨은 로컬 재생 중에도 적용한다. 회의 출력은 다음 PCM 전송부터 볼륨을 반영한다.
6. `node --test tests/tts.test.js`와 `python -m unittest discover -s tests -p test_tts.py -v`를 실행한다. 엔진 미설치 시 실제 음성 시험만 건너뛴다.

## 인터페이스와 실기 판정

- `POST /tts`는 로컬 앱에서만 호출한다. 180자 이내의 text와 110~240 정수 rate를 받는다. 반환값은 단일 채널 signed PCM16LE, 샘플레이트는 X-Sample-Rate 헤더다. 오디오와 본문은 디스크에 저장하지 않는다. 실패 시 원격 API로 우회하지 않는다.
- 출력은 Web Audio로 재생한다. 회의 어댑터가 활성화되어 있으면 `window.meetOutput.play(Float32Array, sampleRate)`를 사용한다. 재생 종료 시 Promise가 완료되며 취소는 `stop()`을 호출한다. 출력 경로가 바뀌면 `meetoutputchange` 이벤트를 document에 보낸다.
- 실기에서는 한국어 이름, 날짜, 금액, 영문 약어, 소수점, 긴 답변을 확인한다. 두 번째 기기로 첫 음성 지연과 정지 시간, 중복 재생 유무를 측정한다. 음성 정지 10회 중 9회 이상 1초 이내와 질문 변경 후 이전 발화 0회를 목표로 한다. 자동 시험은 음질이나 실제 Meet 도달을 보증하지 않는다.
