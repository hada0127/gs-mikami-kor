# GS 미카미 한글 패치 · PC 엔진 Super CD-ROM²

일본판 디스크에서 추출한 대사와 화면 문자를 한국어로 바꾼다. 글자 없이 음성만 나오던 의뢰 소개 나레이션, 대전 전 대화, 보너스 시나리오 예고에는 한국어 자막을 넣었다. 일본어 음성과 음악은 그대로 유지한다. 원본 디스크와 시스템 카드 BIOS는 포함하지 않는다.

| 시작 메뉴 | 의뢰 소개 | 본편 대사 |
|---|---|---|
| ![시작 메뉴](docs/menu.png) | ![의뢰 소개](docs/order-0.png) | ![대사](docs/scene-0-0-4.png) |
| 카드 전투 | 사건 제목 | 보너스 모드 |
| ![카드 전투](docs/cards.png) | ![사건 제목](docs/chapter.png) | ![보너스](docs/bonus.png) |

![캐릭터 위 타이틀](docs/character-title.png)

| 의뢰 소개 자막 | 대전 전 대화 자막 | 시나리오 예고 자막 |
|---|---|---|
| ![의뢰 소개 자막](docs/voice-order-intro.png) | ![대전 전 대화 자막](docs/voice-prebattle.png) | ![예고 자막](docs/voice-preview.png) |

## 적용 방법

