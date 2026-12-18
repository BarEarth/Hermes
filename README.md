# Hermes — US Market Intelligence v0.4.1

미국 증시를 위한 독립형 리서치 터미널. 한국 주식 정보 서비스의 시장 기록 기능을 참고하되, UI는 자체 설계하였다. **상용 운영 전 검증용 MVP이며 실제 데이터 계약/인증은 포함되지 않는다.**

## 실행 (Windows 10/11)
1. Google Drive에서 동기화된 버전 폴더를 열고 Python 3.10 이상 설치.
2. `START.bat` 실행. 브라우저에서 http://127.0.0.1:7310 접속.
3. 기본값은 실제 모드이며, 데이터가 없으면 빈 상태로 표시된다. 상단 모드 버튼으로 합성 데모를 선택할 수 있다.
4. 실제 수집: `config.example.json`을 `config.json`으로 복사하고 아래 항목을 본인 계정으로 설정한 뒤 재시작.
   - Alpaca: `alpaca_key`, `alpaca_secret`, `alpaca_feed` (iex 또는 권한 있는 sip)
   - 무료 공개 읽기 API: Bluesky, Mastodon, Hacker News, GDELT (기본 활성화, 설정 화면에서 개별 해제)
   - Reddit: `reddit_token` (승인된 OAuth access token, 만료시 교체)
   - Instagram: `instagram_token`, `instagram_user_id`, `instagram_hashtag_ids` (허가된 Meta 앱/해시태그)
   - Bloomberg 및 기타 매체: 계약 또는 허락된 RSS/Atom 피드의 URL을 feeds에 추가. Stocktwits/Seeking Alpha 등은 원문 링크 탐색만 제공.
   - `user_agent`에 유효한 연락처 포함 권장 (SEC 등).
5. Mac/Linux: `python3 server.py`. 포트 변경: `python server.py --port 7311`. Python Windows ZoneInfo DB가 없어도 이 버전은 실행 가능.

암호는 browser API로 노출하지 않으며 config.json은 .gitignore에 포함. 환경변수 HERMES_ALPACA_KEY 등으로도 설정 가능. 인터넷 접근 가능한 PC에서 실행해야 외부 수집 가능.

## 현재 구현
- 116개 테마, 444개의 선별 주식 심볼 + 25개 주요 ETF. universe.json은 큐레이션 목록(시점·기업명·거래소 검증 및 상장/티커 변경 관리는 추후 필요)이다. 추가 종목은 config.json의 additional_symbols.
- 가격, 전일 대비 등락률, 거래량, 추정 거래대금, 5일 평균 대비 거래량, 이전 20거래일 고점 돌파.
- 테마 동일가중 평균, 최근 5/10/20거래일 히트맵, 테마/종목 맵, 종목 일봉 차트, 상승·하락·급등 집계.
- 뉴스/공식 보도/공시/커뮤니티 필터 및 원문, 소스 상태. Alpaca News, 사용자 설정 RSS, Bluesky·Mastodon·Hacker News·GDELT 공개 어댑터 및 Reddit/Instagram 조건부 어댑터. 소셜은 사실로 검증된 뉴스가 아님.
- 급등 후 다음날 종가 통계(+5% 기준), ±10% 이벤트 최초 **관측** 및 스냅샷 리플레이, 관심종목, 모의 매수 기록, CSV.
- 로컬 SQLite 영속화, 브라우저 로컬 저장, 90초 기본 폴링. REST 일부 및 대시보드.
- 데모는 완전히 합성된 값과 문구(실제 게시물/최신 시세 아님); 별도 모드 및 CSV에 표시.
- ETF를 대표 지수 대용으로 표시(현물 지수와 구분). 시장 폭은 선별 관측 목록, 전체 미국 시장이 아님. 거래대금은 가격×거래량 추정. 장중 일봉은 미완성 데이터일 수 있음. 이벤트는 거래소 실제 최초 발생 시각이 아님. 시간은 UTC 및 NY 현지 시계.

