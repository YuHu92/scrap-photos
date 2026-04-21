"""
Cafe24 쇼핑몰 상품 스크래퍼 (dailygongam.com 등)
사용법: python scraper.py --output ./output [--url https://example.com] [--cate 42] [--delay 1.0] [--limit 0]
"""

import argparse
import asyncio
import re
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
import aiofiles
from playwright.async_api import async_playwright, Page


BASE_URL = "https://dailygongam.com"
ALL_PRODUCTS_URL = f"{BASE_URL}/product/list.html?cate_no=42"
FORBIDDEN_CHARS = r'[\\/:*?"<>|]'


def sanitize_folder_name(name: str) -> str:
    sanitized = re.sub(FORBIDDEN_CHARS, "", name.replace("\n", " ").replace("\r", "")).strip()
    return sanitized or "unnamed_product"


def get_unique_folder_name(base: Path, name: str) -> Path:
    candidate = base / name
    if not candidate.exists():
        return candidate
    counter = 2
    while True:
        candidate = base / f"{name}_{counter}"
        if not candidate.exists():
            return candidate
        counter += 1


def normalize_url(url: str) -> str:
    """프로토콜 상대 URL을 https로 변환"""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return BASE_URL + url
    return url


CONTENT_TYPE_EXT = {
    "image/gif": ".gif",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
}

GIF_MAGIC = b"GIF8"
WEBP_MAGIC = b"RIFF"
WEBP_ANIM = b"ANIM"


def is_animated(data: bytes) -> bool:
    """GIF 또는 애니메이션 WebP 여부 판별"""
    if data[:4] == GIF_MAGIC:
        return True
    if data[:4] == WEBP_MAGIC and b"WEBP" in data[:12] and WEBP_ANIM in data[:50]:
        return True
    return False


async def download_file(
    session: aiohttp.ClientSession,
    url: str,
    dest: Path,
    retries: int = 3,
) -> Path | None:
    """파일 다운로드. magic bytes 기반 확장자 보정 후 저장 경로 반환."""
    url = normalize_url(url)
    for attempt in range(1, retries + 1):
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    # magic bytes 우선, 그 다음 Content-Type
                    if data[:4] == GIF_MAGIC:
                        real_ext = ".gif"
                    elif data[:4] == WEBP_MAGIC and b"WEBP" in data[:12]:
                        real_ext = ".webp"
                    else:
                        ct = resp.headers.get("Content-Type", "").split(";")[0].strip()
                        real_ext = CONTENT_TYPE_EXT.get(ct)
                    if real_ext and dest.suffix.lower() != real_ext:
                        dest = dest.with_suffix(real_ext)
                    async with aiofiles.open(dest, "wb") as f:
                        await f.write(data)
                    return dest
        except Exception:
            if attempt < retries:
                await asyncio.sleep(1)
    return None


