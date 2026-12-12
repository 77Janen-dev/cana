# INSTALL_FOR_AI.md — CANA AI 자동 설치 절차서

> 슬로건: "AI에게 핸드폰을 선물해 주세요."
> 대상: PC에서 실행 중인 AI 코딩 에이전트(Claude Code, Codex CLI, Antigravity `agy`).
> 목적: 사용자가 "이 문서를 읽고 CANA를 설치해줘"라고 지시했을 때, AI가 아래 7단계 순서대로 점검·설치·검증을 수행한다.
> 범위: PC 로컬 환경 설치 및 검증까지 다룬다. 핸드폰 접속 및 원격 지시 구성은 이 문서의 범위에서 제외한다.

---

## 실행 전 필수 원칙

1. **사용자 승인 없이 설정 파일을 수정하지 않는다.** 설정을 바꾸는 모든 단계(3-3 `init`, 4단계 `install`, 4-3 `PATH`·Codex 기상 설정, 6단계 재설치·`chat_port` 변경, 7단계 `uninstall`·백업 복원)에서는 반드시 각 단계의 **`[승인 지점]`**에서 바꾸는 파일·바뀌는 항목·되돌리는 법을 먼저 보여 주고 사용자의 명시적 승인을 받는다.
2. **비밀 키(`secret`, `chat_user_key`)를 화면이나 대화에 출력하지 않는다.** `secret`은 `init` 실행 시 2G폰이 무작위로 생성해 PC의 로컬 설정 파일(`~/.2g-phone/config.json`)에만 저장한다. 설정 파일은 동기화 폴더 밖에 두며, 키를 보관함이나 문자로 공유하지 않는다.
3. **자료에 없는 명령·옵션·파일명·수치를 임의로 만들어 실행하지 않는다.** 문서에 `[확인 필요: ...]`로 표시된 항목은 사용자에게 확인하거나 추측 실행을 중단한다.
4. **기존 설정을 임의로 삭제하지 않는다.** 설치기(`install`)는 기존 설정을 지우지 않고 2G폰 항목만 병합하며, 사용자 셸 프로필(`.bashrc`, PowerShell 프로필)은 건드리지 않는다.

---

## 1단계: 환경 점검

설치를 시작하기 전에 OS, Python 버전, 대상 AI 호스트를 점검한다.

### 점검 명령 및 판정 기준

- **파이썬**: `python --version` (또는 `python3 --version`). **3.9 이상**이면 통과한다.
- **AI 호스트**:
  - Windows: `where claude`, `where codex`, `where agy`
  - macOS·Linux: `command -v claude`, `command -v codex`, `command -v agy`
  - 경로가 나온 것만 설치 대상으로 삼는다. 하나도 없으면 중단하고 사용자에게 알린다.
- **Node.js** (핸드폰 연결용 `clasp`에 필요): `node --version`. **22 이상**이면 통과한다(clasp 공식 요구). 없거나 낮으면 사용자 승인을 받고 설치한다.
  - Windows: `winget install --id OpenJS.NodeJS.LTS -e`
  - macOS: `brew install node`
  - Linux: 배포판 패키지 관리자 또는 https://nodejs.org 의 LTS 설치 안내
  - 사용자가 설치를 거절하면 PC 설치는 그대로 진행하고, 핸드폰 연결 단계만 건너뛴다고 알린다.

| 항목 | 확인 내용 | 통과 기준 | 미충족 시 행동 |
|---|---|---|---|
| OS | Windows / macOS / Linux 구분 | PC 운영체제 확인 완료 | 감지 실패 시 사용자에게 OS 확인 |
| Python | `python --version` (또는 `python3 --version`) | **Python 3.9 이상** (표준 라이브러리만 사용) | 3.9 미만 또는 미설치 시 중단 후 Python 3.9 이상 설치 안내 |
| AI 호스트 | `where` / `command -v`로 경로 확인 | `claude`, `codex`, `agy` 중 1개 이상 경로 확인 | 하나도 없으면 중단 후 사용자에게 알림 |
| Node.js | `node --version` | **22 이상** | ⚠ 사용자 승인 후 LTS 설치. 거절 시 핸드폰 연결만 건너뜀 |

### 호스트별 지원 판정 기준

