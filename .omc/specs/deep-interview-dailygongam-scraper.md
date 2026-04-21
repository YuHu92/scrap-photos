# Deep Interview Spec: dailygongam.com 상품 스크래퍼

## Metadata
- Interview ID: dailygongam-scraper-2026-04-21
- Rounds: 14
- Final Ambiguity Score: 4.1%
- Type: greenfield
- Generated: 2026-04-21
- Threshold: 5%
- Status: PASSED

## Clarity Breakdown
| Dimension | Score | Weight | Weighted |
|-----------|-------|--------|----------|
| Goal Clarity | 0.98 | 40% | 0.392 |
| Constraint Clarity | 0.95 | 30% | 0.285 |
| Success Criteria | 0.94 | 30% | 0.282 |
| **Total Clarity** | | | **0.959** |
| **Ambiguity** | | | **4.1%** |

## Goal
`https://dailygongam.com/` 의 전체 상품 목록을 순회하며, 각 상품의 썸네일 이미지·상세페이지 이미지·GIF·전체 스크린샷을 상품명 폴더에 누락 없이 저장한다. 텍스트는 저장하지 않는다.

## Target Site
- URL: https://dailygongam.com/
- 플랫폼: Cafe24 (한국 이커머스)
- 로그인: 불필요 (퍼블릭 접근 가능)
- robots.txt: 전체 허용, 크롤 딜레이 없음
- 상품 URL 패턴: `/product/detail.html?product_no=XXXX`
- 페이지네이션: 번호 기반 (무한스크롤 아님)

## Constraints
- 언어: Python + Playwright
- 출력 경로: CLI 인자로 직접 지정 (예: `python scraper.py --output /path/to/dir`)
- 요청 간격: 기본 1초, 조정 가능
- 로그인 없이 동작해야 함
- 텍스트 데이터 저장 불필요 (이미지/GIF/스크린샷만)

## Non-Goals
- 로그인 필요 상품 처리
- 가격·텍스트·상품 메타데이터 저장
- DB 저장 (파일 시스템만)
- 특정 카테고리 필터링

## Folder Structure (per product)

```
{출력경로}/
└── {상품명}/                  ← 상품명 그대로 (OS 금지 문자만 자동 제거)
    ├── thumb_01.jpg           ← 대표 썸네일 이미지들
    ├── thumb_02.jpg
    ├── detail_01.jpg          ← 상세페이지 내 이미지들
    ├── detail_02.jpg
    ├── gif_01.gif             ← 움짤 (GIF)
    └── detail_screenshot.png  ← 상세페이지 전체 스크린샷
```

## Acceptance Criteria
- [ ] 사이트 전체 상품 목록 페이지를 순회하여 모든 상품 URL 수집
- [ ] 각 상품에 대해 상품명 폴더 생성 (OS 금지 문자 제거)
- [ ] 동일 상품명 존재 시 `상품명_2`, `상품명_3` 형태로 자동 번호 부여
- [ ] 대표 썸네일 이미지 → `thumb_NN.jpg` 형태로 저장
- [ ] 상세페이지 내 이미지 → `detail_NN.jpg` 형태로 저장
- [ ] GIF → `gif_NN.gif` 형태로 저장
- [ ] 상세페이지 전체 스크린샷 → `detail_screenshot.png` 저장
- [ ] 다운로드 실패 시 3회 재시도 후 스킵, `failed_downloads.txt`에 기록
- [ ] 텍스트/HTML 저장 없음
- [ ] CLI 인자 `--output` 으로 저장 경로 지정 가능

## Technical Context

### Site Architecture (Cafe24)
- 상품 목록: `/product/list.html?cate_no=XXX` 또는 전체 목록 페이지
- 상품 상세: `/product/detail.html?product_no=XXXX`
- 번호 기반 페이지네이션 (첫 페이지 / 이전 / 번호 / 다음 / 마지막)
- Vanilla JS 렌더링 (Playwright 필요)

### Why Playwright
- 상세페이지 전체 스크린샷 캡처 필요 (`page.screenshot(full_page=True)`)
- JS 렌더링 후 이미지 URL 수집

## Ontology (Key Entities)

| Entity | Type | Fields | Relationships |
|--------|------|--------|---------------|
| Site | external system | base_url, platform | has many ProductListings |
| ProductListing | core domain | url, page_number | has many ProductDetails |
| ProductDetail | core domain | product_no, name, url | has many MediaAssets |
| MediaAsset | supporting | type(thumb/detail/gif/screenshot), url, filename | belongs to ProductDetail |
| ProductFolder | supporting | path, name, sanitized_name | contains MediaAssets |

## Interview Transcript (Summary)
<details>
<summary>14 rounds</summary>

| Round | Q | A |
|-------|---|---|
| 1 | 어떤 사이트? | https://dailygongam.com/ |
| 2 | 스크래핑 범위? | 사이트 전체 상품 |
| 3 | 저장 방식? | 상품별 폴더, 그 안에 이미지/움짤/상세페이지 |
| 4 | 로그인 필요? | 불필요 |
| 5 | 성공 기준? | 상품명 폴더 생성 + 모든 파일 누락 없이 존재 |
| 6 | 상세페이지 형식? | 이미지 전부 + 상세페이지 자체를 JPG/PNG로 (스크린샷) |
| 7 | 언어/환경? | Python + Playwright |
| 8 | 다운로드 실패 처리? | 3회 재시도 → 스킵 → 로그 기록 |
| 9 | 저장 경로? | CLI 인자로 직접 지정 |
| 10 | 폴더명 특수문자? | 상품명 그대로 (OS 금지 문자 자동 제거) |
| 11 | 요청 속도? | 사이트 확인 결과 차단 없음, 1초 기본값 |
| 12 | 중복 상품명? | 번호 추가 (_2, _3) |
| 13 | 폴더 내부 구조? | 단일 플랫 구조 (서브폴더 없음) |
| 14 | 파일명 규칙? | 종류+순번 (thumb_01, detail_01, gif_01) |
</details>