## 데이터 상업화/기능 한계
- 거래소 전 시장 실시간/재배포 권한, 비표준 재무·시총·컨센서스·공식 경제/실적/배당 캘린더 공급 계약 필요.
- IEX 단일 거래소와 SIP는 범위가 다르며 Alpaca 권한/비용 및 재배포 조건을 확인.
- Bloomberg/뉴스 본문 복제·유료벽 우회·Instagram 전수 검색 없음. 승인된 API 및 피드만 사용. Bluesky·Mastodon·HN·GDELT·Reddit·Meta API의 접근/보관/삭제/재배포 조건에 따라 별도 운영 검토. 뉴스 공급사 권한 없이는 공개 서비스에 게시하지 말 것.
- 전체 종목 스캐너, 프리/애프터장 별도 시세, 시가총액 비례 마켓맵, 실시간 WebSocket, 알림, 기관 목표가, AI 브리핑/검증, ETF 구성·배당 및 백테스트, 실적 예상·경제 캘린더, 사용자 인증·결제는 미구현 또는 후속 확장 대상.
- 서버는 localhost 전용. 공개 배포 전 TLS, 인증/RBAC, 비밀 저장소, 관리자 접근 제어, rate limiting, DB 백업·마이그레이션, 거래일 캘린더, 데이터 품질·정규화·감사 로그, 소스 약관 검증, 재배포 계약, 동시성/부하 테스트 필요.
- 현재 키 없이 실행한 로컬 기능 테스트만 제공. 실제 API 계정 연동 및 콘텐츠 라이선스 미검증.

## 데이터 API
- Alpaca snapshots: https://docs.alpaca.markets/us/reference/stocksnapshots-1
- Alpaca bars: https://docs.alpaca.markets/us/reference/stockbars
- Bluesky: https://docs.bsky.app/docs/api/app-bsky-feed-search-posts
- Mastodon: https://docs.joinmastodon.org/methods/timelines/
- Hacker News: https://hn.algolia.com/api
- GDELT: https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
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


## v0.2.0 추가 기능
- SEC company_tickers_exchange.json: 미국 주요 거래소 기업/CIK 검색. 시세 유니버스와 별개. 연결 실패시 기존 캐시 보존.
- 종목 상세의 SEC 재무·공시 조회: 10-K/10-Q 등 공시에서 표준 XBRL 연간 매출·순이익·영업이익·매출총이익·희석 EPS, 기준일 현금·자산·부채·자본·주식수. 최근 공시 원문 링크, 기준 기간 및 공시일 명시. 기업별 태그/회계 차이로 일부 누락 가능.
- FRED 12개 거시 지표: config.json의 fred_key 또는 HERMES_FRED_KEY 필요. 일/월/주별 관측일과 단위 표시, 그래프 제공.
- 뉴스 레이더: 최근 24시간 고유 게시물 수, 직전 7일 일평균 대비 배율, 주제별/출처별 집계. 초기 기록 부족·수집 범위 편향 주의. 감성 분석 또는 인과관계가 아님.
- 사용권한이 있는 일봉 CSV 수동 가져오기 (인터넷/API 없이 가능). CSV 헤더:
  symbol,date,open,high,low,close,volume
  날짜 YYYY-MM-DD, 숫자 필드. 다음 명령 실행 후 START.bat 재실행:
  python server.py --import-csv "D:\mydata\bars.csv"
  종목별 최소 2일의 기록이 있어야 현재가/등락률이 계산됨. 주식 분할/배당 보정은 원본 CSV 기준. 사용자가 시세 라이선스 확인. 수집 시세와 혼합하지 않도록 별도 폴더/DB에서 이용 권장.
- 실제 데이터와 합성 데모를 분리. 공개 서비스가 아닌 localhost 실행 버전이며, 웹 인터페이스 소스가 포함됨.
- 116개 테마와 444개 주식 심볼은 수작업 큐레이션 후보 목록이며 현재 상장 상태/산업 분류 전수 확인이 되지 않음. SEC 매핑 사용 시에도 시세 활성/거래소 라이선스와 별도 검증 필요.
- 관련 문서: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
  https://fred.stlouisfed.org/docs/api/fred/series_observations.html