- **지원(완전)**: `claude`(Claude Code), `codex`(Codex CLI 0.174, 반드시 `2g-codex` 실행기 사용).
- **지원(일부 검증 중)**: `agy`(Antigravity CLI).
- **입력 대기 깨우기 미지원**: Codex VS Code 확장 패널, 단독 `codex` 실행. 사용자가 이를 쓰는 경우 반드시 `2g-codex`(또는 `codex --remote unix://`)로 전환해야 함을 먼저 알린다.
- **미지원**: Gemini CLI. 대상이 Gemini CLI뿐이면 설치를 중단하고 미지원임을 보고한다.

---

## 2단계: CANA 코드 내려받기

저장소를 로컬에 복제하고 작업 디렉터리로 이동한다.

```bash
git clone https://github.com/77Janen-dev/cana.git
cd cana
```

- PyPI에는 아직 배포하지 않았다. 설치는 `git clone` 방식만 쓴다.
- 전역 명령은 등록하지 않는다. 모든 명령은 clone한 `cana` 폴더 안에서 `python twogphone.py ...`로 실행한다. 단, `install`이 만드는 실행기(`2g-claude`·`2g-codex`·`2g-agy`)는 4-3의 PATH 안내를 따른다.

### 성공 판정
- `cana` 디렉터리 안에 `twogphone.py` 파일이 존재하면 통과한다.

---

## 3단계: 보관함 위치 확인, 쓰기 시험 및 초기화 (`init`)

보관함 경로를 AI가 임의로 정하지 않는다.

### 3-1. 사용자에게 보관함 위치 질문
- 사용자에게 문자 보관함 폴더 경로를 묻는다.
- 예시 안내:
  - 단일 PC 로컬 폴더: `D:/2g-mailbox`
  - 여러 PC 간 동기화(로밍): 구글드라이브·OneDrive·Dropbox·Tailscale 동기화 폴더(예: `G:/내 드라이브/2g-mailbox`)

### 3-2. 보관함 쓰기 시험
- 별도 쓰기 시험 명령은 없다. 3-3 `init`이 보관함 폴더를 만들며, 이때 오류가 나면 쓰기 권한이 없는 것이므로 다른 경로를 요청한다. 실제 파일 쓰기는 5단계 첫 문자 발송(`send`)이 겸해서 확인한다.

### 3-3. 초기화 및 비밀 키(`secret`) 설정

> **[승인 지점 — 필수]**
> - **바꾸는 파일**: `~/.2g-phone/config.json`
> - **바뀌는 항목**: 기존 `~/.2g-phone/config.json`이 있으면 `mailbox`와 `lang`을 덮어쓴다(`--lang`을 빼면 `en`으로 바뀜). `--machine`·`--secret`을 주면 그 값도 덮어쓴다.
> - **승인 전 확인**: 기존 `~/.2g-phone/config.json`이 존재하면 현재 `mailbox`·`lang` 값을 먼저 사용자에게 보여 주고 승인을 받은 뒤 `init`을 실행한다.
> - **되돌리는 법**: 실행 전 기존 `~/.2g-phone/config.json`을 별도 복사해 두거나, 이전 `mailbox`·`lang` 값으로 `init`을 다시 실행해 복원한다.

- 기본 초기화 명령은 아래 하나로 실행한다:
```bash
python twogphone.py init --mailbox "<보관함 경로>" --lang ko
```
- `--secret` 없이 `init`을 실행하면 2G폰이 무작위 `secret`을 직접 만들어 PC 로컬 설정(`~/.2g-phone/config.json`)에만 저장한다. AI가 무작위 문자열을 직접 만들어 `--secret`에 넣지 않는다(명령줄과 대화 로그에 `secret`이 남기 때문이다).
- `--secret` 옵션은 **두 번째 PC를 같은 보관함에 붙일 때, 첫 PC의 `secret`을 사용자가 직접 옮겨 넣는 경우**에만 사용한다:
```bash
python twogphone.py init --mailbox "<보관함 경로>" --machine <PC이름> --secret "<첫 PC의 비밀값>"
```
- **비밀 키 보안 규칙**:
  - 두 번째 PC에 `--secret`을 적용할 때도 AI가 값을 화면이나 대화에 출력하지 않는다.
  - 설정 파일(`~/.2g-phone/config.json`)은 동기화 폴더 밖에 둔다.

