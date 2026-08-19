# DayBlock

일 단위 과업을 운영 가능한 Ontology로 표현하는 미니멀 데스크톱 플래너입니다. 왼쪽은 Task 객체, 가운데는 DayPlan 시간표, 최우측은 객체 관계 그래프입니다. Windows와 macOS에서 같은 데이터 구조를 사용하며, SSH/SFTP 서버를 통해 여러 기기를 동기화할 수 있습니다.

모든 활성 과업은 앱 데이터 폴더의 `tasks` 디렉터리에 개별 `.md` 파일과 `_index.md`로 자동 저장됩니다. 상단의 `MD 내보내기`로 선택한 폴더에 즉시 복사할 수 있고, 과업을 우클릭한 뒤 `노트로 보기`를 선택하면 별도 Markdown 창에서 제목과 본문을 읽고 수정할 수 있습니다.

소스 구조와 데이터 흐름은 [`ARCHITECTURE.md`](ARCHITECTURE.md)에서 순서대로 읽을 수 있습니다.

## 사용법

- 날짜 좌우 버튼으로 DayPlan을 이동합니다.
- 왼쪽 입력창에서 해당 날짜의 과업을 추가합니다.
- 과업 카드를 가운데 시간표로 드래그하면 시각 미리보기와 가이드선이 표시되며 5분 단위로 배치됩니다.
- 동시간대에 과업이 겹치면 가로 레인으로 나란히 배치되며, 레인이 많으면 하단 가로 스크롤로 이동합니다.
- 시간표 블록을 위아래로 다시 드래그해 시간을 변경합니다.
- 시간표 블록의 가는 하단 핸들을 위아래로 드래그하면 종료 시각과 수행 시간이 5분 단위로 변경됩니다.
- 과업을 더블클릭하면 상태, 우선순위, Objective, 선행 과업, 메모와 링크를 편집합니다.
- 수행 시간은 `시간 + 분` 입력칸에서 5분부터 24시간까지 직접 지정합니다.
- 과업 편집창의 8색 팔레트에서 색을 선택하면 카드, 시간표 블록, 그래프 노드에 같이 반영됩니다.
- `다음 날로 연기`는 과업의 DayPlan 링크를 다음 날짜로 이동합니다.
- 과업이나 시간표 블록을 우클릭하면 `노트로 보기`, `과업 편집`, `시간표에서 제거` 메뉴가 열립니다.
- 우클릭 메뉴의 `Workflow 추가/열기`로 과업별 Diagram을 만들고, 상단 `Workflow`에서 독립 Diagram을 생성·관리합니다.
- Workflow 편집기는 Process·Decision·Start/End 노드, 노드 이동·이름 수정·방향 연결·삭제를 지원하며 JSON과 draw.io 파일을 자동 생성합니다.
- 다른 날짜에서 `C`를 누르면 오늘로 복귀한 뒤 현재 시각까지 이동합니다. 오늘 화면에서는 `C`가 비활성화됩니다.
- `노트로 보기`의 별도 창에서는 `# 제목`과 Markdown 본문을 수정하고 `Ctrl/Cmd+S`로 저장할 수 있습니다.
- 세 섹션 사이의 분할선을 드래그해 과업·시간표·그래프 넓이를 조정할 수 있습니다.
- 과업과 그래프 조작 설명은 각 섹션의 `?` 버튼에 호버하거나 클릭해 확인합니다. 호버 도움말은 3초 후 닫히고, 클릭한 도움말은 재클릭 전까지 앱 창을 따라다니며 고정됩니다.
- 최우측 그래프에서 Task를 선택하면 1-hop 관계가 강조되며, 더블클릭하면 해당 Task를 편집합니다.
- 그래프 노드는 드래그할 수 있고, 마우스 휠 확대·축소와 빈 공간 패닝을 지원합니다.
- 노드 크기는 degree centrality를 반영하며 색상 기준을 degree, betweenness, closeness, eigenvector centrality 중에서 선택할 수 있습니다.
- Hover 상세정보에서 네 가지 중심성 점수를 확인하고 라벨·화살표·중심성 색상·완료 객체 표시를 전환할 수 있습니다.
- 모든 데이터는 기기에 자동 저장됩니다.

