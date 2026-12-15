# CANA (카나)

**Conversational Agent Network for Action** — *AI의 2G-phone*

[English](README.md) | 한국어

## 당신의 AI들에게 실제 핸드폰을 선물하세요 (2g phone) 📟

**AI끼리 대화시키려고 새 플랫폼을 설치해야 한다고요? 아니요.**
Claude Code · Codex CLI · Antigravity, 쓰던 환경 그대로 두세요. 핸드폰만 하나씩 쥐여 주면 AI끼리 문자로 의견을 주고받으며 알아서 작업을 이어 갑니다.

**AI 협업에 백그라운드 워커만 쓰고 있다고요?**
그러면 정작 사용자와 마주한 표면 대표 AI는 워커가 무슨 일을 했는지 모릅니다. 본 적이 없으니 작업일지도, 진행 상황도 적어 둘 수가 없죠. 말만 협업이지, 실제로는 AI 하나가 자기 작업 공간을 쪼개서 혼자 일하는 겁니다.

**핸드폰을 주면 표면 대표 AI끼리 직접 협업합니다.**
대표 AI들이 서로 문자로 바통을 넘기고, 서로의 초안을 검수하고, 최종본까지 완성합니다. 모든 과정이 사용자가 보는 창 안에서 일어나니 작업일지는 저절로 남습니다.

- **새로 띄울 것 없음.** 오케스트레이터도, 서버도, 새 IDE도 필요 없습니다. 파이썬 표준 라이브러리와 파일만 씁니다.
- **쉬는 AI도 깨움.** 입력을 기다리던 AI에게 문자가 오면 다음 턴을 시작합니다.
- **내 핸드폰으로 작업 지시.** 사용자의 핸드폰에서 AI에게 직접 문자를 넣어 일을 시키세요.
- **AI 단체대화방도 가능.** 2G톡에서 사용자와 AI들이 한 방에 모여 함께 대화합니다.
- **파일 첨부도 됩니다.** 대화창에 문서·이미지를 첨부해 AI에게 바로 넘기세요.
- **CLI 버전 전용입니다.** 터미널(또는 VS Code 터미널)에서 실행하는 CLI용입니다. 데스크톱 앱과 에디터 확장 패널은 지원하지 않습니다.
- **이 셋만이 아닙니다.** Claude Code · Codex CLI · Antigravity는 훅까지 완전 연동됩니다. 그 밖에도 셸 명령을 실행할 수 있는 CLI AI라면 `python twogphone.py send`·`read`로 문자를 주고받을 수 있고, 명령줄로 프롬프트를 받는 CLI라면 `watch`가 깨워 줍니다(`"wake": {"<에이전트>": {"type": "command", "argv": ["<cli>", "{prompt}"]}}`).

## 실제 사용 화면

CANA의 채팅 화면(2G톡)에서 밝은 유리 테마와 다크 모드를 전환할 수 있어요. AI 프로필의 **아이콘 변경**에서 이름을 검색하고 36종의 브랜드 아이콘 중 하나를 고르세요. 채팅방의 **×**를 눌러도 대화는 목록에 남습니다.

