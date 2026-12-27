"""
Open many pages in an installed Eolie package and fail when it closes, hangs
or logs an error. For CI only: it uses the profile of whoever runs it.

    python3 tools/package_pages.py --pages 100 -- flatpak run io.eolie.Eolie

The scenarios in tools/exercise.py run Eolie's code on Ubuntu's WebKitGTK. The
Flatpak and the snap bring another WebKitGTK and start its processes in another
way, so this runs the real package. Every page is on a loopback address of its
own (127.0.0.2, 127.0.0.3...). WebKit gives another site another process, and
starting that process is what failed in 0.13.2 (MAINTAINER_NOTES, note 91).
"""
import argparse
import http.server
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

BAD = (r"Traceback|AttributeError|Gtk-CRITICAL|core dumped|failed to receive|"
       # A Flatpak whose page processes start without WebKit's sandbox
       r"spawned without a sandbox")
PAGE = """<!doctype html><html lang="en"><head><title>Page %(n)d</title></head>
<body><h1>Page %(n)d</h1>%(body)s<script>
addEventListener("load", function() {
  requestAnimationFrame(function() { setTimeout(function() {
    fetch("/loaded/%(n)d").then(function() { %(then)s });
  }, 50); });
});
</script></body></html>"""


def languages():
    """
        Text in 340 languages, like the front page of www.wikipedia.org
    """
    codes = [a + b for a in "abcdefghijklmnopqrst" for b in "abcdefghijklmnopq"]
    fonts = ("-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Lato, "
             "Helvetica, Arial, sans-serif")
    return "<style>body { font-family: %s; }</style>" % fonts + "".join(
        "<p lang='%s'><b>Text</b> <i>\u0442\u0435\u043a\u0441\u0442</i> "
        "\u6587\u5b57 \u0646\u0635 \u0e02\u0e49\u0e2d</p>" % code
        for code in codes)


class Site:
    def __init__(self, pages):
        self.pages = pages
        self.asked = {}
        self.loaded = {}
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                kind, _, number = self.path.strip("/").partition("/")
                if kind not in ("page", "loaded") or not number.isdigit():
                    self.send_error(404)
                    return
                n = int(number)
                body = b"ok"
                if kind == "loaded":
                    site.loaded.setdefault(n, time.monotonic())
                else:
                    site.asked.setdefault(n, time.monotonic())
                    body = site.page(n).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def uri(self, n):
        return "http://127.0.0.%d:%d/page/%d" % (
            n + 1, self.server.server_port, n)

    def page(self, n):
        # The page after the last one has the languages, and ends the walk
        last = n > self.pages
        return PAGE % {
            "n": n, "body": languages() if last else "",
            "then": "" if last else "location.href = '%s';" % self.uri(n + 1)}


def page_processes():
    """
        Page processes of any WebKitGTK on this machine
    """
    found = set()
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                command = f.read().split(b"\0")[0]
        except OSError:
            continue
        if command.endswith(b"/WebKitWebProcess"):
            found.add(pid)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pages", type=int, default=100)
    parser.add_argument("--wait", type=float, default=30,
                        help="seconds a page may take")
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    if not 1 <= args.pages <= 250:
        parser.error("--pages goes from 1 to 250")
    if not os.environ.get("CI"):
        sys.exit("For CI only: it would open pages in your own profile.")

    site = Site(args.pages)
    problem = None
    processes = set()
    log = tempfile.TemporaryFile("w+")
    started = time.monotonic()
    app = subprocess.Popen(args.command + [site.uri(1)], stdout=log,
                           stderr=subprocess.STDOUT, start_new_session=True)
    last = args.pages + 1
    # The first start also sets up the profile and the content filters
    count, changed, allowed = 0, started, 90
    while last not in site.loaded:
        time.sleep(0.05)
        processes |= page_processes()
        now = time.monotonic()
        if len(site.loaded) != count:
            count, changed, allowed = len(site.loaded), now, args.wait
        if app.poll() is not None:
            problem = "Eolie ended (exit %s) after %d pages" % (
                app.returncode, count)
            break
        if now - changed > allowed:
            problem = "no new page for %d s after %d pages" % (allowed, count)
            break
    if problem is None:
        # A crash can come just after a page
        time.sleep(3)
        if app.poll() is not None:
            problem = "Eolie ended (exit %s) after the last page" % app.returncode
    if app.poll() is None:
        os.killpg(app.pid, signal.SIGTERM)
        try:
            app.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(app.pid, signal.SIGKILL)

    log.seek(0)
    text = log.read()
    retries = len(re.findall(r"flatpak-spawn failed", text))
    if problem is None and re.search(BAD, text):
        problem = "Eolie logged an error"
    if problem is None and len(processes) < args.pages / 2:
        problem = ("only %d page processes for %d pages: this did not test "
                   "what it should" % (len(processes), args.pages))

    lines = ["%s: %s" % (" ".join(args.command), problem or "all pages opened"),
             "- pages: %d of %d, %d page processes, %.0f s" % (
                 count, last, len(processes), time.monotonic() - started)]
    if last in site.loaded:
        # A known WebKitGTK bug (315135): told, not failed
        lines.append("- a page in 340 languages: %.1f s" % (
            site.loaded[last] - site.asked[last]))
    if retries:
        lines.append("- a page process had to be started again: %d times"
                     % retries)
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("\n".join(["### " + lines[0], ""] + lines[1:]) + "\n\n")
    if problem:
        print("--- Eolie's log\n" + text[-8000:])
    return 1 if problem else 0


if __name__ == "__main__":
    sys.exit(main())
