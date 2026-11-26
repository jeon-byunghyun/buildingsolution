# buildingsolution

- `index.html` : 기존 메인 페이지
- `economy/` : 경제·시장지표 페이지 (`indicators.js`가 없으면 가상 샘플로 표시)
- `scripts/fetch_indicators.py` : FRED / 한국은행 ECOS 지표 수집
- `.github/workflows/update-indicators.yml` : 평일 아침 자동 갱신

## 주소
https://buildingsolution.vercel.app/economy/

## 키 보관
ECOS 인증키는 파일에 쓰지 말고 저장소 Settings > Secrets and variables > Actions 에
`ECOS_KEY` 이름으로 등록합니다. (FRED 지표는 키가 필요 없습니다)

## 로컬에서 갱신
    set ECOS_KEY=발급받은키
    python scripts/fetch_indicators.py --out economy
