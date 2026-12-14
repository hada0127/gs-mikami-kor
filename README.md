# GS 미카미 한글 패치 · PC 엔진 Super CD-ROM²

**테스트판** · 일본판 디스크에서 추출한 대사와 화면 문자를 한국어로 바꾼다. 일본어 음성과 음악은 그대로 유지한다. 원본 디스크와 시스템 카드 BIOS는 포함하지 않는다.

![패치에서 복원한 타이틀 로고](docs/title.png)

## 적용 방법

[GS-Mikami-KO.xdelta](dist/GS-Mikami-KO.xdelta)는 단일 BIN용이다. 일본판 CHD를 가진 경우 다음 명령을 저장소 루트에서 실행한다. 빈 작업 경로에서 시작하고 원본은 별도로 보관한다. macOS에서는 Homebrew의 rom-tools와 xdelta가 필요하다.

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
| xdelta 패치 | `823b72ba99eb77ea055de0987ae6426f4c441a64a61cdc4e4416b49e7f31c3e0` |
| ko.bin | `69143d03376a136ea50340249e97a3788d36ecbc92d9593b14754d0f505882c0` |

## 작업 범위

- [대사](text/ko.tsv)는 트랙 2의 사용자 데이터 오프셋을 기준으로 관리한다. 검색된 1,109개 위치에서 중복을 제외한 855개 문자열에 번역을 연결했다. 로드 정보로 확인한 43개 장면과 저장 질문 두 곳에 총 867건을 삽입했다. 이 중 서로 다른 문구는 846개다. 나머지 후보에는 중복과 잘린 조각이 있다.
- [한글 출력 루틴](tools/render.asm)은 장면마다 필요한 글꼴을 함께 읽어 한 줄에 최대 16자를 표시한다. 원래 대사 진입점과 화자 명령을 유지하고 번역 길이에 맞게 출력 속도 명령 위치를 조정한다.
- [그래픽](tools/art.py)은 오프닝과 타이틀, 메뉴, 명령 버튼 42개, 캐릭터 선택, 전투 카드, 경고문, 배경 간판과 [엔딩 크레딧](text/credits.txt)을 수정했다. 일부 인명 독음은 추정했다.

## 재빌드 및 검사

Python 3.12와 chdman 0.289로 확인했다. 스크립트는 원본 CHD 해시를 검사하고 새 CHD를 다시 풀어 BIN 전체와 CUE의 트랙 구성을 대조한다.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/chd.py 'GS (Ghost Sweeper) Mikami (Japan).chd' rebuilt.chd
```

위의 패치 적용 과정에서 얻은 파일로 다음 검사를 실행할 수 있다. 마지막 명령의 세 번째 인수는 [Beetle PCE Fast](https://github.com/libretro/beetle-pce-fast-libretro/tree/2e08e70fdb558ad865b738d48ffab5b03c4716e7) 공유 라이브러리 경로다. macOS에서 해당 커밋을 `make SYSTEM_ZLIB=1 -j6`로 빌드했다.

```sh
.venv/bin/python tools/script.py jp.bin
.venv/bin/python tools/test_disc.py jp.bin ko.bin
.venv/bin/python tools/test_render.py jp.bin ko.bin ./mednafen_pce_fast_libretro.dylib .work-qa
```

- 번역 검색 결과는 `1109 855 missing []`, `unused []`였다.
- 변경된 트랙 2의 235개 섹터에서 EDC/ECC가 일치했고 음원 트랙은 모두 원본과 동일했다. 패치 복원본과 소스 빌드의 BIN도 바이트 단위로 일치했다.
- `Beetle PCE Fast 867 cases 0 pixel mismatches []`를 확인했다. 테스트용 HuCard에 패치된 코드와 장면을 넣고 각 문장의 종료 포인터 및 마지막 두 줄을 글꼴 기준 픽셀과 비교했다. 아래는 이 검사에서 얻은 화면이다.

![첫 대사](docs/render-test.png) ![긴 대사의 마지막 두 줄](docs/dialogue.png)

**미검증 범위** — 정상 BIOS를 확보하지 못해 CD 부팅부터 엔딩까지 진행하지 못했다. 테스트에서는 BIOS 호출 일부를 대체했다. 실제 장면 로딩, 음성 동기화, 분기별 미번역 그래픽, 저장과 불러오기, 전투 및 엔딩의 화면 배치는 플레이 검증이 필요하다.

## 참고 자료

hada0127의 [세이야 이야기](https://github.com/hada0127/seiya-monogatari-kor/tree/9394ba92d06609c4ac821d93ec893a1842ddcb25)에서 bdf, cdimg, hasm, hudis, retro 도구와 Galmuri 글꼴을 가져왔다. 글꼴은 [SIL Open Font License](font/Galmuri-LICENSE.txt)를 따른다. [야이바](https://github.com/hada0127/yaiba-gg-kor), [무라마사](https://github.com/hada0127/muramasa-kor), [AW](https://github.com/hada0127/aw-kor)도 참고했다. 확인 당시 dragon-half-kor 저장소는 비어 있었다.