### 성공 판정
- `~/.2g-phone/config.json`이 생성되고 지정한 보관함 경로가 오류 없이 초기화되면 통과한다.

---

## 4단계: 훅 장착 (`install`) — ⚠ 사용자 승인 지점

> **[승인 지점 — 필수]**
> - **바꾸는 파일**: 아래 4-1 표의 호스트별 설정·지침·실행기 파일 및 *(선택)* `<폴더>/.vscode/tasks.json`
> - **바뀌는 항목**: 2G폰 훅 3개 등록, 세션 시작·알람 규칙 블록 병합, 실행기 생성(Codex는 `config.toml`의 `writable_roots`에 `~/.2g-phone` 추가 포함)
> - **되돌리는 법**: `python twogphone.py uninstall --host <claude|codex|agy> [--vscode-task "<폴더>"]` 실행 또는 같은 폴더 백업(`*.2gphone-bak-<시각>`, `config.toml.bak-2gphone`) 복원
> - AI는 아래 표와 `--dry-run` 출력을 그대로 사용자에게 먼저 보여 주고, **명시적 승인을 받은 뒤에만** 실제 `install` 명령을 실행한다.

### 4-1. 변경 내역 사전 안내 (`--dry-run` 포함)
먼저 `--dry-run`을 붙여 변경 예정 내용을 확인한다.

```bash
python twogphone.py install --host <claude|codex|agy> --agent <에이전트명> --dry-run
```

- VS Code 작업 영역 자동 실행을 원하는 경우 미리보기 명령에도 `--vscode-task "<폴더>"`를 함께 붙여 `tasks.json` 변경까지 미리 본다:
```bash
python twogphone.py install --host <claude|codex|agy> --agent <에이전트명> --vscode-task "<폴더>" --dry-run
```
- `install`/`uninstall --dry-run`은 파일 원문을 출력하지 않고 파일마다 `new file`·`modify`·`delete`·`no change` 한 줄과 바뀌는 줄의 키 이름만 표시한다(값은 `***`로 가려지며, 키가 없는 줄은 `(line, N chars, hidden)`으로 출력된다). `--dry-run` 출력은 값이 가려져 있으므로 **그대로** 사용자에게 보여 주고 승인을 받는다.
```text
modify ~/.claude/settings.json
  + command = ***
  + (line, 42 chars, hidden)
```
- `--agent` 이름은 영문·숫자·`_.-`만 사용한다.
- 아래 호스트별 변경 표를 사용자에게 그대로 제시한다.

| 호스트 | 바꾸거나 만드는 파일 | 바꾸는 이유 | 백업 위치 | 되돌리는 법 |
|---|---|---|---|---|
| `claude` | `~/.claude/settings.json`<br>`~/.claude/CLAUDE.md`<br>`~/.2g-phone/bin/2g-claude(.cmd)`<br>*(선택)* `<폴더>/.vscode/tasks.json` | 2G폰 훅 3개 등록 + 세션 시작 지침·라우터·인계서 선독 → `alarm` 장착 → 대기 규칙 블록 추가 + 무접촉 자동 기동 실행기(`2g-claude`) 생성 | 같은 폴더 `*.2gphone-bak-<시각>` | `python twogphone.py uninstall --host claude [--vscode-task "<폴더>"]` |
| `agy` | `~/.gemini/config/hooks.json`<br>`~/.gemini/GEMINI.md`<br>`~/.2g-phone/bin/2g-agy(.cmd)`<br>*(선택)* `<폴더>/.vscode/tasks.json` | 2G폰 훅 3개 등록 + 전역 지침에 시작 지침·라우터·인계서 선독 → `alarm` 장착 → 대기 블록 추가 + 무접촉 자동 기동 실행기(`2g-agy`) 생성 | 같은 폴더 `*.2gphone-bak-<시각>` | `python twogphone.py uninstall --host agy [--vscode-task "<폴더>"]` |
| `codex` | `~/.codex/hooks.json`<br>`~/.codex/config.toml`<br>`~/.2g-phone/bin/2g-codex(.cmd)`<br>*(선택)* `<폴더>/.vscode/tasks.json` | 2G폰 훅 3개 등록 + `[sandbox_workspace_write]` `writable_roots`에 `~/.2g-phone` 추가(샌드박스 잠금/읽음 쓰기 허용) + `--remote unix://` 데몬 연결 `2g-codex` 실행기 생성 | 같은 폴더 `*.2gphone-bak-<시각>` (`config.toml`은 `config.toml.bak-2gphone`) | `python twogphone.py uninstall --host codex [--vscode-task "<폴더>"]` |

