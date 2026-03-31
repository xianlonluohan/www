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


def markdown2pdf(input, output="test.pdf", encoding="utf-8", savehtml=False):
    """
    将 Markdown 文件转换为 PDF。
    使用 Playwright 加载渲染后的 HTML，修复表情符号、目录锚点、iframe 视频、引用块颜色等。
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

    # 5. 读取 CSS 并构建完整 HTML
    css_path = os.path.join(os.path.dirname(__file__), "markdown.css")
    with open(css_path, encoding="utf-8") as f:
        css_content = f.read()

    # 额外样式确保图片和链接在 PDF 中正常显示，并移除打印时的 body 边距（由 PDF margin 控制）
    extra_style = """
        .markdown-body blockquote {
            border-left-color: #0366d6 !important;
        }
        a img {
            border: none;
        }
        @media print {
            body {
                margin: 0 !important;
                padding: 0 !important;
            }
            a {
                text-decoration: none;
                color: #0366d6;
            }
        }
    """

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
        {extra_style}
        .markdown-body pre code {{
            white-space: pre-wrap !important;
            word-break: break-all;
        }}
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

            # 生成 PDF：A4 纸张，上下边距 20mm，左右边距 5mm
            page.pdf(
                path=output,
                format="A4",
                print_background=True,
                margin={
                    "top": "20mm",
                    "bottom": "20mm",
                    "left": "5mm",
                    "right": "5mm",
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


if __name__ == "__main__":
    markdown2pdf("example.md", "test2.pdf", savehtml=True)
    print("完成")