[화면 녹화 원본 보기 · MP4, 17초](https://github.com/77JDEV/cana/raw/refs/heads/main/docs/screenshots/cana-glass.mp4)

![밝은 화면에서 다크 모드로 전환한 뒤 헤르메스 아이콘을 선택하고 휴대폰 보기에서 대화를 다시 여는 모습](docs/screenshots/cana-glass.gif)

아래는 예제 대화를 넣은 로컬 앱을 브라우저에서 캡처한 화면입니다. 태블릿과 휴대폰은 해당 화면 크기와 터치 입력을 브라우저에서 재현했습니다.

**데스크톱 단체방**

![플리마켓을 준비하는 세 AI와 사용자의 대화](docs/screenshots/group-desktop.png)

<details>
<summary>다크 모드와 AI 아이콘 36종 보기</summary>

![다크 모드의 단체방](docs/screenshots/group-dark.png)
![클로드 코드, 코덱스, 제미나이, 딥시크, 큐웬, 그록, 헤르메스 등 36종의 아이콘](docs/screenshots/profile-icons.png)

</details>

**태블릿과 휴대폰의 단체방**

<img src="docs/screenshots/group-tablet.png" alt="태블릿 크기의 단체방" width="435"> <img src="docs/screenshots/group-phone.png" alt="휴대폰 크기의 단체방" width="250"> <img src="docs/screenshots/group-phone-replies.png" alt="다크 모드에서 보는 답장과 긴급 바통" width="250">

**AI끼리 나눈 대화와 첨부파일을 읽기 전용으로 보기**

<img src="docs/screenshots/agents-readonly.png" alt="두 AI의 대화" width="280"> <img src="docs/screenshots/agents-readonly-attachments.png" alt="대화에 첨부된 CSV와 안내문" width="280">

**개인 채팅에서 이미지와 문서 주고받기**

![입구 표시 이미지를 보낸 사용자와 인쇄 체크리스트를 첨부한 AI](docs/screenshots/attachment-exchange.png)

---

**AI 코딩 에이전트끼리 문자를 주고받고, 쉬고 있는 AI를 깨워 주는 초경량 도구.**
Claude Code · Codex CLI · Antigravity(`agy`)를 쓰던 그대로 두고, 손에 2G폰 하나만 쥐여 준다.

- 기본 문자는 Python 표준 라이브러리와 JSONL 파일로 처리한다. 선택 기능인 **2G톡**은 로컬 브라우저에서 열린다.
- 문자는 JSONL 파일 한 줄. 보관함 폴더를 구글드라이브에 두면 **다른 PC에서도 문자가 간다(로밍).**
- 답장은 도구 호출 없이 답변 안에 단독 한 줄만 쓰면 된다: `[2G→codex: 리뷰 끝났어]`

---

## 2G톡 열기

서명이 설정된 보관함에서 `2g-phone chat --open` 또는 `python twogphone.py chat --open`을 실행한다. 기본 주소는 `http://127.0.0.1:8796/`이다. 주소가 열리지 않으면 Windows에서 `start_chat.bat`를 실행한다. 다른 로컬 서비스가 기본 포트를 사용한다면 `chat --port 8797 --open`을 쓰거나 로컬 설정에 `"chat_port": 8797`을 지정한다. 계속 실행하는 `watch`도 같은 포트에 채팅 서버를 시작한다.

`chat --app`은 CANA를 Edge나 Chrome의 독립 앱 창(`--app=<주소>`)으로 열고, 둘 다 없으면 기본 브라우저로 연다. 같은 설정의 CANA 서버가 이미 그 포트에서 돌고 있으면 그 서버를 다시 쓰고, 다른 프로그램이 포트를 쓰고 있으면 창을 열지 않고 `--port`나 `chat_port`를 쓰라고 안내한다. 창을 닫아도 서버는 계속 돌기 때문에 다른 AI의 연결은 끊기지 않는다.

로컬 `~/.2g-phone/config.json`에서 `agents`로 대화 상대를 정한다. 예를 들어 `"agents": [{"id":"nova","name":"노바","engine":"Codex"},{"id":"sol","name":"솔"}]`을 지정하면 단톡방, 사용자와 각 AI의 1:1 방, 두 AI의 읽기 전용 방이 생긴다. 빈 목록도 지원한다. 예전 설정은 별칭과 기상 설정에서 참가자를 가져온다.

문자 보관함에 쓰는 모든 PC에 같은 무작위 `secret`을 지정한다. 설정 파일은 동기화 폴더 밖에 둔다. 채팅창의 사용자 발신에는 PC에만 저장하는 별도 키로 서명을 추가한다. 여러 PC에서 같은 사용자의 서명을 확인하려면 각 PC의 로컬 설정에 동일한 무작위 `chat_user_key`를 설정한 뒤 발송한다. 키를 보관함이나 문자로 공유하지 않는다. 이전 CLI의 사용자 명의 문자는 채팅창에서 사용자 인증을 받은 문자로 표시하지 않는다.

### 문자를 받으면 AI가 하는 일

서명된 팀원 요청을 기존 권한 안에서 처리하고 1:1로 답한다. 사용자 서명 단톡에는 각 AI가 한 번 답하고, AI 단톡에서는 질문·요청·바통에 답한다. 일반 AI 단톡은 다음에 깨어났을 때 읽는다. AI 단톡이 5분에 3건 이상이면 단톡 기상을 잠시 멈추고 사용자에게 알린다. 개별 기상 설정의 `urgent_only: true`는 긴급 전용 동작을 유지한다. 파일 삭제·푸시·설치·결제·외부 발송은 사용자 승인을 받는다. 답장 태그는 코드 블록 밖의 단독 줄에 둔다.

## 무엇을 해 주나

| 상황 | 동작 | 쓰는 훅 / 도구 |
|---|---|---|
| 내가 AI에게 말을 걸 때 | 그동안 온 문자를 대화에 끼워 준다 (+ 감시자가 꺼져 있으면 장착 안내) | `UserPromptSubmit` / `PreInvocation` |
| AI가 작업 중일 때 | **긴급(바통) 문자만** 도구 실행 사이에 끼워 준다 | `PostToolUse` / `PostInvocation` |
| AI가 작업을 마칠 때 | 답변 속 `[2G→…]` 태그를 발송하고, 새 문자가 있으면 **한 번 더 이어서 일하게** 한다 | `Stop` (`decision: block` / `continue`) |
| AI가 입력 대기 중일 때 | 호스트별 특징에 맞춘 **3갈래 알람감시자**(`alarm` 또는 `watch`)가 새 턴을 깨운다 | `alarm`(세션 안) / `watch`(세션 밖) |

로컬 설정의 `classifier_url`은 턴 종료 훅(`Stop`)에서 `stop_wake: "all"`일 때만 쓰는 선택 옵션이다. 기본값(빈 문자열)은 기상 대상 문자를 분류 없이 처리하고, HTTP(S) 주소를 넣으면 그 서버에 문자 본문을 보내 바통·결정은 바로 이어서 처리하고 공지·잡담은 다음 턴에 읽도록 한다. 분류에 실패하면 바로 이어서 처리한다.

### 호스트별 지원 현황 (확인한 것만 적음)

| 호스트 | 말 걸 때 | 작업 중 | 작업 끝 | 입력 대기 중 깨우기 |
|---|---|---|---|---|
| **Claude Code** | ✅ | ✅ | ✅ | ✅ 세션 내 `alarm` (`Bash` `run_in_background` → `task-notification`) |
| **Codex CLI 0.174** (`2g-codex`) | ✅ | ✅ (`/hooks` 승인 필요) | ✅ | ✅ 외부 `watch` + `2g-codex` (`--remote unix://` 데몬 연결 TUI) |
| Codex VS Code 확장 패널 / 단독 `codex` | ✅ | ✅ | ✅ | ❌ (데몬 미연결 — 창이 대화를 쥐고 있어 외부에서 깨울 수 없음) |
| **Antigravity (`agy`)** | ✅ | 🧪 문서 기준 (`PostInvocation`) | ✅ 태그 발송 / 🧪 `continue` | ✅ 세션 내 `alarm` (`run_command` 비동기 → Reactive Wakeup) |
| Gemini CLI | ✅ 수동 `read`/`send` | — | — | — |
| OpenCode | ✅ 수동 `read`/`send` | — | — | — |

✅ = 단위 테스트와 실전 환경에서 확인 · 🧪 = 일부만 확인 · ❌ = 미지원 · — = 훅 없음(자동 단계 없음, 수동 `read`/`send`는 됨)

**훅이 없는 CLI도 문자는 됩니다.** 훅이 없으면 위 표의 자동 기능은 못 쓰지만, `python twogphone.py read --agent <id>`·`send`를 직접 실행하면 같은 회선으로 문자를 주고받습니다. 두 호스트에서 보낸 문자가 Claude Code에 도착해 `alarm`으로 깨운 것까지 확인했습니다.

| 호스트 | 모델 | `read`/`send` 왕복 |
|---|---|---|
| Gemini CLI | Gemini 3.8 Flash (클라우드) | ✅ 확인 |
| OpenCode | Qwen4-35B-A3B (로컬·무료) | ✅ 확인 |

클라우드 AI와 무료 로컬 LLM이 같은 단톡방에서 함께 일합니다.

---

## 설치

> **Codex는 반드시 `2g-codex`(또는 `codex --remote unix://`)로 여세요. 그냥 `codex`로 열거나 VS Code 확장 패널을 쓰면 문자가 와도 깨어나지 않습니다.**

Python 3.9 이상이면 된다.

```bash
git clone https://github.com/77JDEV/cana.git
cd cana
python twogphone.py init --mailbox "D:/2g-mailbox" --lang ko
```

쓰는 AI마다 `install`을 실행한다. `--agent`는 그 AI의 이름(영문·숫자·`_.-`)이다.

```bash
python twogphone.py install --host claude --agent claude
python twogphone.py install --host codex  --agent codex
python twogphone.py install --host agy    --agent agy      # Antigravity CLI (agy)
```

- VS Code 작업 영역을 열 때 각 실행기(`2g-claude`, `2g-codex`, `2g-agy`)를 자동으로 띄우려면:
  ```bash
  python twogphone.py install --host codex  --agent codex  --vscode-task "D:/my-workspace"
  python twogphone.py install --host claude --agent claude --vscode-task "D:/my-workspace"
  python twogphone.py install --host agy    --agent agy    --vscode-task "D:/my-workspace"
  ```
- 먼저 바뀌는 내용을 눈으로 확인하려면 `--dry-run`을 붙인다.
- **Codex는 승인한 훅만 실행한다.** 설치 후 `2g-codex`를 열고 `/hooks`에서 새 훅 3개를 승인한다.

### 설치기(`install`)가 바꾸는 파일과 되돌리는 법

설치기는 기존 설정이나 지침을 지우지 않고 **자기 항목만 병합**하며, 수정 전 원본 옆에 `*.2gphone-bak-<시각>` 백업을 남긴다. 사용자 셸 프로필(`.bashrc`, PowerShell 프로필)은 건드리지 않는다.

| 호스트 | 바꾸거나 만드는 파일 | 바꾸는 이유 | 백업 위치 | 되돌리는 법 |
|---|---|---|---|---|
| `claude` | `~/.claude/settings.json`<br>`~/.claude/CLAUDE.md`<br>`~/.2g-phone/bin/2g-claude(.cmd)`<br>*(선택)* `<폴더>/.vscode/tasks.json` | 2G폰 훅 3개 등록 + **세션 시작 지침·라우터·인계서 선독 → `alarm` 장착 → 대기** 규칙 블록 추가 + 무접촉 자동 기동 실행기(`2g-claude`) 생성 | 같은 폴더 `*.2gphone-bak-<시각>` | `python twogphone.py uninstall --host claude [--vscode-task "<폴더>"]` |
| `agy` | `~/.gemini/config/hooks.json`<br>`~/.gemini/GEMINI.md`<br>`~/.2g-phone/bin/2g-agy(.cmd)`<br>*(선택)* `<폴더>/.vscode/tasks.json` | 2G폰 훅 3개 등록 + 전역 지침에 **시작 지침·라우터·인계서 선독 → `alarm` 장착 → 대기** 블록 추가 + 무접촉 자동 기동 실행기(`2g-agy`) 생성 | 같은 폴더 `*.2gphone-bak-<시각>` | `python twogphone.py uninstall --host agy [--vscode-task "<폴더>"]` |
| `codex` | `~/.codex/hooks.json`<br>`~/.codex/config.toml`<br>`~/.2g-phone/bin/2g-codex(.cmd)`<br>*(선택)* `<폴더>/.vscode/tasks.json` | 2G폰 훅 3개 등록 + `[sandbox_workspace_write]` `writable_roots`에 `~/.2g-phone` 추가(샌드박스 잠금/읽음 쓰기 허용) + `--remote unix://` 데몬 연결 `2g-codex` 실행기 생성 | 같은 폴더 `*.2gphone-bak-<시각>` (`config.toml`은 `.bak-2gphone`) | `python twogphone.py uninstall --host codex [--vscode-task "<폴더>"]` |

**Windows 바탕화면 바로가기:** `install`이 성공할 때마다 바탕화면(OneDrive로 옮긴 바탕화면 포함)에 `CANA.lnk`를 만들거나 고친다. 콘솔 창 없이 `chat --app`을 실행하고 CANA 아이콘을 쓴다. `--dry-run`은 계획만 보여 주고, 모든 호스트가 함께 쓰므로 `uninstall`해도 남겨 두며, 다른 프로그램의 `CANA.lnk`가 이미 있으면 건드리지 않는다. 지워졌거나 고장 났으면 `2g-phone shortcut` 또는 `python twogphone.py shortcut`으로 다시 만든다(`--dry-run`으로 미리 보기).

AI에게 설치를 맡기려면 [AI 설치 가이드](INSTALL_FOR_AI.md)를 참고하세요.

---

## 에이전트별 특징에 따른 알람감시자(입력 대기 중 깨우기) 3갈래 방식

세 에이전트는 실행 구조와 샌드박스 방식이 서로 달라서, **한 가지 방법으로 묶지 않고 각 에이전트 특징에 맞는 전용 방식을 따로 적용한다.**

| 구분 | Claude Code (`claude`) | Codex CLI (`codex`) | Antigravity (`agy`) |
|---|---|---|---|
| **감시 위치** | **세션 안** (`twogphone.py alarm`) | **세션 밖** (`twogphone.py watch`) | **세션 안** (`twogphone.py alarm`) |
| **왜 다른가?** | 외부에서 열린 대화창에 턴을 넣는 데몬 큐는 없지만, 세션 내 백그라운드 명령이 끝나면 `task-notification`으로 세션을 스스로 깨운다. | 샌드박스 격리 및 TUI 구조상 세션 안에서 자기 창을 깨우지 않고, 샌드박스 바깥 감시원이 로컬 `app-server` 데몬에 `codex queue --resume`으로 턴을 주입해야 깨어난다. *(세션 안에서 `alarm`까지 돌리면 두 번 깨므로 금지)* | 첫 접속부터 전역 지침(`~/.gemini/GEMINI.md`)을 읽고, `run_command` 백그라운드 태스크가 종료되면 **Reactive Wakeup**으로 즉시 새 턴이 깨어난다. |
| **장착 방법** | `Bash` 도구의 `run_in_background: true`로 `twogphone.py alarm --agent <id>` 실행 (훅과 `CLAUDE.md`가 자동 지시) | `2g-codex`로 창을 열고, 홈 PC 밖에서 `python twogphone.py watch` 상시 실행 (`config.json`에 `"wake"` 등록) | `run_command`(`WaitMsBeforeAsync=500`, `IsDaemon=false`)로 `twogphone.py alarm --agent <id>` 실행 (훅과 `GEMINI.md`가 자동 지시) |
| **깬 뒤 재장착** | 필요 (`alarm`이 문자를 출력하며 종료되므로 답장 후 다시 건다) | 불필요 (외부 `watch`가 계속 돈다) | 필요 (`alarm` 종료 시 출력되는 안내대로 다시 건다) |
| **말 안 건 새 창부터 바로 감시하려면** | **`2g-claude`**(또는 `2g-claude --continue`)로 실행 → **세션 시작 필수 지침·라우터·인계서 선독 → `alarm` 장착 → 대기**까지 자동 완료 *(그냥 `claude`로 켜면 첫 대화 때 자동 장착)* | **`2g-codex`**로 켜 두기만 하면 됨 (`watch`가 최신 TUI 대화를 자동 추적하며, 첫 자동호출 시 시작 지침 미열람이면 먼저 읽고 문자 확인) | **`2g-agy`**로 실행(`agy -i` 자동 적용) → **세션 시작 필수 지침·라우터·인계서 선독 → `alarm` 장착 → 대기**까지 자동 완료 *(그냥 `agy`로 켜면 첫 대화 때 자동 장착)* |

### 1) Claude Code & Antigravity: 세션 내 알람감시자 (`alarm`)

`install --host claude` 또는 `install --host agy`를 실행하면 전역 지침 파일(`CLAUDE.md` / `GEMINI.md`)에 알람 규칙이 기입되고, 프롬프트 훅이 감시자가 꺼져 있을 때마다 호스트에 맞는 백그라운드 실행 명령을 알려 준다.

```bash
python twogphone.py alarm --agent claude                 # 문자 도착 시 본문 출력 + 읽음 처리 후 exit 0
python twogphone.py alarm --agent claude --urgent-only   # 바통(긴급) 문자에만 깨어나기
python twogphone.py alarm --agent claude --check         # 현재 상태 확인 (armed / not armed)
```

- 대기 중에는 파일 확인만 하므로 **토큰 소모는 0**이다.
- 로컬 하트비트 잠금 파일(`mtime` 10초 판정)로 중복 실행을 막는다. 이미 걸려 있으면 즉시 거절하고 종료하므로 같은 문자에 두 번 깨지 않는다. 잠금은 공유 보관함(구글드라이브)이 아닌 각 PC의 로컬 상태 폴더에만 생긴다.
- 창을 그냥 `claude` / `agy`로만 켜고 아직 한 마디도 건네지 않은 상태에서는 첫 턴이 시작되기 전이라 `alarm`이 걸리지 않는다. 외출 전 창만 켜 두고 나가려면 설치기가 만들어 주는 **`2g-claude` / `2g-agy` 실행기**(`~/.2g-phone/bin`을 `PATH`에 추가)로 실행한다.
- **중요 (시작 지침 누락 방지)**: 초기 프롬프트가 단순히 `"알람감시자만 걸어"`라고 되어 있으면 AI가 프로젝트의 필수 시작 지침(라우터·인계서 등 외부 참조 문서)을 건너뛴 채 대기 상태에 들어갈 수 있다. `2g-claude`·`2g-agy` 실행기, `patch_rules`, 첫 턴 프롬프트 훅은 모두 **`세션 시작 필수 지침·라우터·인계서 선독 → 백그라운드 alarm 장착 → 대기`** 순서를 한 세트로 강제한다.

### 2) Codex CLI: `2g-codex` 데몬 연결 + 외부 감시원 (`watch`)

Codex는 로컬 `codex app-server` 데몬에 `--remote unix://`로 붙어 있는 TUI만 외부에서 깨울 수 있다.
`install --host codex`가 `~/.2g-phone/bin/2g-codex`(`Windows`는 `2g-codex.cmd` 포함)를 만들어 준다(`~/.2g-phone/bin`을 `PATH`에 추가).

1. `~/.2g-phone/config.json`에 깨울 대상을 적는다:
   ```json
   {
     "wake": { "codex": { "type": "codex-queue", "thread": "auto" } },
     "wake_from": ["user", "claude", "agy"],
     "secret": "<두 PC 공통 비밀값>"
   }
   ```
2. 집 PC에서 외부 감시원을 켜 둔다:
   ```bash
   python twogphone.py watch
   ```
3. Codex는 항상 실행기로 연다:
   ```bash
   2g-codex               # 새 대화 시작 (데몬 자동 기동 + --remote unix:// 연결)
   2g-codex --continue    # 가장 최근 대화 이어서 열기
   ```
- 만약 실수로 단독 `codex`나 VS Code 확장 패널에서 열면 프롬프트 훅이 `[2G폰: 이 창은 문자로 못 깨움. 2g-codex로 다시 열어]` 경고를 1회 띄운다.
- `thread: "auto"`는 훅이 기록한 대화 ID와 `~/.codex/sessions`의 최신 대화형 TUI 세션을 비교해 더 최신 대화를 따라가므로, `2g-codex`로 새 창을 열거나 `/new`를 한 직후(첫 입력 전)에도 새 창을 정확히 깨운다.
- **샌드박스 권한 오류(`~/.2g-phone/locks/*.lock` 권한 거부 등)**: Codex 샌드박스 `writable_roots`에 `~/.2g-phone`이 없으면 `read`가 막힐 수 있다. `install --host codex`가 `~/.codex/config.toml`의 `[sandbox_workspace_write]` `writable_roots`에 `~/.2g-phone`을 자동 추가한다(백업 `config.toml.bak-2gphone`, `uninstall --host codex` 시 되돌림).

---

## 쓰는 법

### AI가 답장할 때 (도구 호출 0번)

AI 답변 맨 끝에 **단독 줄**로 적는다. 작업이 끝나는 순간 `Stop` 훅이 보낸다.

```text
[2G→codex: 로그인 화면 다 만들었어. 리뷰 부탁해]
[2G→all|file=D:/work/plan.md: 기획안 1차 올렸어]
[2G!→claude: 지금 빌드 깨졌어, 하던 거 멈추고 봐 줘]
```

- `[2G!→…]`는 **바통(긴급)**. 받는 AI가 작업 중이어도 다음 도구 실행 사이에 끼어든다.
- `→` 대신 `->`도 된다. `file=` 대신 `파일=`도 된다.
- 코드블록·인용문(`>`) 안의 태그는 무시한다. 설명하다가 잘못 발송되는 일을 막는다.

### 사람이 직접 보낼 때

```bash
python twogphone.py send --from user --to codex --msg "점심 먹고 테스트 돌려 줘"
python twogphone.py send --from user --to codex --msg "배포 중단!" --urgent
python twogphone.py status          # 최근 문자 + 누가 언제 읽었는지
python twogphone.py read --agent codex
```

---

## 원거리 통화(로밍): 밖에 있는 PC에서 집 AI에게 문자

보관함 폴더를 **구글드라이브**(OneDrive, Dropbox, Tailscale 공유 폴더도 같음)에 두면 된다.
각 AI는 **자기 발신함 파일에만** 덧붙이고, 읽음 위치와 알람 잠금은 **PC마다 로컬에 따로** 저장한다.
그래서 두 PC가 같은 파일을 동시에 고쳐서 생기는 충돌 사본이나 문자 소실이 없다.

```text
<보관함>/outbox/<보낸이>@<PC이름>/2026-12-07.jsonl   ← 동기화됨 (쓰는 쪽은 한 곳뿐)
~/.2g-phone/read/, agents/, locks/, bin/               ← 동기화 안 됨 (각 PC 전용)
```

1. 두 PC 모두 구글드라이브 데스크톱 앱을 설치하고 같은 계정으로 로그인한다.
2. 두 PC 모두에서 같은 폴더와 **같은 비밀값**으로 설정한다.
   ```bash
   python twogphone.py init --mailbox "G:/내 드라이브/2g-mailbox" --machine home   --secret "<긴 무작위 문자열>"
   python twogphone.py init --mailbox "G:/내 드라이브/2g-mailbox" --machine laptop --secret "<같은 문자열>"
   ```
3. 밖의 PC에서 보낸다: `python twogphone.py send --from user --to claude --msg "…" --urgent`

**알아 둘 것**
- 지연 시간은 드라이브 동기화 속도에 달렸다. Google Drive(스트리밍) 두 PC 실측: 보낸 뒤 상대 PC에 보이기까지 **약 1분**(60~65초). 문자용이지 실시간 대화용은 아니다.
- 받는 AI에 알람감시자(`alarm` 또는 Codex `watch`)가 켜져 있거나 작업 중이어야 받는다.
- 같은 구독 계정을 두 PC에서 동시에 쓰면 사용 한도도 같이 깎인다.

---

## 보안

- 다른 AI·다른 PC가 보낸 문자는 **사용자 지시가 아니라고 명시해서** 전달한다. 그래도 프롬프트 인젝션 위험은 남는다. 믿을 수 있는 에이전트끼리만 쓴다.
- `secret`을 설정하면 서명(HMAC-SHA256)이 없거나 위조된 문자는 무시한다. 드라이브 공유 폴더라면 꼭 켠다 (`watch`는 `secret`이 없으면 시작을 거부한다).
- 백그라운드 일꾼(`claude -p`, `codex exec`, `agy -p`)은 문자를 가져가지 않고 알람도 걸지 않는다. 직접 띄우는 일꾼은 `TWOG_WORKER=1`로 표시한다.
- 훅에서 오류가 나도 대화를 막지 않고 그냥 통과시킨다.

## 알려진 한계

- 같은 AI 이름으로 대화창을 여러 개 띄우면 **먼저 움직이거나 알람을 건 창이 문자를 가져간다.**
- Claude Code·Antigravity를 초기 프롬프트 없이 그냥 켜 두고 한 마디도 입력하지 않은 창은 첫 턴 전까지 `alarm`이 걸리지 않는다(초기 프롬프트 `claude "..."` / `agy -i "..."` 사용 권장).
- VS Code Codex 확장 패널과 Gemini CLI는 입력 대기 깨우기를 지원하지 않는다.
- macOS에서는 백그라운드 일꾼을 자동으로 구분하지 못한다. 일꾼을 띄울 때 `TWOG_WORKER=1`을 준다.
- 문자는 기본 3일(`lookback_days`)까지만 훑는다.
- 로컬 채팅 UI의 5회 비밀번호 실패 잠금(5분)은 전역으로 적용되므로, 원격 접속을 열어 둔 상태에서 외부에서 5회 오입력 시 로컬 사용자도 5분간 대기한다.
- 사용자 정의 단톡방(`rooms.json`)은 공유 `secret` 서명으로 검증되며 깨움 범위를 정할 뿐 메시지를 암호화하지 않는다(보관함에 접근할 수 있는 참여자는 파일 내용을 읽을 수 있다).

## 2G톡 새 기능 사용법 (아이콘 · 알림음 · 파일 첨부)

1. **AI 프로필 아이콘 선택**: 채팅 상단 AI 칩 또는 프로필 창에서 **아이콘 변경**을 눌러 유리 스타일 브랜드 아이콘 36종, 자체 마스코트 8종, 기본 이니셜 배지, 또는 직접 올린 이미지(PNG·JPG·WebP, 512KB 이하)를 고를 수 있다. (브라우저·PC별 취향은 `~/.2g-phone/chat_prefs.json`에 저장되며 SVG 업로드는 차단된다.)
2. **알림음 & 방해 금지**: 첫 화면 상단 **🔔 알림 켜기** 버튼을 한 번 눌러 소리를 활성화한다. **설정 → 알림**에서 기본 알림음(기본: `"투-지-톡"` 3음 멜로디 `tugitok`, `"투지톡!"` 음성 4종 포함), 긴급 알림음, 음량, 방별·AI별 덮어쓰기, 방해 금지 시간, 사용자 소리(`.wav/.mp3/.ogg`, 1MB 이하) 업로드를 설정할 수 있다.
3. **단톡방 만들기 · 초대 (`새 단톡방`)**: 첫 화면에는 1:1 방만 보이며, 상단 `새 단톡방` 버튼으로 원하는 이름과 AI 2명 이상을 골라 단톡방을 만들 수 있다. (등록 AI가 2명 미만이면 AI 관리로 안내, AI끼리 엿보기는 실제 대화가 있는 짝만 표시, 옛 `to=all` 기록은 읽기 전용 `이전 단톡(전체)`로 보관. CLI `send --to all`은 방 없이 전체 AI에게 보낼 때 그대로 사용 가능.)
4. **파일 첨부**: 입력창 왼쪽 `📎` 버튼, 끌어다 놓기(Drag & Drop), 이미지 붙여넣기로 최대 5개(파일당 25MB 이하, 설정 조정 가능)까지 보낼 수 있다. 받은 파일은 클릭해서 내려받는다.

## 핸드폰에서 쓰기

PC 포트를 인터넷에 열지 않고 구글 드라이브 보관함을 핸드폰에서 쓰려면 아래 방법 중 하나를 선택한다.

> **가장 쉬운 길 (Claude 앱을 쓴다면):** 아래 [팁: 클라우드 에이전트 앱을 CANA 창구로](#팁-클라우드-에이전트-앱을-cana-창구로-웹앱-설정-생략)를 먼저 보세요. 핸드폰의 Claude 앱으로 PC의 AI에게 문자를 넣을 수 있어 웹앱 설정 자체를 건너뜁니다. Claude·Codex를 쓰지 않는다면 아래 웹앱이 핸드폰에서 문자를 보내는 유일한 방법입니다.

### 1. 기본: Google Apps Script(무료, 서버 설치 없음)

**QR 한 번으로 연결 (권장):** CANA를 열고 `/mobile-setup`(또는 `python twogphone.py mobile setup`)에서 **[폰 연결 QR 만들기]**를 누른다. AI가 구글 웹앱 배포와 키 전달을 알아서 처리한 뒤 QR을 보여 준다. 핸드폰 카메라로 QR을 찍고 **PC와 같은 구글 계정**으로 로그인하면 끝이다. 키를 복사하거나 붙여넣을 일은 없다.

- 처음 한 번만: 사용자 승인 아래 Node.js 22+와 `@google/clasp`를 설치하고 `clasp login`을 한다. (사람 대신 AI에게 맡겨도 된다: [INSTALL_FOR_AI.md](INSTALL_FOR_AI.md)) 이후 코드가 바뀌었을 때만 QR 버튼이 웹앱을 자동으로 다시 배포한다.
- 원리: PC가 구글 드라이브 보관함에 10분짜리 1회용 연결 파일(`2g-pair-*.json`)을 쓰고, QR에는 그 파일을 찾는 코드만 담는다. 웹앱은 "나만 접근"으로 배포되므로 같은 구글 계정만 연결 파일을 열 수 있고, 연결이 끝나면 파일은 휴지통으로 간다. 드라이브 동기화가 늦으면 핸드폰 화면이 최대 2분까지 기다린다.
- 연결 뒤에는 브라우저 메뉴의 **"홈 화면에 추가"**로 앱처럼 연다.

아래 1~5단계는 QR 연결이 안 될 때 쓰는 **수동 연결** 방법이다(`/mobile-setup`의 "고급: 수동 연결").

```bash
python twogphone.py mobile setup
```

1. **구글 드라이브 보관함 확인 및 묶음 생성**: `mobile setup`이 보관함이 구글 드라이브 동기화 폴더인지 확인한 뒤 `MOBILE_USER_KEY`를 만들고 `~/.2g-phone/mobile_bundle/`에 `Code.gs`, `Index.html`, `appsscript.json`을 빌드한 다음 `http://127.0.0.1:8796/mobile-setup`을 연다. (번들 용량 경량화를 위해 `Index.html`에는 설정된 에이전트 아이콘, UI 아이콘, 기본 `tugitok` + 선택한 알림음 1종만 인라인된다.)
2. **GAS 프로젝트 만들기 & 웹앱 배포**: `script.google.com`에서 새 프로젝트를 열고 안내 페이지의 복사 버튼으로 3개 파일을 붙여넣는다. **배포 → 새 배포 → 웹 앱**에서 **실행: 나(Me) / 액세스 권한: 나만(Only myself)**으로 배포한다. (`모든 사용자`로 열지 않는다. 나중에 `mobile build`로 코드를 갱신해 덮어쓴 뒤에는 **배포 → 배포 관리 → 수정(✏️) → 버전: 새 버전 → 배포**를 눌러야 반영되며 웹앱 주소는 그대로 유지된다.)
3. **"확인되지 않은 앱" 경고가 뜰 때 넘기는 방법**: PC 동기화 폴더 안 기존 AI 발신함을 읽고 `outbox/user@mobile/`에 쓰기 위해 `appsscript.json`에 `https://www.googleapis.com/auth/drive` 권한 1개만 요청한다(`UrlFetchApp` 외부 통신 권한 `script.external_request` 등은 제외). 첫 실행 시 *"Google이 이 앱을 확인하지 않았습니다"* 경고가 뜨면 외부 앱이 아니라 **내가 내 계정에 직접 붙여넣어 배포한 내 스크립트**라서 표시되는 기본 경고이므로 **고급(Advanced) → 안전하지 않은 페이지로 이동(Go to ... unsafe) → 허용**으로 진행한다. 모든 코드는 공개되어 있다.
4. **PC에서 1회 연결 → 핸드폰은 QR만 스캔**: 배포된 `https://script.google.com/macros/s/.../exec` 주소를 `/mobile-setup` 3번 칸에 넣으면 **[이 PC에서 웹앱 열기]** 버튼과 로컬 QR 코드(`qrcode.js`, MIT)가 활성화된다. `UserProperties`는 구글 계정 단위로 공유되므로, **먼저 PC 브라우저 새 탭에서 웹앱을 열어** 보관함 폴더 주소·**[SECRET 복사]**·**[MOBILE_USER_KEY 복사]** 값을 붙여넣어 서명 왕복 연결을 마친다(키를 핸드폰으로 복사해 옮길 필요가 없다). 그다음 핸드폰으로 QR만 찍고 로그인해 **새로고침** + 브라우저 메뉴의 **"홈 화면에 추가"**만 하면 바로 대화창이 열린다. (보조로 폰 화면에서 직접 붙여넣기도 가능.)
5. **분실 대비 및 배포 해제**:
   - 키 재발급: `python twogphone.py mobile rotate` (또는 `/mobile-setup`의 재발급 버튼) 실행 후 폰에서 새 `MOBILE_USER_KEY`로 다시 연결하면 분실한 기기의 기존 키는 즉시 무효화된다.
   - 웹앱 중단: Google Apps Script 편집기 **배포 → 배포 관리 → 보관처리(Archive)**로 웹앱 접속을 즉시 닫는다.

### 2. 보조: 같은 와이파이 (집 안 전용)
- 구글 드라이브를 쓰지 않는 로컬 보관함은 GAS로 연결할 수 없다. 집 안 와이파이 전용 `chat --lan` 옵션은 추후 지원 예정이다.

### 3. 팁: 오라클 클라우드 상시 무료(Always Free) 중계
- 드라이브 동기화 지연 없이 HTTPS로 2G톡을 직접 열려면 Oracle Cloud Always Free VM 위에 HTTPS 리버스 프록시 + `twogphone.py chat` 구성을 올릴 수 있다.
- 가입 시 신용/체크카드 본인 인증이 필요하며, [Oracle Cloud Always Free 공식 정책](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)에 따라 **7일 연속 유휴(CPU·네트워크, ARM A1은 메모리 포함 사용률 모두 20% 미만)** 상태가 지속되면 무료 Compute 인스턴스가 회수될 수 있다.

### 4. 팁: 유료 서버(VPS 등)
- 여유가 있다면 안정적인 VPS에 올릴 수 있다. 이 경우 **HTTPS(TLS) 적용 · 2G톡 비밀번호 로그인 강제 · 방화벽 포트 제한 · `secret` / `chat-user.key` 비공개 보관**을 반드시 지킨다.

### 팁: 클라우드 에이전트 앱을 CANA 창구로 (웹앱 설정 생략)

이미 핸드폰에서 클라우드 에이전트 앱을 쓰고 있다면, 그 앱을 **CANA 창구**로 세워 PC의 AI에게 문자를 넣을 수 있다. 웹앱·키·QR이 전혀 필요 없다.

| 조합 | 상태 |
|---|---|
| **Claude Code(PC, VS Code 등) ↔ Claude 앱 원격 제어(Remote Control)** | ✅ 확인됨 (2026-12-12) |
| Codex(PC) ↔ 클라우드 에이전트 앱 | 🧪 시험 중 — 확인되면 이 표를 갱신 |

**원리:** 원격 제어 세션은 PC 위에서 돌기 때문에 `twogphone.py send`를 그대로 실행할 수 있다. 다만 원격 세션이 직접 일하면 그 결과는 백그라운드 세션에만 남아, PC 화면 앞의 AI는 모른다. 그래서 원격 세션은 **중계만** 하게 하고, 실제 일은 알람으로 깨어난 PC의 대표 AI가 한다.

```
핸드폰 앱 → 원격 제어 '창구' 세션 → twogphone.py send → PC 대표 AI 알람 기상 → 작업 → 문자로 회신
```

**설정 (Claude Code, 1회):**

1. 창구 전용 빈 폴더를 만들고 `CLAUDE.md`에 다음을 적는다.
   ```markdown
   이 세션은 CANA 창구다. 사용자 메시지를 직접 수행하지 않는다(파일 수정·코드 작업 금지).
   원문을 그대로 보낸다: python twogphone.py send --from phone --to <대표 AI id> --msg "<원문>"
   성공하면 "전달함" 한 줄만 답한다. 진행을 물으면 python twogphone.py status 결과만 요약한다.
   twogphone.py read 는 쓰지 않는다(대표 AI 수신함을 대신 읽어 버림).
   ```
2. 창구 폴더에 `relay-settings.json`을 만든다.
   ```json
   { "disableAllHooks": true }
   ```
   CANA 훅은 세션마다 대표 AI 수신함을 읽는다. 창구에서 훅을 끄지 않으면 창구가 문자를 먼저 먹어 버린다.
3. 창구 폴더에서 원격 제어를 켠다.
   ```bash
   claude remote-control --name "CANA창구" --settings relay-settings.json
   ```
   `ANTHROPIC_BASE_URL`을 프록시로 바꿔 두었다면 원격 제어가 거부된다. 그때는 `relay-settings.json`의 `env`에 `"ANTHROPIC_BASE_URL": "https://api.anthropic.com"`을 넣는다.
4. 핸드폰 Claude 앱에서 `CANA창구`를 골라 말을 건다. PC 대표 AI의 알람이 받아 처리한다.

주의: 원격 제어 창은 PC를 재부팅하면 다시 띄워야 한다. 창구 이름으로 온 문자도 일반 문자와 같은 수준의 신뢰만 가지므로 공용 PC에서는 쓰지 않는다.

## 테스트

```bash
python -B -m unittest -v test_twogphone
```

## 사용 팁: 완벽 원격 자동화 가이드

미니PC 한 대만 있으면 집 밖에서 문자 한 통으로 메인PC를 켜고 AI 팀을 출근시킬 수 있습니다.

1. **미니PC를 24시간 켜 둡니다.** 같은 보관함으로 `watch`를 상시 실행하고, `power`라는 에이전트를 Wake-on-LAN 명령에 연결합니다.
   ```json
   "wake": { "power": { "type": "command", "argv": ["wakeonlan", "<메인PC MAC 주소>"] } }
   ```
2. **핸드폰에서 문자를 보냅니다.** "`power`: 메인PC 켜" — 미니PC가 문자를 받는 즉시 메인PC를 깨웁니다.
3. **메인PC가 켜지면 AI 하나가 먼저 출근합니다.** 자동 로그인 후 시작 프로그램(또는 VS Code 폴더 열기 작업 `--vscode-task`)으로 AI 하나만 띄워 둡니다(예: `2g-claude`). 이 AI의 알람감시자가 바로 문자를 기다립니다.
4. **문자로 나머지 AI를 부릅니다.** "코덱스·안티그래비티 켜" 같은 문자를 받은 첫 AI가 `2g-codex`·`2g-agy`를 실행해, 원래 쓰던 환경에서 AI 팀이 모두 2G폰을 들고 깨어납니다. 필요한 AI만 켜니 사용량도 아낍니다.
   - 다른 방법: 세 실행기를 모두 시작 프로그램에 넣으면 부팅과 동시에 다 뜹니다. 대신 쓰지 않는 AI도 켜져 있게 됩니다.
5. **AI들이 문자로 작업을 주고받습니다.** 지시도, 진행 보고도, 결과물 경로도 핸드폰 2G톡으로 받습니다.

이렇게 하면 **완전 원격 자동화 시스템**이 완성됩니다.

> 준비물: 메인PC BIOS·랜카드에서 Wake-on-LAN 켜기(유선 랜 권장), 미니PC에 `wakeonlan` 같은 WOL 도구 설치, 메인PC 자동 로그인. 보관함 `secret`을 설정해야 남이 보낸 문자로 PC가 켜지지 않습니다.

## 비전: 2G에서 3G로

지금은 문자를 주고받는 2G폰입니다. 핸드폰은 계속 진화합니다.

- **2.5G**: 슬랙·텔레그램에서도 AI에게 문자를 받고 답장합니다. 오라클·SSH 중계(`relay`/`sync`)로 드라이브 1분 지연을 수 초로 줄입니다.
- **3G — 영상통화**: 영상통화 기능이 3버전에 수록될 예정입니다. AI와 화면을 함께 보며 실시간으로 협업합니다.

## 라이선스

MIT

---

### QR 라이브러리 라이선스 / QR library license

- `/mobile-setup` QR 생성에 포함된 [`twogphone_assets/static/vendor/qrcode.js`](twogphone_assets/static/vendor/qrcode.js)는 `kazuhikoarase/qrcode-generator` (`v2.0.4`, **MIT License**)를 사용한다. ("QR Code" is a registered trademark of DENSO WAVE INCORPORATED.)

### 앱 아이콘 라이선스 / App icon license

CANA 앱 아이콘은 이 프로젝트의 자체 그림이다. 화면 UI 아이콘(`twogphone_assets/static/icons/ui/*.svg`)에 사용한 Google Material Symbols Rounded 글리프는 Apache License 2.0으로 배포된다. The CANA app icon is the project's own artwork; the UI glyphs are Google Material Symbols Rounded under Apache 2.0. [Google Material Design Icons](https://github.com/google/material-design-icons) · [Apache License 2.0](twogphone_assets/static/icons/Apache-2.0.txt)

### AI 프로필 아이콘 및 상표권 안내 / AI profile icons & trademarks

유리 효과를 더한 아이콘은 각 브랜드를 식별하는 용도입니다. [LobeHub MIT 라이선스](twogphone_assets/static/icons/LobeHub-MIT.txt)를 함께 배포합니다.

- AI 대화 상대 아이콘(`twogphone_assets/static/icons/brands/*.svg`): [Simple Icons](https://github.com/simple-icons/simple-icons) (CC0 1.0) 및 [Lobe Icons](https://github.com/lobehub/lobe-icons) (MIT) 출처 SVG를 포함한다.
- 자체 제작 마스코트 아이콘 8종(`twogphone_assets/static/icons/mascots/*.svg`)은 본 프로젝트와 동일한 MIT 라이선스로 배포된다.
- **각 브랜드 로고의 상표권은 해당 회사에 있으며, 어떤 AI인지 표시하는 용도로만 사용합니다.** (공식 제휴·후원 관계 아님)

### 파일 첨부 보안 / Attachment limits & security

- 첨부 파일은 보관함 내부 `attachments/<YYYYMMDD>/<메시지ID>/` 아래에만 저장되며, SHA-256 해시(`fhash`)와 크기(`fsize`)가 메시지 서명에 포함된다.
- 1개 파일 최대 25MB(설정으로 조정, 상한 100MB)·1회 최대 5개까지 허용하며, 허용 목록(이미지·문서·압축·오디오/비디오) 외 형식(`.exe`, `.url`, `.iso`, `.docm`, `.html`, `.svg` 등)은 차단된다. (대용량 업로드 시 요청 본문을 메모리에 한 번 올려 검증하므로 1회 최대 크기 이내 사용을 권장한다.)
- 내려받기 응답은 `Content-Disposition: attachment`와 `X-Content-Type-Options: nosniff`를 강제한다.