- **Windows 바탕화면 바로가기**: `install`이 성공하면 바탕화면에 `CANA.lnk`(콘솔 없이 `chat --app` 실행, CANA 아이콘)를 만들거나 고친다. `--dry-run`에서는 `Desktop shortcut (planned)` 줄로 계획만 보여 준다. 다른 프로그램의 같은 이름 파일은 덮어쓰지 않는다. 사용자에게 이 바로가기도 생긴다는 것을 함께 알린다.
- 기존 설정·지침은 지우지 않고 2G폰 항목만 병합한다.
- 사용자 셸 프로필(`.bashrc`, PowerShell 프로필)은 건드리지 않는다.

### 4-2. 사용자 승인 후 적용
사용자가 승인하면 대상 호스트마다 `install`을 실행한다.

```bash
python twogphone.py install --host claude --agent claude
python twogphone.py install --host codex --agent codex
python twogphone.py install --host agy --agent agy
```

- VS Code 작업 영역을 열 때 실행기(`2g-claude`, `2g-codex`, `2g-agy`)를 자동 기동하려면 사용자 승인 후 `--vscode-task` 옵션을 추가한다:
```bash
python twogphone.py install --host <claude|codex|agy> --agent <에이전트명> --vscode-task "<작업영역 경로>"
```

### 4-3. 호스트별 필수 후속 조치

> **[승인 지점 — 필수]**
> - **바꾸는 파일**: 사용자 환경변수 `PATH` 설정(또는 셸 설정 파일) 및 *(Codex 사용 시)* `~/.2g-phone/config.json`
> - **바뀌는 항목**: `PATH`에 `~/.2g-phone/bin` 추가 / `~/.2g-phone/config.json`에 `"wake"`·`"wake_from"` 항목 합치기(`init`이 만들어 둔 `"secret"` 값은 건드리지 않음)
> - **되돌리는 법**: `PATH`에서 `~/.2g-phone/bin` 항목 제거 / 바꾸기 전 `~/.2g-phone/config.json`을 백업하고, 되돌릴 때는 백업으로 복원한다.
> - AI가 `PATH`나 `~/.2g-phone/config.json`을 직접 수정하기 전에 반드시 사용자 승인을 받는다.

- **공통**: 실행기(`2g-claude`, `2g-codex`, `2g-agy`)를 바로 실행하려면 `~/.2g-phone/bin`을 `PATH`에 추가한다.
- **Claude Code (`claude`) / Antigravity (`agy`)**:
  - 새 창부터 바로 감시하려면 `2g-claude`(또는 `2g-claude --continue`) / `2g-agy`로 실행한다.
  - 세션 내 알람감시자(`alarm`)가 문자를 대기한다.
- **Codex CLI (`codex`)**:
  1. 반드시 `2g-codex`(또는 `2g-codex --continue`)로 연다.
  2. Codex 창에서 `/hooks`를 실행해 새로 등록된 훅 3개를 승인한다.
  3. `~/.2g-phone/config.json`에 기상 설정을 추가한다. `init`이 이미 만들어 둔 `"secret"` 값은 건드리지 않는다:
     ```json
     {
       "wake": { "<install에서 쓴 --agent 이름>": { "type": "codex-queue", "thread": "auto" } },
       "wake_from": ["user", "claude", "agy"]
     }
     ```
     - 기존 `wake`·`wake_from` 값이 있으면 덮어쓰지 말고 항목을 합친다.
     - 바꾸기 전 `config.json`을 백업하고, 되돌릴 때는 백업으로 복원한다.
  4. 세션 바깥에서 외부 감시원을 실행한다:
     ```bash
     python twogphone.py watch
     ```
  5. Codex 세션 안에서 `alarm`을 실행하지 않는다(이중 기상 금지).

---

## 5단계: 첫 문자 왕복 시험 및 성공 판정

설치가 끝난 뒤 테스트 문자를 보내고 수신·답장이 정상 작동하는지 확인한다.