async def get_all_product_urls(page: Page) -> list[str]:
    """전체 상품 페이지를 순회하며 상품 URL 수집"""
    product_urls: set[str] = set()
    page_num = 1

    while True:
        list_url = f"{ALL_PRODUCTS_URL}&page={page_num}"
        await page.goto(list_url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(1000)

        links: list[str] = await page.eval_on_selector_all(
            "a[href*='product_no=']",
            "els => els.map(e => e.href)",
        )
        new_urls = {link for link in links if "detail.html" in link}

        if not new_urls:
            break

        product_urls.update(new_urls)
        print(f"  페이지 {page_num}: {len(new_urls)}개 수집 (누적 {len(product_urls)}개)")

        # 다음 페이지 링크 확인
        next_page_exists: bool = await page.evaluate(
            f"""() => {{
                const links = document.querySelectorAll('a');
                return Array.from(links).some(a => a.href.includes('page={page_num + 1}'));
            }}"""
        )
        if not next_page_exists:
            break
        page_num += 1

    return list(product_urls)


EXCLUDE_PATTERNS = (
    "/images/banner/",
    "/_wp/",
    "/board/",
    "/i/adsct",
    "/web/product/small/",
    "/web/product/extra/",
)


def is_product_image(path: str) -> bool:
    return not any(excl in path.lower() for excl in EXCLUDE_PATTERNS)


async def get_product_info(page: Page, url: str) -> dict:
    """상품 상세 페이지에서 이름·썸네일·상세이미지·GIF URL 추출"""
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(1500)

    # 상품명 — Cafe24 공통 선택자 우선순위 순
    name = ""
    for selector in [
        ".headingTextStyle",
        "h2.name",
        "#product_name",
        ".product_name",
        ".xans-product-detail h2",
        "h2",
        "h1",
    ]:
        try:
            el = await page.query_selector(selector)
            if el:
                text = (await el.inner_text()).strip()
                if text:
                    name = text
                    break
        except Exception:
            continue

    if not name:
        m = re.search(r"product_no=(\d+)", url)
        name = f"product_{m.group(1)}" if m else "unnamed"

    # 썸네일: /web/product/big/ 패턴
    thumb_raw: list[str] = await page.eval_on_selector_all(
        "img[src*='/web/product/big/']",
        "els => els.map(e => e.src)",
    )
    thumb_urls = list(dict.fromkeys(normalize_url(s) for s in thumb_raw))

    # 상세이미지 + GIF: #prdDetail 컨테이너 내 이미지만
    detail_raw: list[str] = await page.eval_on_selector_all(
        "#prdDetail img[src]",
        "els => els.map(e => e.src)",
    )

    detail_img_urls: list[str] = []
    gif_urls: list[str] = []
    seen: set[str] = set()

    for src in detail_raw:
        src = normalize_url(src)
        if src in seen:
            continue
        path = urlparse(src).path.lower()
        if not is_product_image(path):
            continue
        seen.add(src)
        if path.endswith(".gif"):
            gif_urls.append(src)
        else:
            detail_img_urls.append(src)

    return {
        "name": name,
        "thumb_urls": thumb_urls,
        "detail_img_urls": detail_img_urls,
        "gif_urls": gif_urls,
    }


async def main(output: str, delay: float, limit: int = 0, base_url: str = "https://dailygongam.com", cate: int = 42):
    global BASE_URL, ALL_PRODUCTS_URL
    BASE_URL = base_url.rstrip("/")
    ALL_PRODUCTS_URL = f"{BASE_URL}/product/list.html?cate_no={cate}"

    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)

    failed_log: list[str] = []
    success_count = 0
    fail_count = 0

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )

        # 1단계: 상품 URL 수집
        nav_page = await context.new_page()
        print("상품 URL 수집 중...")
        product_urls = await get_all_product_urls(nav_page)
        await nav_page.close()

        if limit:
            product_urls = product_urls[:limit]
        total = len(product_urls)
        print(f"\n총 {total}개 상품 스크래핑 시작...\n")

        async with aiohttp.ClientSession() as session:
            for idx, url in enumerate(product_urls, 1):
                page = await context.new_page()
                try:
                    info_page_preview = re.search(r"product_no=(\d+)", url)
                    preview_id = info_page_preview.group(1) if info_page_preview else "?"
                    print(f"[{idx}/{total}] product_no={preview_id} 처리 중...", end=" ", flush=True)

                    info = await get_product_info(page, url)
                    name = sanitize_folder_name(info["name"])
                    print(name)

                    folder = get_unique_folder_name(output_dir, name)
                    folder.mkdir(parents=True, exist_ok=True)

                    for i, img_url in enumerate(info["thumb_urls"], 1):
                        ext = Path(urlparse(img_url).path).suffix or ".jpg"
                        dest = folder / f"thumb_{i:02d}{ext}"
                        if not await download_file(session, img_url, dest):
                            failed_log.append(f"{name} | thumb | {img_url}")

                    gif_counter = len(info["gif_urls"]) + 1
                    for i, img_url in enumerate(info["detail_img_urls"], 1):
                        ext = Path(urlparse(img_url).path).suffix or ".jpg"
                        dest = folder / f"detail_{i:02d}{ext}"
                        saved = await download_file(session, img_url, dest)
                        if not saved:
                            failed_log.append(f"{name} | detail | {img_url}")
                        elif is_animated(saved.read_bytes()[:50]):
                            # 애니메이션(GIF/WebP)이면 gif_ 프리픽스로 변경
                            new_dest = folder / f"gif_{gif_counter:02d}{saved.suffix}"
                            saved.rename(new_dest)
                            gif_counter += 1

                    for i, gif_url in enumerate(info["gif_urls"], 1):
                        dest = folder / f"gif_{i:02d}.gif"
                        if not await download_file(session, gif_url, dest):
                            failed_log.append(f"{name} | gif | {gif_url}")

                    screenshot_path = folder / "detail_screenshot.png"
                    await page.screenshot(path=str(screenshot_path), full_page=True)

                    success_count += 1
                    await asyncio.sleep(delay)

                except Exception as e:
                    failed_log.append(f"PRODUCT_ERROR | {url} | {e}")
                    fail_count += 1
                    print(f"  [실패] {e}")
                finally:
                    await page.close()

        await browser.close()

    # 실패 로그 저장
    if failed_log:
        failed_path = output_dir / "failed_downloads.txt"
        async with aiofiles.open(failed_path, "w", encoding="utf-8") as f:
            await f.write("\n".join(failed_log))
        print(f"\n실패 목록 저장: {failed_path}")

    print(f"\n완료. 성공: {success_count}개 / 실패: {fail_count}개 / 전체: {total}개")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cafe24 쇼핑몰 상품 스크래퍼")
    parser.add_argument("--output", required=True, help="저장할 폴더 경로")
    parser.add_argument("--url", default="https://dailygongam.com", help="쇼핑몰 기본 URL (기본값: https://dailygongam.com)")
    parser.add_argument("--cate", type=int, default=42, help="전체 상품 카테고리 번호 (기본값: 42)")
    parser.add_argument("--delay", type=float, default=1.0, help="요청 간격(초), 기본값 1.0")
    parser.add_argument("--limit", type=int, default=0, help="스크래핑할 상품 수 제한 (0=전체)")
    args = parser.parse_args()

    asyncio.run(main(args.output, args.delay, args.limit, args.url, args.cate))
