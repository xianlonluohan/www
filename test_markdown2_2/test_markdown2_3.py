import os
import re
from markdown import markdown
from pymdownx import superfences
from pymdownx.emoji import gemoji, to_alt
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup


def slugify_unicode(value, separator="-"):
    """
    将标题转换为 HTML 锚点 ID，保留中文和字母数字，其余字符转为短横线。
    示例：'变通' -> '变通'，'My Great Heading' -> 'my-great-heading'
    """
    if not value:
        return ""
    value = re.sub(r"[^\w\u4e00-\u9fff]+", separator, value.strip())
    return value.strip(separator).lower()


def process_iframe(iframe):
    """将 iframe 标签转换为带预览图的可点击链接（仅图片，无文字）"""
    src = iframe.get("src")
    if not src:
        iframe.decompose()
        return

    img_url = None
    # 1. YouTube
    youtube_match = re.search(
        r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/)([a-zA-Z0-9_-]{11})",
        src,
    )
    if youtube_match:
        video_id = youtube_match.group(1)
        img_url = f"https://img.youtube.com/vi/{video_id}/0.jpg"
    # 2. Bilibili（使用 Base64 占位图，保证显示）
    elif "bilibili.com" in src:
        img_url = 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 112"%3E%3Crect width="200" height="112" fill="%233366cc"/%3E%3Ctext x="100" y="56" text-anchor="middle" dy=".3em" fill="white"%3EB站视频%3C/text%3E%3C/svg%3E'
    else:
        # 默认灰色占位图
        img_url = 'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 112"%3E%3Crect width="200" height="112" fill="%23dddddd"/%3E%3Ctext x="100" y="56" text-anchor="middle" dy=".3em" fill="%23999"%3E视频%3C/text%3E%3C/svg%3E'

    # 创建链接容器
    a = BeautifulSoup("", "html.parser").new_tag("a", href=src, target="_blank")
    # 图片
    img = BeautifulSoup("", "html.parser").new_tag("img", src=img_url, alt="视频预览")
    img["style"] = (
        "max-width: 100%; height: auto; display: block; margin: 0 auto; border-radius: 4px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);"
    )
    a.append(img)

    # 替换原 iframe
    iframe.replace_with(a)


def add_watermark(page, text="emakefun"):
    """向页面添加中心大水印（半透明、旋转、不可点击）"""
    page.evaluate(
        f"""
        (function() {{
            const watermark = document.createElement('div');
            watermark.textContent = '{text}';
            watermark.style.position = 'fixed';
            watermark.style.top = '50%';
            watermark.style.left = '50%';
            watermark.style.transform = 'translate(-50%, -50%) rotate(-40deg)';
            watermark.style.fontSize = '150px';
            watermark.style.fontFamily = 'Arial, sans-serif';
            watermark.style.color = 'rgba(128, 128, 128, 0.1)';
            watermark.style.pointerEvents = 'none';
            watermark.style.zIndex = '9999';
            watermark.style.whiteSpace = 'nowrap';
            document.body.appendChild(watermark);
        }})();
    """
    )