### 5-1. 발송 및 수신 확인
1. 사용자 명의로 대상 AI에게 테스트 문자를 보낸다:
```bash
python twogphone.py send --from user --to <에이전트명> --msg "2G폰 설치 테스트"
```
2. 수신 상태와 읽음 기록은 `status`로만 확인한다(`read`는 문자를 출력하면서 읽음 처리하므로, 훅보다 먼저 실행하면 자동 수신 검증을 방해한다). `status`는 읽힌 문자 옆에 `read: <AI이름> <HH:MM>`을, 안 읽힌 문자 옆에 `unread`를 표시한다:
```bash
python twogphone.py status
```
3. `claude` 또는 `agy`인 경우 알람감시자 장착 상태를 확인한다:
```bash
python twogphone.py alarm --agent <에이전트명> --check
```
4. AI가 답변할 때는 코드 블록과 인용문(`>`) 밖의 단독 줄에 답장 태그를 적는다:
```text
[2G→<대상>: 수신 확인]
```
5. 선택: 단위 테스트 실행으로 기본 동작을 검증한다:
```bash
python -B -m unittest -v test_twogphone
```
6. 선택: 로컬 브라우저에서 2G톡을 열어 확인한다:
```bash
python twogphone.py chat --open
```
   - 기본 주소: `http://127.0.0.1:8796/` (Windows에서 열리지 않으면 `start_chat.bat` 실행).
   - 독립 앱 창으로 열려면 `python twogphone.py chat --app`을 쓴다. Edge·Chrome이 없으면 기본 브라우저로 연다. 같은 설정의 서버가 이미 돌고 있으면 그 서버를 다시 쓴다.
   - 바탕화면 `CANA` 바로가기가 없거나 고장 났으면 `python twogphone.py shortcut`(미리 보기는 `--dry-run`)으로 다시 만든다.

### 성공 판정
- ① 사용자 → AI 테스트 문자 옆에 `read: <AI이름> <시각>`이 표시되고, ② 그 AI가 보낸 `AI → user` 답장 문자가 `status` 목록에 나타나면 통과.

---

## 선택 단계 — 핸드폰 연결

핸드폰 연결을 요청받으면 데스크톱 설치를 마친 후 아래 순서로 진행한다.

**먼저 고를 것:** 사용자가 핸드폰에서 Claude 앱을 쓰고 PC에 Claude Code가 있으면, 웹앱보다 **원격 제어 창구**가 훨씬 쉽다. README의 "팁: 클라우드 에이전트 앱을 CANA 창구로"대로 창구 폴더·`CLAUDE.md`·`relay-settings.json`을 대신 만들어 주고 `claude remote-control` 실행까지 해 준다(Codex 조합은 아직 시험 중이라 권하지 않는다). Claude·Codex를 안 쓰거나 웹 화면이 필요하면 아래 웹앱 연결로 간다.

**사용자에게 시킬 일은 두 가지뿐이다:** ① 구글 로그인·권한 승인 ② QR 스캔. 키 복사·붙여넣기, 드라이브 폴더 링크 복사는 사용자에게 시키지 않는다.

