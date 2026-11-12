# CLAUDE.md

## 0. 최우선 규칙: 이 앱은 어떤 기록도 남기지 않는다

모든 개발 판단에서 가장 먼저 적용한다. 새 기능은 다른 어떤 기준보다 먼저 이 규칙에 맞는지 검토하고, 어긋나면 만들지 않는다.

- 파일, UserDefaults, `@AppStorage`, `@SceneStorage`, Keychain, 캐시(URLCache 포함), 임시 파일에 아무것도 쓰지 않는다.
- 사용자 상태(검색어, 본 단어, 재생 기록, 스크롤 위치)를 `print`·`os_log`·`NSLog`·`Logger`로 남기지 않는다.
- 앱 코드는 네트워크 요청을 하지 않는다. 외부 링크는 사용자가 버튼을 눌렀을 때 `UIApplication.open`으로 Safari에서만 연다.
- 분석·광고·크래시 수집 SDK를 넣지 않는다. 상태 복원(`NSUserActivity`, scene state restoration)도 쓰지 않는다.
- 클립보드(`UIPasteboard`) 쓰기, 텍스트 선택(`textSelection`), 복사·공유(`ShareLink`, 공유 시트)를 만들지 않는다. 오류 시 URL을 클립보드로 복사하는 폴백도 금지다(`ReportOpener` 사용 금지).
- 검색어, 열어 본 단어, 재생 이력을 저장하거나 "최근 항목" 같은 기능으로 만들지 않는다.
- 앱이 비활성화(resign active)되면 모든 UI 상태를 초기화한다: `SceneDelegate.concealAndReset` → `SearchSession.reset()`이 검색어, 열린 사전·설정 시트, 음성 재생을 모두 비우고 화면 트리를 교체한다. 새 상태를 추가하면 반드시 `reset()`에 포함한다.
- 테스트와 스크린샷에는 실제 복구 문구를 쓰지 않는다.

## 프로젝트 메모

- SwiftUI iOS 17, xcodegen(`project.yml`) 사용. 설정 변경 후 `xcodegen generate`.
- 흰 배경·검정 글자 라이트 모드 고정. `TextField` 대신 자체 키보드를 쓴다.
- 사전 데이터는 `tools/dictionary/`로 재생성한다 (`dictionary.json`, `Audio/`).
- 버그 신고는 `ReportKit`(sunpark20/errorreport)의 `ReportTargets.bip0039`로 URL만 만들고 직접 연다.
- 빌드/테스트: `xcodebuild -project BIP39.xcodeproj -scheme BIP39 -destination 'platform=iOS Simulator,name=iPhone 17e,OS=26.5' -derivedDataPath .build/DerivedData -quiet test`
