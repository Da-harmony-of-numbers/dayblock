# dayblock-macos

macOS용 DayBlock 데스크톱 앱 패키지입니다. Apple Silicon(`arm64`)과 Intel(`x64`) Mac을 지원합니다.

```zsh
npm install --global dayblock-macos
dayblock-macos install
dayblock-macos open
```

기본 설치 위치는 `~/Applications/DayBlock.app`입니다. 다른 위치를 사용하려면 디렉터리를 지정합니다.

```zsh
dayblock-macos install /Applications
dayblock-macos open /Applications
```

앱은 현재 ad-hoc 코드 서명을 사용합니다. Apple Developer ID 공증 빌드가 아니므로 조직의 보안 정책에 따라 최초 실행이 제한될 수 있습니다.

소스 코드와 사용법은 [DayBlock GitHub 저장소](https://github.com/Da-harmony-of-numbers/dayblock)에서 확인할 수 있습니다.