def markdown2pdf(
    input, output="test.pdf", encoding="utf-8", savehtml=False, watermark=True
):
    """
    将 Markdown 文件转换为 PDF。
    使用 Playwright 加载渲染后的 HTML，修复表情符号、目录锚点、iframe 视频、引用块颜色等。
    可选添加水印（默认开启）。
    """
    # 1. 读取 Markdown 内容
    with open(input, encoding=encoding) as f:
        text = f.read()

    # 2. 配置 Markdown 扩展
    extensions = [
        "toc",
        "extra",
        "mdx_math",
        "markdown_checklist.extension",
        "pymdownx.magiclink",
        "pymdownx.caret",
        "pymdownx.superfences",
        "pymdownx.betterem",
        "pymdownx.mark",
        "pymdownx.highlight",
        "pymdownx.tasklist",
        "pymdownx.tilde",
        "pymdownx.emoji",
        "attr_list",
    ]
    extension_configs = {
        "mdx_math": {"enable_dollar_delimiter": True},
        "pymdownx.superfences": {
            "custom_fences": [
                {
                    "name": "mermaid",
                    "class": "mermaid",
                    "format": superfences.fence_div_format,
                }
            ]
        },
        "pymdownx.highlight": {
            "linenums": False,
        },
        "pymdownx.tasklist": {
            "clickable_checkbox": True,
        },
        "pymdownx.emoji": {
            "emoji_index": gemoji,
            "emoji_generator": to_alt,
        },
        "toc": {
            "slugify": slugify_unicode,
            "permalink": "",
        },
    }

    title = ".".join(os.path.basename(input).split(".")[:-1])

    # 3. Markdown 转 HTML
    html_body = markdown(
        text,
        output_format="html",
        extensions=extensions,
        extension_configs=extension_configs,
    )

    # 4. 使用 BeautifulSoup 进行后处理
    soup = BeautifulSoup(html_body, "html.parser")

    # 为没有 id 的标题添加 id（用于目录跳转）
    for header in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        if not header.get("id"):
            header["id"] = slugify_unicode(header.get_text())

    # 修正手动目录链接（使锚点匹配）
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.startswith("#") and len(href) > 1:
            target = href[1:]
            if not soup.find(id=target):
                slug_target = slugify_unicode(target)
                if soup.find(id=slug_target):
                    a["href"] = f"#{slug_target}"

    # 处理 iframe（替换为带预览图的链接）
    for iframe in soup.find_all("iframe"):
        process_iframe(iframe)

    # 处理图片尺寸（如果存在 width/height 属性，转为 style）
    for img in soup.find_all("img"):
        style_parts = []
        if img.get("width"):
            style_parts.append(f"width: {img['width']}px;")
            del img["width"]
        if img.get("height"):
            style_parts.append(f"height: {img['height']}px;")
            del img["height"]
        if style_parts:
            existing = img.get("style", "")
            img["style"] = existing + " " + " ".join(style_parts)

    html_body = str(soup)

    # 5. 读取 CSS 并构建完整 HTML（所有样式已内置于 CSS 文件）
    css_path = os.path.join(os.path.dirname(__file__), "markdown.css")
    with open(css_path, encoding="utf-8") as f:
        css_content = f.read()

    full_html = f"""<!DOCTYPE html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, minimal-ui">
    <title>{title}</title>
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex/dist/katex.min.css" crossorigin="anonymous">
    <script src="https://unpkg.com/mermaid@8.7.0/dist/mermaid.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/katex/dist/katex.min.js" crossorigin="anonymous"></script>
    <script src="https://cdn.jsdelivr.net/npm/katex/dist/contrib/mathtex-script-type.min.js" defer></script>
    <style>
        {css_content}
    </style>
</head>
<body>
    <article class="markdown-body">
        {html_body}
    </article>
</body>
</html>"""

    # 6. 保存中间 HTML
    if savehtml:
        html_path = input.replace(".md", ".html")
        with open(html_path, "w", encoding=encoding) as f:
            f.write(full_html)
        print(f"中间 HTML 已保存: {html_path}")
    else:
        base_dir = os.path.dirname(os.path.abspath(input))
        html_path = os.path.join(base_dir, f"~temp_{os.path.basename(input)}.html")
        with open(html_path, "w", encoding=encoding) as f:
            f.write(full_html)

    # 7. 使用 Playwright 生成 PDF
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_default_timeout(30000)
            page.goto(
                f"file://{os.path.abspath(html_path)}", wait_until="domcontentloaded"
            )
            page.wait_for_selector(".markdown-body", timeout=10000)

            # 等待所有图片加载完成
            page.wait_for_function(
                """
                () => {
                    const imgs = Array.from(document.querySelectorAll('img'));
                    return Promise.all(imgs.map(img => {
                        if (img.complete) return true;
                        return new Promise(resolve => { img.onload = resolve; img.onerror = resolve; });
                    }));
                }
            """,
                timeout=15000,
            )
            page.wait_for_timeout(1000)

            # 添加水印（如果需要）
            if watermark:
                add_watermark(page, text="emakefun")

            page.pdf(
                path=output,
                format="A4",
                print_background=True,
                margin={
                    "top": "2cm",
                    "bottom": "2cm",
                    "left": "2cm",
                    "right": "2cm",
                },
            )
            browser.close()
        print(f"PDF 生成成功: {output}")
    except Exception as e:
        print(f"PDF 生成失败: {e}")
        raise
    finally:
        if not savehtml and os.path.exists(html_path):
            os.remove(html_path)


markdown2pdf("example.md", "test2.pdf", savehtml=True, watermark=True)
print("完成")