## v0.3.0 개발 내역
- 데이터 수집 안정화: 429 및 일시적 HTTP 오류 3회 제한 재시도, Retry-After 존중, 80개씩 독립 배치, 실패 배치/일봉 수집 상태 분리, 30분 일봉 재시도 간격, 수집 이력 30일 보관.
- 기본 신규 설정 history_days=390 (기존 config.json이 설정을 덮어쓰면 유지). 시세·일봉 수집 출처, 관측일, 수집 시각을 저장. 시장 랭킹·테마 평균은 최신 보유 날짜의 관측 수 최다 출처를 선택하여 날짜·피드 혼합을 방지. 공식 거래일/장시간은 아직 검증하지 않음.
- 브라우저 직접 CSV 가져오기 (데이터 연결 메뉴, 최대 10 MB); 로컬 API만 사용, cross-origin POST 제한. CSV는 사용자 권한 자료, 동일 티커·일자를 덮어쓰므로 기존 DB 백업 권장.
- 종목 차트 OHLC 캔들/라인, MA20, 거래량, 20/60/252 일봉 범위, 포인터 OHLCV 읽기. 실제 제공된 이력만 그리며 데이터가 부족할 수 있음.
- 기술 팩터 정렬 화면: 1/5/20/60/120/252 일봉 수익률, MA20/50/200 계산, RSI14·ATR14 (Wilder), 20일 연율 로그변동성 및 MA20 대비 거리. 기술적 분석은 과거 자료를 기준으로 하며 투자 권유가 아님.
- 돈치안 돌파 검증: 신호 종가 > 직전 N일 최고가, 다음 일봉 시가 진입, H일째 종가 청산, 편도 비용 bps 적용. 거래별 평균/중앙값/승률/최대·최소 및 최근 2000건. 중복 포지션 제거, 혼합 또는 미기록 출처 일봉은 제외. Alpaca 당일 미완성 일봉 방지 위해 UTC 당일 관측 제외. 데이터 공백, 기업행위, 상장폐지, 생존편향, 주문체결 및 유동성 미검증. 실제 포트폴리오 성과가 아닌 단순 거래 표본 통계.
- 기존 v0.2 DB 구조 호환: 새 테이블만 추가. 이전 bars에는 출처가 기록되지 않았으므로 백테스트에서 제외; 새 API 일봉 또는 승인된 CSV를 다시 가져오면 출처 기록. 버전 폴더별 DB 기본 분리.
- quant.py: 지표·백테스트·데이터 품질 계산. 브라우저 렌더링과 외부 인증 API 검증은 아직 완료되지 않았음.


## v0.4.0 운영형 기능
- 연결 설정 화면에서 Alpaca (Paper/Live API, 조회 전용), IEX/SIP/delayed SIP, FRED, Reddit, Instagram 키 입력/삭제. 자격 증명은 사용자 홈 .hermes/settings.json (HERMES_PRIVATE_DIR로 변경 가능)에 저장되며 프로젝트/Drive 업로드 대상이 아니다. 브라우저에는 키 자체를 반환하지 않는다. 환경변수는 저장값보다 우선하고 legacy config.json은 별도로 관리해야 한다. 외부 공개용 인증 시스템이 아닌 개인 localhost 기능이다.
- Alpaca 공식 active US equity assets API에서 미국 상장 증권 목록 검색. 거래소 OTC 제외, ETF·우선주·기타 증권 포함 가능. 활성 상장 상태는 공급자 기준이고 상장폐지 이력 전수 검증이 아님. 선별 핵심 테마 469개 기본, "활성 상장 증권 순환 수집" 모드를 선택하면 매 회 추가 40~1000개씩 순환. 시장 전체를 동일 시각에 관측한 것이 아니며 일봉 이력은 핵심 목록 위주. 많은 종목의 시세/재배포는 별도 권한 및 비용 가능. 시장 순환 수집을 켜기 전 API 한도를 확인해야 함.
- Alpaca 거래 시간 clock/calendar 조회, 별도 마지막 체결가 및 시각, UTC/NY 실제 거래일에 따른 정규/프리/애프터 구분. 타임존 DB가 없으면 판별 불가이며 Windows에서 필요시 Python tzdata(선택) 설치. 일봉과 체결가는 서로 다른 값, 장외 거래량·전일 종가 기준의 완전한 독립 집계 아님.
- FRED 공개 CSV 다운로드 방식으로 키 없이 시계열 수집 시도 (API 키를 입력하면 정식 API 사용). 각 지표별 배포/재이용 조건 확인. BLS 공개 iCal의 경제지표 발표 일정 수집 및 원문 시각/시간대 표시. 기업 실적/배당 예상일은 미제공.
- 테마 순환: 5/20/60/120/252일 공동 시작/종료 일봉의 동일가중 수익률 및 SPY 대비 %p, 관측 범위, 상승 비율. 출처 불명/혼합 시계열 제외. 자금 순유입 금액은 아님.
- 뉴스 이후 관측 움직임: 뉴스 UTC 일자 이후 최초 관측 일봉의 시가→종가 수익률, 티커/뉴스일 중복 제거, 7일 이내 표본, 직접 인과 효과 아님.
- 브라우저의 POST 설정은 같은 origin 및 세션 토큰을 요구, Host 제한. 실제 인터넷 API 및 상업 데이터 라이선스는 본인 계정에서 검증 필요.
- 공식 문서: https://docs.alpaca.markets/us/reference/get-v2-assets-1 , https://docs.alpaca.markets/us/reference/legacyclock , https://www.bls.gov/help/hlpiCAL.htm , https://fred.stlouisfed.org/help/data/downloading/using-the-download-data-link/
- 현재 UI 구성 및 API 오프라인 검증, 공급자 응답 샘플 검증. 실제 브라우저 렌더링 및 공개 운영/계약/대규모 부하 검증은 완료되지 않음.

