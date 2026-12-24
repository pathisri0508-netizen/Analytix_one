"""Build the mobile edition from the refined self-contained dashboard."""
import base64
import gzip
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parent
source = (root / "index.html").read_text(encoding="utf-8")


def replace_json_script(kind, transform):
    global source
    pattern = re.compile(r'(<script type="__bundler/' + kind + r'">)(.*?)(</script>)', re.S)
    match = pattern.search(source)
    if not match:
        raise ValueError("Missing bundle section: " + kind)
    value = transform(json.loads(match.group(2)))
    encoded = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    encoded = encoded.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    source = source[:match.start(2)] + encoded + source[match.end(2):]


def unpack_assets(manifest):
    for item in manifest.values():
        if item.get("compressed"):
            item["data"] = base64.b64encode(gzip.decompress(base64.b64decode(item["data"]))).decode()
            item["compressed"] = False
    return manifest


def mobile_template(template):
    old = "const OL = S.ollama || olKept || 'http://127.0.0.1:11434';"
    new = """const gateway = /^https?:$/.test(location.protocol);
const OL = gateway ? location.origin + '/ollama' : (S.ollama || olKept || 'http://127.0.0.1:11434');"""
    if old not in template:
        raise ValueError("Chat configuration not found")
    template = template.replace(old, new, 1)
    old = "result = await window.AXC.readXlsx(r.result, opt);"
    new = """let nativeZip = false;
        try { new DecompressionStream('deflate-raw'); nativeZip = true; } catch (e) {}
        if (nativeZip || !gateway) {
          result = await window.AXC.readXlsx(r.result, opt);
        } else {
          const params = new URLSearchParams();
          if (opt && opt.sheet) params.set('sheet', opt.sheet);
          if (opt && opt.row) params.set('row', opt.row);
          const response = await fetch('/xlsx?' + params, {
            method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: r.result
          });
          const data = await response.json();
          if (!response.ok) throw new Error(data.error || 'Could not read this workbook.');
          data.rows = data.rows.map(r => Object.assign(r.values, {n:r.n, zf:new Set(r.missing), unit:'row'}));
          result = data;
        }"""
    if old not in template:
        raise ValueError("Workbook reader not found")
    template = template.replace(old, new, 1)
    css = """<style>
@media(max-width:700px){
  html,body{overscroll-behavior-x:none}
  .import-settings select,.aip input,.aip textarea{font-size:16px}
  .import-settings select{min-height:46px}
  .import-summary{max-width:100%}
  .import-header{flex-wrap:wrap}
  .aip:not(.mn){height:min(660px,calc(var(--vv-height,100dvh) - 16px))}
  .aip{bottom:max(8px,var(--vv-bottom,0px))}
  .aif .bp{min-height:44px}
}
@supports(padding:env(safe-area-inset-bottom)){
  .app{padding-bottom:env(safe-area-inset-bottom)}
}
</style>"""
    template = template.replace("</helmet>", css + "</helmet>", 1)
    viewport = """<script>
if (window.visualViewport) {
  const updateViewport = () => {
    const v = window.visualViewport, root = document.documentElement;
    root.style.setProperty('--vv-height', v.height + 'px');
    root.style.setProperty('--vv-bottom', Math.max(0, window.innerHeight - v.height - v.offsetTop) + 'px');
  };
  window.visualViewport.addEventListener('resize', updateViewport);
  window.visualViewport.addEventListener('scroll', updateViewport);
  updateViewport();
}
</script>"""
    return template.replace("</head>", viewport + "</head>", 1).replace(
        'content="width=device-width, initial-scale=1"', 'content="width=device-width, initial-scale=1, viewport-fit=cover"', 1)


replace_json_script("manifest", unpack_assets)
replace_json_script("template", mobile_template)
(root / "Analytix_one_mobile.html").write_text(source, encoding="utf-8")
print("Built Analytix_one_mobile.html")