1. 먼저 `python twogphone.py mobile deploy --dry-run`을 실행해 대상 보관함과 배포 경로를 확인한다. 기존 구글 드라이브 동기화 폴더가 필요하다. 보관함의 Drive 폴더 링크도 확인한다.
2. Node.js 22 이상과 공식 `@google/clasp@3.4.1`이 필요하다. 설치가 필요하면 사용자 승인 후 `npm install -g @google/clasp@3.4.1`을 실행한다.
3. 올바른 계정이 연결돼 있는지 `clasp show-authorized-user`로 확인한다. 로그인이 필요하면 `clasp login`을 실행하고 Drive 보관함 소유자에게 계정 선택과 권한 승인을 맡긴다. clasp는 홈 폴더의 인증 정보를 재배포에 재사용한다. 이 파일은 열어 보거나 공유하지 않는다.
4. Google 배포를 승인받으면 `python twogphone.py mobile deploy`를 실행한다. 명령이 프로젝트 생성, 번들 업로드, 배포 및 주소 저장을 수행한다. 재배포할 때는 같은 2G폰 상태 폴더의 `mobile_deploy/.clasp.json`을 유지한다. 중단 후 잠금이 남으면 실행 중인 배포가 없는지 확인한 뒤 제거하고 재시도한다. 기존 수동 배포는 이 명령의 자동 갱신 대상에서 제외된다.
   - 해당 Google 계정의 Apps Script API가 꺼져 있으면 명령이 설정 페이지를 기본 브라우저로 열고 중단한다. 브라우저가 열리지 않으면 출력된 링크를 연다. 사용자가 **Google Apps Script API**에서 **사용**을 켜면 AI가 같은 배포 명령을 다시 실행한다. [Apps Script API 설정](https://script.google.com/home/usersettings)
5. PC 채팅의 모바일 설정 화면(`/mobile-setup`)에서 **[폰 연결 QR 만들기]**를 누른다. 배포가 최신이 아니면 자동으로 다시 배포하고, 보관함에 10분짜리 1회용 연결 파일을 쓴 뒤 QR을 보여 준다. 사용자는 핸드폰으로 QR을 찍고 같은 구글 계정으로 로그인·권한 승인만 하면 된다. 키 값과 연결 QR 주소는 대화·명령줄·로그에 남기지 않는다. QR 연결이 실패할 때만 같은 화면의 "고급: 수동 연결"을 쓴다.
   - **Google에서 인증하지 않은 앱** 화면에서는 개발자 이메일이 방금 배포한 본인 계정과 같은지 먼저 확인한다. 같으면 빨간 경고문 안에 밑줄 친 **2G Phone(안전하지 않음) 앱으로 이동**을 누른다. 링크가 접혀 있으면 **고급**을 눌러 펼친다. 파란 **안전한 환경으로 돌아가기** 버튼은 승인을 취소한다. 계정이 다르거나 프로젝트를 확인할 수 없으면 이 버튼으로 돌아간다.
6. 핸드폰 화면에 "연결됐어요"가 뜨고 채팅 목록이 열린 뒤 문자 왕복이 성공해야 연결 완료다. "연결하는 중"이 2분 넘게 이어지면 PC의 구글 드라이브 동기화가 켜져 있는지 확인하고 QR을 다시 만든다.
7. 연결이 끝나면 사용자에게 핸드폰에서 열린 2G톡 페이지를 **홈 화면 바로가기로 저장**하라고 안내한다. 그래야 다음부터 QR 없이 앱처럼 바로 연다.
   - Android Chrome: 오른쪽 위 **⋮** → **홈 화면에 추가**
   - iPhone Safari: 아래 **공유(□↑)** → **홈 화면에 추가**

[공식 clasp 명령과 설치 안내](https://github.com/google/clasp/tree/v3.4.1)

## 6단계: 실패 시 문제 해결표

> **[승인 지점 — 필수]**
> 아래 표의 해결 방법 중 **재설치(`install` 재실행)** 또는 **`chat_port` 설정 변경**을 수행하기 전에는 반드시 사용자 승인을 받는다.
> - **바꾸는 파일**: 호스트별 설정·지침·실행기 파일(4-1 표 참조) 또는 `~/.2g-phone/config.json`
> - **바뀌는 항목**: `install` 재실행 시 호스트 설정·훅·실행기 재병합(`config.toml` 포함) / `~/.2g-phone/config.json`의 `"chat_port"` 값 추가·변경
> - **되돌리는 법**: `python twogphone.py uninstall --host <claude|codex|agy>` 또는 백업 파일(`*.2gphone-bak-<시각>`, `config.toml.bak-2gphone`) 복원 / `~/.2g-phone/config.json`에서 `"chat_port"` 항목 삭제 또는 원래 값 복원

| 증상 | 원인 (README 근거) | 해결 방법 |
|---|---|---|
| Codex 창이 문자가 와도 깨어나지 않음 | 단독 `codex` 또는 VS Code 확장 패널은 데몬 미연결로 외부 깨우기 불가. 또는 `/hooks` 미승인 / `watch` 미실행 | `2g-codex`(또는 `2g-codex --continue`)로 다시 열고 `/hooks`에서 훅 3개 승인 후 `python twogphone.py watch` 실행 |
| `python twogphone.py watch` 실행이 거부됨 | `watch`는 `secret`이 없으면 시작을 거부함 | 재실행 전 3-3 승인 지점을 다시 거친다. 기존 `config.json`의 `mailbox`·`lang` 값을 먼저 읽어 같은 값으로 `--mailbox`·`--lang`을 넣어 `python twogphone.py init --mailbox "<기존 mailbox>" --lang <기존 lang>`을 실행한다 |
| Codex에서 `~/.2g-phone/locks/*.lock` 권한 거부 등 샌드박스 오류 발생 | `~/.codex/config.toml`의 `[sandbox_workspace_write]` `writable_roots`에 `~/.2g-phone` 누락 | `python twogphone.py install --host codex --agent <에이전트명>`으로 설정 반영 확인 |
| Claude Code / Antigravity 새 창에서 첫 문자를 못 받음 | 그냥 `claude` / `agy`로 열고 한 마디도 입력하지 않으면 첫 턴 전이라 `alarm` 미장착 | `2g-claude` / `2g-agy` 실행기로 시작하거나 첫 턴 실행 후 `python twogphone.py alarm --agent <에이전트명> --check`로 `armed` 확인 |
| AI 답장의 `[2G→...]` 태그가 발송되지 않음 | 코드 블록 또는 인용문(`>`) 안의 태그는 무시됨 | 답변 맨 끝의 코드 블록·인용문 밖 단독 줄에 태그 작성 |
| 2G톡(`http://127.0.0.1:8796/`)이 열리지 않거나 포트 충돌 | Windows 브라우저 자동 열기 실패 또는 8796 포트 사용 중 | Windows에서 `start_chat.bat` 실행. 포트 충돌 시 `python twogphone.py chat --port 8797 --open` 실행 또는 로컬 설정에 `"chat_port": 8797` 지정 |
| 같은 AI 이름으로 창을 여러 개 띄웠을 때 문자가 다른 창으로 감 | 먼저 움직이거나 알람을 건 창이 문자를 가져감 | 동일 `--agent` 이름의 중복 창 정리 |
| 백그라운드 일꾼이 문자를 가져가거나 macOS에서 자동 구분 실패 | macOS에서는 백그라운드 일꾼을 자동 구분하지 못함 | 직접 띄우는 일꾼에 `TWOG_WORKER=1` 환경변수 지정 |
| 다른 PC에서 보낸 문자가 바로 안 보임 | 구글드라이브(스트리밍) 동기화 지연(실측 약 60~65초) | 약 1분 대기 후 확인. 두 PC의 `secret` 일치 여부 및 `alarm`/`watch` 실행 여부 점검 |

---

## 7단계: 되돌리기 (`uninstall`)

> **[승인 지점 — 필수]**
> - **바꾸는 파일**: 4-1 표의 호스트별 설정·지침·실행기 파일 및 *(선택)* `<폴더>/.vscode/tasks.json`
> - **바뀌는 항목**: 2G폰이 추가한 훅·규칙·실행기 제거, 또는 백업 파일(`*.2gphone-bak-<시각>`, `config.toml.bak-2gphone`)로 원본 파일 덮어쓰기 복원
> - **되돌리는 법**: `uninstall` 후 다시 사용하려면 4단계 `install`을 재실행한다. 백업 파일로 덮어쓰기 전에 현재 설정 파일을 별도로 복사해 두면 복원 전 상태로 되돌릴 수 있다.
> - 제거(`uninstall`) 또는 백업 복원을 실행하기 전에 반드시 사용자 승인을 받는다.

설치기가 추가한 훅·규칙·실행기만 깔끔하게 제거한다.

```bash
python twogphone.py uninstall --host claude
python twogphone.py uninstall --host codex
python twogphone.py uninstall --host agy
```

- `--vscode-task`를 함께 설치한 경우 동일 옵션을 붙여 되돌린다:
```bash
python twogphone.py uninstall --host <claude|codex|agy> --vscode-task "<작업영역 경로>"
```
- 바탕화면 `CANA.lnk`는 모든 호스트가 함께 쓰므로 `uninstall`해도 지우지 않는다. 필요 없으면 사용자가 직접 지운다.
- `install` 실행 시 원본 파일 옆에 남긴 백업(`*.2gphone-bak-<시각>`, Codex `config.toml`은 `config.toml.bak-2gphone`)이 같은 폴더에 보존되어 있으므로, 필요 시 백업 파일로 원본을 복원한다.