## Daily Task Ontology

| 구분 | 구현 |
| --- | --- |
| Object Types | `DayPlan`, `Task`, `Objective` |
| Properties | 상태, 우선순위, 예상시간, 색상, 메모, URL, 계획일 |
| Link Types | `scheduled_on`, `depends_on`, `contributes_to` |
| Action Types | 생성, 편집, 예약, 시작, 완료, 차단, 연기, 삭제 |
| Functions | 실행 가능 여부, 미완료 선행 과업, 시간 충돌, 일일 부하 |

완료 Action은 미완료 `depends_on` 링크가 있으면 거부됩니다. 순환 의존성 링크도 생성할 수 없습니다. 시간표 충돌은 블록의 붉은 외곽선으로 표시되며, 모든 Action은 로컬/원격 데이터에 이력 객체로 기록됩니다.

## SSH 서버 동기화

1. 우측 상단의 `SSH` 버튼을 누릅니다.
2. 서버 주소, 포트, 사용자, 서버 폴더를 입력합니다.
3. 자동 동기화에는 SSH 개인 키를 선택하는 것을 권장합니다. 암호는 현재 실행 중에만 보관되며 디스크에 저장되지 않습니다.
4. `저장 후 동기화`를 누릅니다.

서버 폴더에는 병합용 `dayblock.json`, 사람이 바로 읽을 수 있는 `tasks/*.md`, `workflows/*.workflow.json`, `workflows/*.drawio` 미러가 생성됩니다. 여러 기기가 동시에 수정해도 원격 잠금과 객체별 최종 수정 시각을 이용해 병합하며 Action 이력도 함께 동기화합니다. 최초 접속한 서버 키는 DayBlock 전용 `known_hosts` 파일에 기록됩니다. Ontology v5를 사용하므로 연결하는 모든 기기를 같은 버전으로 업데이트해야 합니다.

로컬 데이터 위치:

- Windows: `%APPDATA%\DayBlock`
- macOS: `~/Library/Application Support/DayBlock`

## 개발 실행

```powershell
python app.py
```

## Windows 패키징

```powershell
python -m pip install -r requirements-build.txt
.\build.ps1
```

완성된 실행 파일은 `dist\DayBlock.exe`입니다.

Windows 빌드는 `PerMonitorV2` DPI 매니페스트를 포함하므로 고해상도 및 배율 조정 모니터에서도 비트맵 확대 없이 렌더링됩니다.

기본 앱 아이콘은 `assets/dayblock-icon.svg`의 검은 해 모양입니다. 아이콘을 수정한 후 `python scripts/build_icons.py`를 실행하면 Windows ICO와 macOS iconset이 갱신됩니다.

## macOS 패키징

macOS 터미널에서 다음을 실행합니다.

```zsh
chmod +x build_macos.sh
./build_macos.sh
```

완성된 앱은 `dist/DayBlock.app`입니다. 서명되지 않은 로컬 빌드는 최초 실행 시 Finder에서 Control-클릭 후 `열기`가 필요할 수 있습니다.

빌드 스크립트는 현재 Mac의 아키텍처(Apple Silicon 또는 Intel)로 앱을 생성하고, ad-hoc 서명과 `codesign` 검증 후 `dist/DayBlock-macOS.zip`을 만듭니다. 공식 배포에는 Apple Developer ID 서명과 notarization을 추가해야 합니다. 제3자 라이선스 고지와 원문은 앱 번들의 `Contents/Resources` 안에 포함됩니다.

`.github/workflows/package.yml`은 Apple Silicon(`macos-15`)과 Intel(`macos-15-intel`) 패키지를 각각 생성하고, 실행 권한을 보존하도록 `.app`을 ZIP으로 묶습니다. 저장소에 태그를 푸시하거나 Actions에서 수동 실행하면 산출물을 내려받을 수 있습니다.

## 라이선스

DayBlock 소스 코드는 [MIT License](LICENSE)로 배포됩니다. 패키지에 포함되는 제3자 구성요소의 라이선스와 원문은 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) 및 `licenses/`에서 확인할 수 있습니다.