[최신 릴리즈](https://github.com/hada0127/gs-mikami-kor/releases/latest)에서 `GS-Mikami-KO.xdelta`와 `ko.cue`를 받는다. 패치 대상은 아래 해시와 일치하는 일본판 단일 BIN이다. CHD는 먼저 단일 BIN으로 풀어야 한다.

이미 `jp.bin`이 있다면 같은 폴더에서 다음 명령을 실행한다.

```sh
xdelta3 -d -s jp.bin GS-Mikami-KO.xdelta ko.bin
```

결과 파일 `ko.bin`과 릴리즈의 `ko.cue`를 같은 폴더에 두고 `ko.cue`를 실행한다. 파일명은 CUE 첫 줄과 대소문자까지 일치해야 한다.

### CHD에서 시작해 다시 CHD로 만드는 방법

저장소에 포함된 [패치](dist/GS-Mikami-KO.xdelta)를 사용할 때는 다음 명령을 저장소 루트에서 실행한다. 빈 작업 경로에서 시작하고 원본은 별도로 보관한다. macOS에서는 Homebrew의 rom-tools와 xdelta가 필요하다.

```sh
chdman extractcd -i 'GS (Ghost Sweeper) Mikami (Japan).chd' -o jp.cue -ob jp.bin
shasum -a 256 jp.bin
xdelta3 -d -s jp.bin dist/GS-Mikami-KO.xdelta ko.bin
sed 's/"jp.bin"/"ko.bin"/' jp.cue > ko.cue
chdman createcd -i ko.cue -o GS-Mikami-KO.chd
chdman verify -i GS-Mikami-KO.chd
```

실행 시 Super CD-ROM²를 지원하는 에뮬레이터와 본인 소유의 시스템 카드 3.0 BIOS가 필요하다. Beetle PCE Fast에서는 시스템 디렉터리의 `syscard3.pce`를 사용한다.

| 파일 | SHA-256 |
|---|---|
| 원본 CHD | `c4b3db085972da6b94d0813ec41e4b4f05ec0a07826282dbb62cef3d24c1ce81` |
| jp.bin | `c20095aa0dd7a9db0c629eb6738702f7c09949979e4afd1bc2c21aeeae992d5f` |
| xdelta 패치 | `41d1976d920c04ef0d19c049cf59901c22d930c1a5a36be28361cc9d8fcc41d9` |
| ko.bin | `641bfecddc1aac483a3af61e484cbeee49e693b552ee28fa955e13f1bd28aad1` |

## 작업 범위

- [대사](text/ko.tsv)는 트랙 2의 사용자 데이터 오프셋을 기준으로 관리한다. 검색된 1,112개 위치에서 중복을 제외한 858개 문자열에 번역을 연결했다. 로드 정보로 확인한 43개 장면 데이터와 의뢰 소개 세 곳, 저장 질문 두 곳에 총 870건을 삽입했다. 이 중 서로 다른 문구는 849개다. 나머지 후보에는 중복과 잘린 조각이 있다.
- [한글 출력 루틴](tools/render.asm)은 장면마다 필요한 글꼴을 함께 읽어 한 줄에 최대 16자를 표시한다. 원래 대사 진입점과 화자 명령을 유지하고 번역 길이에 맞게 출력 속도 명령 위치를 조정한다.
- [그래픽](tools/art.py)은 오프닝과 타이틀, 메뉴, 명령 버튼 42개, 캐릭터 선택, 전투 카드와 승패 표시, 경고문, 배경 간판, 정산서, 보너스 모드와 예고편 메뉴, [엔딩 크레딧](text/credits.txt)을 수정했다. 일부 인명 독음은 추정했다. 곡명과 상표, 컨트롤러 버튼명은 원래 표기를 유지했다.
- [음성 자막](text/voice_ko.tsv)은 일본어 받아쓰기([voice_ja.tsv](text/voice_ja.tsv))와 시작·끝 프레임(59.826fps)을 함께 관리한다. 대상은 의뢰 소개 나레이션 3곳, 의뢰 1·2의 대전 전 대화, 보너스 시나리오 예고 3편이다. 의뢰 3에는 글자 없는 대전 전 대화가 없다. 받아쓰기는 faster-whisper medium 결과를 기존 번역 용어와 대조해 정했고 사람이 다시 들어 검수하지는 않았다. 버전 경고(트랙 13)와 대전 후 짧은 대사 4종, 예고 선택음은 아직 자막이 없다.
- [자막 런타임](tools/voice.py)은 BIOS VBlank 훅에서 화면 맨 아래 세 줄(BAT 27~29행)에 두 줄까지 그린다. 예고는 CD-DA 재생 명령, 의뢰 장면은 ADPCM 재생 시작을 기준으로 프레임을 센다. 의뢰 장면은 글자가 걸리는 칸의 원래 타일을 복사해 글자는 밝은 색, 둘레 1픽셀은 검은 외곽선으로 합성한 타일로 바꾸고, 자막이 끝나면 원래 BAT를 되돌린다. 글자와 외곽선 밖의 그림은 그대로 보인다. 예고는 원래 검게 비어 있는 줄에 그린다. 코드와 자막 이미지는 빈 섹터 18607~18612와 한국어 대사 재배치로 쓰지 않게 된 일본어 대사 섹터 일부에 넣고 Super CD-RAM 뱅크 $7F로 읽는다.
- Beetle PCE Fast에서 오프닝을 끝까지 본 뒤 RUN을 누르면 멈추는 현상을 일본판에서도 재현했다. 스프라이트 전송 횟수를 실제 항목 수인 10으로 수정해 다음 데이터까지 읽지 않도록 했다.

## 재빌드 및 검사

Python 3.12와 chdman 0.289로 확인했다. 스크립트는 원본 CHD 해시를 검사하고 새 CHD를 다시 풀어 BIN 전체와 CUE의 트랙 구성을 대조한다.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/chd.py 'GS (Ghost Sweeper) Mikami (Japan).chd' rebuilt.chd
```

위의 패치 적용 과정에서 얻은 파일로 다음 검사를 실행할 수 있다. 마지막 두 명령에 쓰이는 dylib는 [Beetle PCE Fast](https://github.com/libretro/beetle-pce-fast-libretro/tree/2e08e70fdb558ad865b738d48ffab5b03c4716e7) 공유 라이브러리 경로다. macOS에서 해당 커밋을 `make SYSTEM_ZLIB=1 -j6`로 빌드했다.

```sh
.venv/bin/python tools/script.py jp.bin
.venv/bin/python tools/test_disc.py jp.bin ko.bin
.venv/bin/python tools/test_render.py jp.bin ko.bin ./mednafen_pce_fast_libretro.dylib .work-qa
.venv/bin/python tools/test_game.py ./mednafen_pce_fast_libretro.dylib GS-Mikami-KO.chd /path/to/syscard3.pce ko.bin .work-game
.venv/bin/python tools/test_voice.py ./mednafen_pce_fast_libretro.dylib jp.cue ko.cue /path/to/system bonus.state .work-voice
.venv/bin/python tools/test_voice_orders.py ./adpcm-trace-core jp.cue /path/to/system jp.bin .work-orders
```

`test_voice.py`는 일본판 보너스 메뉴 상태 파일에서 시작해 한국어판을 새로 부팅하고 예고 세 편의 자막을 캡처한다. `test_voice_orders.py`는 ADPCM 시작 시점을 기록하는 진단용 코어가 필요하다. 위 Beetle PCE Fast 커밋에 [tools/beetle-pce-fast-trace.patch](tools/beetle-pce-fast-trace.patch)를 적용해 빌드한다. 로그는 `PCE_TRACE` 환경 변수를 줄 때만 켜진다.

각 검사 출력 폴더는 새 경로로 지정한다. CD 검사는 일본판 Super System Card 3.0을 사용한다. 512바이트 헤더가 있으면 검사 도구가 임시 사본에서 제외한다.

### 검사 결과

- 번역 검색 결과는 `1112 858 missing []`, `unused []`였다.
- 트랙 2에서 변경된 417개 섹터의 EDC/ECC가 일치했고 모든 음원 트랙은 원본과 동일했다. 패치 복원본과 소스 빌드가 바이트 단위로 일치했다.
- 글자 15,449개의 위치를 검사했다. 테스트용 HuCard에 패치된 코드와 장면을 넣어 문장 종료 포인터와 마지막 두 줄의 픽셀을 대조했다. 결과는 `Beetle PCE Fast 870 cases 0 pixel mismatches []`였다.
- 이번 판의 BIN과 CUE로 오프닝 전체와 메뉴, 경고 세 종류, 의뢰 세 건, 대전, 승리와 패배, 1번 슬롯 저장과 불러오기를 확인했다. 본편 진입점 22곳과 지도 내 24개 장소, 필수 목적지 4곳을 검사해 CD에서 읽은 대사 데이터 43개가 모두 패치와 일치했다.
- 마지막 장면부터 정산과 크레딧 12쪽, 최종 결산을 거쳐 숨겨진 보너스 메뉴와 예고편 선택까지 확인했다. 보너스 그림에서 ↑ ↓ ↑ → ← SELECT 순으로 입력한다.

- 음성 자막: 예고 세 편 33줄과 의뢰 장면 다섯 곳 41줄을 자막 시작 전후·끝 전후 프레임으로 캡처했다. 글자와 외곽선 밖의 화면은 자막을 끈 실행과 모든 프레임에서 같았다. 예외로 예고 1·2편의 첫 줄은 게임이 보너스 메뉴를 지우기 전 9프레임 동안 메뉴 그림 위에 검은 바탕으로 나온다. 두 줄 자막의 첫 줄 위쪽 외곽선은 화면 맨 아래 24줄 밖이라 그리지 않는다. 의뢰 장면의 ADPCM 음성은 일본판과 샘플 단위로 같았다. 자막 기준 시점과 실제 음성 시작의 차이는 1프레임 이내, 표시 오차는 최대 2프레임이었다. 예고 화면이 바뀌거나 밝기가 변할 때 게임이 화면을 지우면서 자막이 최대 11프레임 사라진다.
- 이번 판의 게임 진행 검사는 Linux에서 CUE로 실행했다. macOS chdman 0.289로 패치 복원본에서 만든 CHD는 `chdman verify`를 통과했고, 같은 CHD로 게임 진행 검사를 다시 실행해 통과했다. 장면을 중간에 끊었을 때 자막 칸의 BAT와 팔레트가 복원되는지는 확인하지 않았다. 실기기, CRT 화면 가장자리(자막이 놓인 화면 맨 아래 24줄), 의뢰 3의 전투 진입 뒤 경로는 확인하지 않았다.

CD 검사에서 화면 113장을 캡처했다. 위와 아래는 그중 일부다. 장면 이동, 전투 체력, 경고 발생과 보너스 해제에 메모리 변경과 상태 복원을 이용했다. 모든 선택 조합을 처음부터 연속 플레이하거나 실기기에서 확인하지는 않았다.

![성우진](docs/credits-03.png) ![최종 결산](docs/finish-83.png)

## 참고 자료

hada0127의 [세이야 이야기](https://github.com/hada0127/seiya-monogatari-kor/tree/9394ba92d06609c4ac821d93ec893a1842ddcb25)에서 bdf, cdimg, hasm, hudis, retro 도구와 Galmuri 글꼴을 가져왔다. 글꼴은 [SIL Open Font License](font/Galmuri-LICENSE.txt)를 따른다. [야이바](https://github.com/hada0127/yaiba-gg-kor), [무라마사](https://github.com/hada0127/muramasa-kor), [AW](https://github.com/hada0127/aw-kor)도 참고했다. 확인 당시 dragon-half-kor 저장소는 비어 있었다.
