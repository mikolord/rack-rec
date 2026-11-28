#!/usr/bin/env python3
"""Builds web/app.js from web/src/*.jsx (Babel preset-react) and fetches React + hls.js into web/vendor.

    python build.py           # needs Node.js; installs Babel into web/node_modules on first run
"""
import glob, os, re, subprocess, sys, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, 'web')
REACT = '18.3.1'
HLS = '1.5.17'
VENDOR = {
    'react.production.min.js': f'https://unpkg.com/react@{REACT}/umd/react.production.min.js',
    'react-dom.production.min.js': f'https://unpkg.com/react-dom@{REACT}/umd/react-dom.production.min.js',
    'hls.min.js': f'https://unpkg.com/hls.js@{HLS}/dist/hls.min.js',            # live view in browsers without native HLS (Apache-2.0)
}


def sh(cmd):
    print('$', ' '.join(cmd))
    subprocess.run(cmd, cwd=WEB, check=True, shell=os.name == 'nt')


def main():
    os.makedirs(os.path.join(WEB, 'vendor'), exist_ok=True)
    for name, url in VENDOR.items():
        p = os.path.join(WEB, 'vendor', name)
        if not os.path.exists(p):
            print('download', url)
            urllib.request.urlretrieve(url, p)
    if not os.path.exists(os.path.join(WEB, 'node_modules', '@babel', 'cli')):
        sh(['npm', 'install', '--no-audit', '--no-fund', '--silent'])
    bundle = os.path.join(WEB, '.bundle.jsx')
    with open(bundle, 'w', encoding='utf-8', newline='\n') as out:
        for f in sorted(glob.glob(os.path.join(WEB, 'src', '*.jsx'))):
            out.write(f'\n/* ── {os.path.basename(f)} ── */\n')
            out.write(open(f, encoding='utf-8').read())
    sh(['npx', 'babel', '.bundle.jsx', '--presets=@babel/preset-react', '--minified', '--no-comments', '-o', 'app.js'])
    os.remove(bundle)
    print('ok:', os.path.getsize(os.path.join(WEB, 'app.js')), 'bytes')
    bust_cache()


def bust_cache():
    """Tag app.js/styles.css with ?v=<VERSION> so a version bump always forces a fresh fetch (iOS home-screen apps cache hard)."""
    ver = re.search(r"VERSION = '([^']+)'", open(os.path.join(ROOT, 'rackrec', 'server.py'), encoding='utf-8').read()).group(1)
    p = os.path.join(WEB, 'index.html')
    # newline='' keeps the file's own line endings: the file is CRLF in the repo and must stay that way (a whole-file diff otherwise)
    html = open(p, encoding='utf-8', newline='').read()
    new = re.sub(r'(href="/?styles\.css)(\?v=[^"]*)?"', rf'\1?v={ver}"', html)
    new = re.sub(r'(src="/?app\.js)(\?v=[^"]*)?"', rf'\1?v={ver}"', new)
    if new != html:
        open(p, 'w', encoding='utf-8', newline='').write(new)
        print('cache-bust: ?v=' + ver)
    bust_sw(ver)
    stamp_build(ver)


def stamp_build(ver):
    """the version of the build goes into the bundle: the client compares it with the server and reloads if they differ"""
    p = os.path.join(WEB, 'app.js')
    js = open(p, encoding='utf-8', newline='').read()
    js = re.sub(r"^window\.RR_BUILD='[^']*';?\n", '', js)
    open(p, 'w', encoding='utf-8', newline='').write("window.RR_BUILD='" + ver + "';\n" + js)
    print('build: version ' + ver)


def bust_sw(ver):
    """the service worker keeps the cache under the version name: it must know the current one"""
    p = os.path.join(WEB, 'sw.js')
    if not os.path.exists(p):
        return
    js = open(p, encoding='utf-8', newline='').read()
    new = re.sub(r"const VERSION = '[^']*'", "const VERSION = '" + ver + "'", js)
    if new != js:
        open(p, 'w', encoding='utf-8', newline='').write(new)
        print('sw.js: version ' + ver)


if __name__ == '__main__':
    sys.exit(main())
