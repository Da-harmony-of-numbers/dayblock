# DayBlock 사용법

## 기본 사용

1. 왼쪽 입력창에서 선택한 날짜의 과업을 추가합니다.
2. 날짜 좌우 버튼으로 DayPlan을 이동합니다.
3. 과업 카드를 가운데 시간표로 드래그해 5분 단위로 배치합니다.
4. 과업 또는 시간 블록을 우클릭해 노트·Workflow·과업 편집 메뉴를 엽니다.

다른 날짜에서 `C`를 누르면 오늘로 돌아온 뒤 현재 시각까지 이동합니다. 오늘 화면에서는 `C`가 비활성화됩니다.

## 과업 편집

- 과업을 더블클릭하면 상태, 우선순위, Objective, 선행 과업, 수행 시간, 색상, 메모와 링크를 편집합니다.
- 수행 시간은 `시간 + 분` 입력칸에서 5분부터 24시간까지 지정할 수 있습니다.
- 8색 팔레트의 색상은 과업 카드, 시간 블록, Ontology 노드에 함께 반영됩니다.
- `다음 날로 연기`는 해당 과업의 DayPlan 연결을 다음 날짜로 이동합니다.
- 미완료 선행 과업이 있으면 완료 상태로 변경할 수 없으며 순환 의존 관계도 생성할 수 없습니다.

## 타임테이블

- 과업 카드를 시간표에 놓으면 시각 미리보기와 가이드선이 나타납니다.
- 같은 시간대의 과업은 가로 레인으로 나란히 배치되고, 레인이 많으면 하단 가로 스크롤이 활성화됩니다.
- 시간 블록을 위아래로 드래그하면 시작 시각이 변경됩니다.
- 시간 블록 하단의 가는 핸들을 위아래로 드래그하면 종료 시각과 수행 시간이 5분 단위로 변경됩니다.
- 시간 블록을 `Shift+우클릭`하거나 우클릭 메뉴의 `시간표에서 제거`를 선택하면 일정만 해제됩니다.

## Markdown 노트

- 과업을 우클릭하고 `노트로 보기`를 선택하면 별도 Markdown 편집창이 열립니다.
- 첫 줄의 `# 제목`과 본문을 수정한 후 `Ctrl+S` 또는 macOS의 `Cmd+S`로 저장합니다.
- 모든 활성 과업은 앱 데이터 폴더의 `tasks`에 개별 `.md` 파일과 `_index.md`로 자동 저장됩니다.
- 상단 `MD 내보내기`를 누르면 선택한 폴더로 Markdown 파일을 내보냅니다.

## Workflow

### 과업 연결 Workflow

과업을 우클릭하고 `Workflow 추가`를 선택합니다. 생성 후 같은 메뉴는 `Workflow 열기`로 표시됩니다.

### 독립 Workflow

상단 `Workflow` 버튼을 누른 다음 `새 독립 Workflow`를 선택합니다. 목록에서는 과업 연결 Workflow와 독립 Workflow를 함께 열거나 삭제할 수 있습니다.

### 편집기 조작

- `+ Process`, `+ Decision`, `+ Start / End`: 노드를 추가합니다.
- 빈 공간 더블클릭: Process 노드를 추가합니다.
- 노드 드래그: 위치를 변경합니다.
- 노드 더블클릭: 표시 이름을 수정합니다.
- `연결`: 출발 노드와 도착 노드를 차례로 선택해 방향 연결을 만듭니다.
- `선택 삭제` 또는 `Delete`: 선택한 노드나 연결을 삭제합니다.
- `draw.io 내보내기`: diagrams.net에서 열 수 있는 `.drawio` 파일을 저장합니다.

Workflow는 앱 데이터 폴더의 `workflows`에 `.workflow.json`과 `.drawio` 형식으로 자동 저장됩니다.

## Ontology Graph

- Task를 선택하면 1-hop 관계가 강조되고, 더블클릭하면 해당 과업을 편집합니다.
- 노드는 드래그할 수 있으며 마우스 휠로 확대·축소하고 빈 공간을 드래그해 패닝할 수 있습니다.
- `재배치`는 노드 위치를 다시 계산합니다.
- 연결 중심성, 매개 중심성, 근접 중심성, 고유벡터 중심성은 그래프 구조를 분석하기 위한 선택적 색상 지표입니다.
- 라벨, 화살표, 중심성 색상, 완료 객체 표시를 각각 켜거나 끌 수 있습니다.

과업과 그래프의 `?` 버튼에 호버하면 도움말이 3초 동안 표시됩니다. 클릭하면 같은 버튼을 다시 누를 때까지 도움말이 앱 창을 따라다니며 고정됩니다.

## 섹션 크기 조절

과업·타임테이블·Ontology Graph 사이의 분할선을 드래그해 각 섹션의 넓이를 조절할 수 있습니다.

## 데이터 위치

- Windows: `%APPDATA%\DayBlock`
- macOS: `~/Library/Application Support/DayBlock`
- Linux: `${XDG_CONFIG_HOME:-~/.config}/DayBlock`

## SSH 서버 동기화

1. 우측 상단 `SSH`를 누릅니다.
2. 서버 주소, 포트, 사용자 이름과 서버 폴더를 입력합니다.
3. SSH 개인 키를 선택하거나 현재 실행에서 사용할 암호를 입력합니다.
4. `저장 후 동기화`를 누릅니다.

암호는 디스크에 저장되지 않습니다. 서버 폴더에는 다음 파일이 생성됩니다.

- `dayblock.json`: 객체 병합과 Action 이력을 위한 원본 데이터
- `tasks/*.md`: 사람이 읽을 수 있는 과업 노트
- `workflows/*.workflow.json`: Workflow 편집 데이터
- `workflows/*.drawio`: draw.io 호환 Workflow

여러 기기에서 동기화하려면 모두 Ontology v5 버전의 DayBlock을 사용해야 합니다.

## 개발 실행

```powershell
python -m pip install -r requirements-build.txt
python app.py
```

## Windows 패키징

```powershell
.\build.ps1
```

완성된 실행 파일은 `dist\DayBlock.exe`입니다. Windows 빌드는 PerMonitorV2 DPI 매니페스트를 포함합니다.

## macOS 패키징

```zsh
chmod +x build_macos.sh
./build_macos.sh
```

완성된 앱은 `dist/DayBlock.app`, 배포용 압축 파일은 `dist/DayBlock-macOS.zip`입니다. 스크립트는 현재 Mac 아키텍처로 빌드하고 ad-hoc 서명과 `codesign` 검증을 수행합니다.

GitHub Actions의 `package.yml`은 Windows, Apple Silicon, Intel 패키지를 생성하며 Actions 화면에서 수동 실행하거나 태그를 푸시해 사용할 수 있습니다.

npm 배포본은 Mac 아키텍처에 맞는 앱을 `~/Applications`에 설치합니다.

```zsh
npm install --global dayblock-macos
dayblock-macos install
dayblock-macos open
```

## 아이콘 갱신

기본 아이콘 원본은 `assets/dayblock-icon.svg`입니다.

```powershell
python scripts/build_icons.py
```

이 명령은 Windows ICO와 macOS iconset을 다시 생성합니다.
