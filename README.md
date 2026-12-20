# AJD Partners Study Desk

주식 스터디 기록 사이트입니다. 주소: https://whysosary-dot.github.io/ajd-partners/

- `data.json` — 발표 종목, 펀드 편입 비중, 월별 투표 결과, 카카오톡 언급 종목
- `market.json`, `fund_history.json` — 평일 장 마감 후 자동 갱신 (`update.py`, `.github/workflows/update.yml`)

투자 권유가 아니라 스터디 복기용 기록입니다.

## 2027년 재시작 (2026-12-20 초기화)
- 발표 종목·펀드·투표·수익 기여도를 비우고 2027-01-04(기준가 100)부터 새로 기록합니다. 워치리스트(대화 언급 종목)는 그대로 둡니다.
- 2025년 기록은 `archive/2025/data.json`, `archive/2025/fund_history.json` 에 보관했습니다.
- 투표 결과·매매 내용은 `data.json` 의 `picks`, `fund`(asof·index_asof·holdings·cash_w·votes·realized)에 반영합니다. 형식은 `data.json` 의 note 참고.
