"""Print the Pinterest board ID for one of the Den's boards, read from its public page.

Usage: python board_id.py <board-slug>      e.g. python board_id.py guides-and-best-lists

Prints the numeric ID and exits 0, or prints "not found" and exits 1 if the board
does not exist yet (Pinterest serves a generic page with no board record).
"""
import re, sys, urllib.request

USER = "innovatorsden"


def board_id(slug):
    url = f"https://www.pinterest.com/{USER}/{slug}/"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    page = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    m = re.search(r'"boards":\{"(\d{15,20})":\{"node_id"', page)
    if not m:
        return None
    # make sure the record found is this board, not one embedded from elsewhere
    tail = page[m.start():m.start() + 6000]
    if f'"/{USER}/{slug}/"' not in tail and f"/{USER}/{slug}/" not in page:
        return None
    return m.group(1)


if __name__ == "__main__":
    bid = board_id(sys.argv[1])
    print(bid or "not found")
    sys.exit(0 if bid else 1)
