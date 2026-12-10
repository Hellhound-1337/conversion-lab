"""Produce a local browser workstation atop the unmodified M04 original."""
import argparse
from pathlib import Path

import lab

ROOT=Path(__file__).absolute().parent


def render():
    html=lab.render(lab.analyze(lab.simulate()))
    controls=(ROOT/"workstation-controls.html").read_text(encoding="utf-8")
    script=(ROOT/"workstation.js").read_text(encoding="utf-8")
    if html.count("<h2>Conversion experiment</h2>")!=1 or not html.endswith("</body></html>"):
        raise RuntimeError("legacy page insertion point not found")
    html=html.replace("<h2>Conversion experiment</h2>",controls+"\n<h2>Original fixed synthetic experiment</h2>",1)
    html=html.replace("<title>M04 | Landing Page Conversion Lab</title>",
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; form-action 'none'; base-uri 'none'\">\n"
        "<title>M04 | Offline Conversion Workstation</title>",1)
    tail=f"<script>{script}</script></body></html>"
    return html[:-len("</body></html>")]+tail


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=Path("workstation.html"))
    args=p.parse_args()
    try:
        html=render()
        with args.output.open("x",encoding="utf-8",newline="\n") as output:
            output.write(html)
    except (OSError,RuntimeError) as exc:
        p.exit(2,f"M04 workstation: {exc}\n")
    print(f"Saved {args.output} (private fictional workstation).")


if __name__=="__main__":
    main()
