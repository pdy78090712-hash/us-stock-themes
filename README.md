# 미국 주식 테마별 시세판

GitHub Pages용 정적 웹사이트입니다.

- `index.html` — 시세판 페이지 (별표 관심 종목은 브라우저 `localStorage`에 저장)
- `data.json` — 지수·테마별 종목·ETF 시세 데이터
- `refresh_data.py` — Yahoo Finance에서 시세를 다시 받아 `data.json`을 갱신하는 스크립트

## 시세 갱신

```bash
python3 refresh_data.py
git add data.json && git commit -m "Update quotes" && git push
```

배포 주소: https://pdy78090712-hash.github.io/us-stock-themes/