- Windows 시작 시 기본 7310번 포트가 이미 사용 중이면 다음 20개 포트를 검사하고 실제 바인딩된 주소를 자동 실행한다.
- 기존 데이터는 먼저 복사/백업: python server.py --db "기존 DB 경로" --backup "새 백업 경로.sqlite". 새 경로가 존재하면 덮어쓰지 않는다. 이후 python server.py --db "새 백업 경로.sqlite" --open 으로 새 복사본을 이용한다. SQLite DB는 Google Drive 동기화 중 동시 실행을 피하고 가능하면 로컬 디스크에 둔다.


## v0.4.1 — 무료 공개 API로 대체
- X API 호출, X 설정 키/검색, X 원문 탐색 버튼 제거. 기존 개인 설정은 X 키를 무시하며 새 설정 저장 시 개인 설정의 X 항목도 제거한다. 기존 DB에 X 글이 있더라도 삭제하지 않고 현재 피드·레이더·연구에서 제외한다.
- Bluesky public AppView 검색, Mastodon.social 공개 해시태그 타임라인, Hacker News Algolia 검색, GDELT DOC 2.0 온라인 뉴스 기사 검색을 연결. 키 없이 읽기 시도. Bluesky API는 공개 검색 인증 정책, Mastodon은 인스턴스 설정, 모두 속도 제한·정책 변경으로 실패할 수 있으며 연결 실패 상태 표시. HN은 기술/스타트업 중심, GDELT는 뉴스 (커뮤니티 아님).
- 기본 15분 별도 수집 주기 (최소 5분), 설정에서 각각 사용 여부 변경 가능. config.example.json의 public_refresh_seconds, bluesky_queries, mastodon_tags, hackernews_queries, gdelt_queries 편집 가능. 401/403/429 뒤 같은 소스의 추가 쿼리 중단. 기사 제목·원문 링크 및 공개 커뮤니티의 짧은 텍스트를 저장하며 본문 수집/유료벽 우회 없음.
- GDELT의 seendate는 기사 발견 시각으로 표시하며 발행 시각이 아니므로 뉴스 이후 움직임 연구에서 제외. 동일 URL에 이미 발행시각 기반 뉴스가 있으면 보존.
- 출처별 접근/보관·삭제·상업적 재배포 및 원저작물 권리 조건 확인 필요. 무료 공개 API 사용 가능성과 상용 재배포 허가는 별개. 공급자 API 실제 연결은 이 실행 환경에서 미검증, 응답 형태 및 수집/저장/검색 경로는 오프라인 테스트를 통과했다.
