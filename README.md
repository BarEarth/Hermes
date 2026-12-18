# Hermes — US Market Intelligence v0.1.0

미국 증시를 위한 독립형 리서치 터미널. 한국 주식 정보 서비스의 시장 기록 기능을 참고하되, UI는 자체 설계하였다. **상용 운영 전 검증용 MVP이며 실제 데이터 계약/인증은 포함되지 않는다.**

## 실행 (Windows 10/11)
1. ZIP을 풀고 Python 3.10 이상 설치.
2. `START.bat` 실행. 브라우저에서 http://127.0.0.1:7310 접속.
3. 기본 설정에서는 API 키가 없어 합성 데모가 표시된다. 상단 모드 버튼으로 실제 수집 화면을 별도로 확인한다.
4. 실제 수집: `config.example.json`을 `config.json`으로 복사하고 아래 항목을 본인 계정으로 설정한 뒤 재시작.
   - Alpaca: `alpaca_key`, `alpaca_secret`, `alpaca_feed` (iex 또는 권한 있는 sip)
   - X: `x_bearer`, `x_query` (Recent Search 권한)
   - Reddit: `reddit_token` (승인된 OAuth access token, 만료시 교체)
   - Instagram: `instagram_token`, `instagram_user_id`, `instagram_hashtag_ids` (허가된 Meta 앱/해시태그)
   - Bloomberg 및 기타 매체: 계약 또는 허락된 RSS/Atom 피드의 URL을 feeds에 추가. Stocktwits/Seeking Alpha 등은 원문 링크 탐색만 제공.
   - `user_agent`에 유효한 연락처 포함 권장 (SEC 등).
5. Mac/Linux: `python3 server.py`. 포트 변경: `python server.py --port 7311`. Python Windows ZoneInfo DB가 없어도 이 버전은 실행 가능.

암호는 browser API로 노출하지 않으며 config.json은 .gitignore에 포함. 환경변수 HERMES_ALPACA_KEY 등으로도 설정 가능. 인터넷 접근 가능한 PC에서 실행해야 외부 수집 가능.

## 현재 구현
- 40개 테마, 약 200개의 선별 주식 심볼 + 25개 주요 ETF. universe.json은 큐레이션 목록(시점·기업명·거래소 검증 및 상장/티커 변경 관리는 추후 필요)이다. 추가 종목은 config.json의 additional_symbols.
- 가격, 전일 대비 등락률, 거래량, 추정 거래대금, 5일 평균 대비 거래량, 이전 20거래일 고점 돌파.
- 테마 동일가중 평균, 최근 5/10/20거래일 히트맵, 테마/종목 맵, 종목 일봉 차트, 상승·하락·급등 집계.
- 뉴스/공식 보도/공시/커뮤니티 필터 및 원문, 소스 상태. Alpaca News, 사용자 설정 RSS, X/Reddit/Instagram 조건부 어댑터. 소셜은 사실로 검증된 뉴스가 아님.
- 급등 후 다음날 종가 통계(+5% 기준), ±10% 이벤트 최초 **관측** 및 스냅샷 리플레이, 관심종목, 모의 매수 기록, CSV.
- 로컬 SQLite 영속화, 브라우저 로컬 저장, 90초 기본 폴링. REST 일부 및 대시보드.
- 데모는 완전히 합성된 값과 문구(실제 게시물/최신 시세 아님); 별도 모드 및 CSV에 표시.
- ETF를 대표 지수 대용으로 표시(현물 지수와 구분). 시장 폭은 선별 관측 목록, 전체 미국 시장이 아님. 거래대금은 가격×거래량 추정. 장중 일봉은 미완성 데이터일 수 있음. 이벤트는 거래소 실제 최초 발생 시각이 아님. 시간은 UTC 및 NY 현지 시계.

## 데이터 상업화/기능 한계
- 거래소 전 시장 실시간/재배포 권한, 기업 재무·시총·컨센서스·공식 경제/실적/배당 캘린더 공급 계약 필요.
- IEX 단일 거래소와 SIP는 범위가 다르며 Alpaca 권한/비용 및 재배포 조건을 확인.
- Bloomberg/뉴스 본문 복제·유료벽 우회·Instagram 전수 검색 없음. 승인된 API 및 피드만 사용. X·Reddit·Meta API의 접근/보관/삭제/재배포 조건에 따라 별도 운영 검토. 뉴스 공급사 권한 없이는 공개 서비스에 게시하지 말 것.
- 전체 종목 스캐너, 프리/애프터장 별도 시세, 시가총액 비례 마켓맵, 실시간 WebSocket, 알림, 기관 목표가, AI 브리핑/검증, ETF 구성·배당 및 백테스트, 기업 실적/재무·경제 캘린더, 사용자 인증·결제는 미구현 또는 후속 확장 대상.
- 서버는 localhost 전용. 공개 배포 전 TLS, 인증/RBAC, 비밀 저장소, 관리자 접근 제어, rate limiting, DB 백업·마이그레이션, 거래일 캘린더, 데이터 품질·정규화·감사 로그, 소스 약관 검증, 재배포 계약, 동시성/부하 테스트 필요.
- 현재 키 없이 실행한 로컬 기능 테스트만 제공. 실제 API 계정 연동 및 콘텐츠 라이선스 미검증.

## 데이터 API
- Alpaca snapshots: https://docs.alpaca.markets/us/reference/stocksnapshots-1
- Alpaca bars: https://docs.alpaca.markets/us/reference/stockbars
- X: https://docs.x.com/
- Meta: https://developers.facebook.com/docs/instagram-platform/
- Reddit: https://www.reddit.com/dev/api/
- SEC: https://www.sec.gov/edgar/search/
- Fed: https://www.federalreserve.gov/feeds/feeds.htm

## 개발 구조
```
server.py             # python HTTP API, 소스 어댑터, SQLite
web/index.html       # UI 셸
web/app.js           # 렌더링·테마 분석·스캐너·로컬 도구
web/style.css        # 독립형 반응형 UI
universe.json        # 테마별 종목 분류
config.example.json  # 복사 후 키 설정
START.bat            # Windows 실행
tests.py             # 기본 오프라인 검증
```
