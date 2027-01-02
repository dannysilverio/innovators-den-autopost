"""Renders assets/tiktok_follow.jpg, the slide crosspost.py adds to the end of every TikTok carousel.

TikTok gives no clickable bio link to small personal accounts, so the slide spells out the handle to
follow and the address to type. Rerun only when the wording changes:
  python tiktok_follow.py [path/to/anton.woff2]
"""
import base64, pathlib, sys
from PIL import Image
from playwright.sync_api import sync_playwright
import render as R

INNER = f"""<div class='body cta'><img src='{R.FULL}' style='width:300px'>
<h1 style='font-size:118px'>NEW YORK STORIES,<br><em>EVERY DAY.</em></h1>
<div class='cmt' style='font-size:44px;letter-spacing:.02em;margin-top:56px;padding:24px 44px'>FOLLOW @theinnovatorsden</div>
<p style='margin-top:64px;font-size:38px'>Get the stories first, free. Sign up at</p>
<p style='margin-top:12px;font-size:54px;font-weight:900;color:#FFE600'>theinnovatorsden.net/join</p>
<div class='fubu'>FOR US. BY US.</div></div>"""

if __name__ == "__main__":
    page = R.page(INNER, wm=False)
    if len(sys.argv) > 1:
        f = base64.b64encode(pathlib.Path(sys.argv[1]).read_bytes()).decode()
        page = page.replace("*{box-sizing", "@font-face{font-family:Anton;src:url(data:font/woff2;base64," + f + ")}*{box-sizing", 1)
        page = page.replace("@import url('https://fonts.googleapis.com/css2?family=Inter:wght@500;600;800;900&family=Anton&display=block');", "")
    out = R.HERE / "assets/tiktok_follow.png"
    with sync_playwright() as p:
        try: b = p.chromium.launch()
        except Exception: b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
        pg = b.new_page(viewport={"width": R.W, "height": R.H})
        pg.set_content(page); pg.wait_for_timeout(800); pg.screenshot(path=str(out)); b.close()
    Image.open(out).convert("RGB").save(out.with_suffix(".jpg"), quality=92); out.unlink()
