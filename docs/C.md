# C · Google Meet 별도 AI 참가자

## 재사용 범위

검토한 [Joinly 소스](https://github.com/joinly-ai/joinly/tree/4ea1259de329aa6965d9fdb806db64a7cdeeb683)는 버전 0.5.4, 마지막 확인 커밋은 2026-09-01이다. MCP의 speak_text는 문장을 다시 합성하고 MeetingSession은 전사 컨트롤러를 시작한다. 대신 [BrowserMeetingProvider](https://github.com/joinly-ai/joinly/blob/4ea1259de329aa6965d9fdb806db64a7cdeeb683/joinly/providers/browser/meeting_provider.py)의 입장 확인과 가상 마이크를 사용한다. 실제 Meet UI 호환성은 미확인이다.

호스트 서버는 직접 실행한 단일 Docker Compose 참가자에 입장 정보와 PCM을 표준 입력으로 전달한다. 외부 MCP 포트, 호스트 마이크, 계정 자격 증명, Docker 소켓 공유가 없다. Joinly 기반 이미지에 모델이 포함되지만 전사와 합성 기능을 호출하지 않는다. 개발 서버는 신뢰하는 사용자 한 명의 PC에서만 실행한다.

## 로컬 시험

1. 먼저 README대로 번들을 빌드한다. 가상 환경에서 `python server.py --participant mock`을 실행한다. 로컬 UI에서 동의 후 AI 참가자를 펼치고 가상 주소 `https://meet.google.com/abc-defg-hij`와 이름을 넣는다. 모의 입장, 음소거 해제, 송출 선택, 퇴장을 확인한다. mock은 소리를 재생하지 않는다.
2. 실제 시험은 Docker Compose v2와 BuildKit이 가능한 PC에서 진행한다. `docker compose -f compose.meet.yaml build participant`를 실행한다. 고정된 Joinly Git 커밋에서 빌드하며 처음에 Chromium과 모델 다운로드로 수 GB가 필요할 수 있다. 패키지나 장치 문제가 있다면 실험을 중단한다.
3. `python server.py --participant docker`로 시작한다. 전사와 구독이 필요하면 `--model models/base --chatgpt`를 추가한다. 데스크톱 Chrome과 별도 수신 기기에서 헤드셋을 사용한다.
4. 게스트 입장이 허용된 테스트 회의에서 전원 동의 후 정식 Meet 주소(쿼리 제외)와 표시 이름을 입력한다. 이름에 AI 표시가 붙는다. 주최자가 입장을 승인하고 참가자 목록과 초기 음소거를 확인한다. 인증 요구, 입장 거절 및 시간 초과 시 우회하지 않는다.
5. 음소거 해제 후 송출을 선택한다. B의 합성 기능이 없으면 개발자 도구에서 아래 0.4초 테스트 톤을 사용한다. 이 시험에는 구독이 필요 없다. 사전에 참여자에게 고지하고 낮은 볼륨에서 시작한다.

```js
await window.meetOutput.play(Float32Array.from({length:9600},(_,i)=>0.04*Math.sin(i*2*Math.PI*440/24000)),24000)
```

6. 합성 음성도 별도 기기로 들어본다. 공급자는 단일 채널 Float32와 8~48kHz 정수 샘플레이트, 호출당 최대 30초를 지원한다. 동시 재생은 거절한다. 송출 도중 음소거·중단·퇴장을 시험하고, 다음 문장에서 이전 소리가 재생되지 않는지 확인한다.
7. 앱의 퇴장 또는 회의 종료를 누른 후 참가자 목록과 `docker ps --filter name=openmeeting-`를 둘 다 확인한다. 정상 종료 시 전용 프로세스가 정리된다. 브라우저가 비정상 종료되면 서버가 약 120~130초 뒤 정리를 시도한다. Docker 오류나 앱 강제 종료 시 남은 컨테이너의 이름을 확인한 후 해당 컨테이너만 직접 중지한다.

## 한계

- 실제 전사나 별도 수신 장치에서 송출을 확인하지 않았다. 가상 마이크에 전달한 성공 상태는 원격 청취를 보장하지 않는다. 20초 연결 점검은 로컬 프로세스의 생존 확인이고 Meet의 재입장 보장은 없다.
- 합성 음성이 전사로 되돌아오는 것을 줄이기 위해 송출 중과 직후 700ms는 탭 오디오를 제외한다. 이 구간에 함께 말한 사람의 발언도 제외된다. 전송은 사용자가 별도로 승인한다.
- 화면에서 전사를 중지해도 AI 참가자가 퇴장하지는 않는다. 다른 참가자에게 들리는 음성을 중단하려면 음소거나 퇴장을 사용한다. 이미 원격에 전달된 PCM은 취소할 수 없다.
