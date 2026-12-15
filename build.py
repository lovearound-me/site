#!/usr/bin/env python3
"""
build.py — builds the translated pages of lovearound.me into public/.

The pages are written once, in src/, with {{section.key}} where text goes; the
text of each language is in i18n/<lang>.json. Every language must have the
same keys, and every key must be used: the build stops otherwise.

  src/index.html      → public/<lang>/index.html for every language,
                        public/index.html (the default language) and
                        public/localized/<lang>/index.html for the others.
                        Firebase Hosting's i18n (firebase.json) serves "/"
                        from localized/ by the browser's Accept-Language, or
                        by the firebase-language-override cookie the language
                        menu sets; anyone else gets the default.
  src/i/index.html    → public/<lang>/i/index.html for every language and
                        public/i/index.html (INVITE_DEFAULT). /<lang>/i/<code>
                        and /i/<code> are rewrites (firebase.json); the
                        language is in the link so that link previews, which
                        run no JS, come out in it. A person on /i/ is sent to
                        their browser's language by the page itself.
  src/signin/...      → public/login/index.html, the sign-in's address, and
                        public/signin/index.html, the same page for the apps
                        already out: one page for all languages.
                        {{@strings}} embeds the page's section of every
                        dictionary and /lang.js picks one in the browser.
                        /login/devices (a device's code) is a redirect to the
                        web app (firebase.json).
  src/confirm/email/  → public/confirm/email/index.html, where the links in Firebase's
                        emails lead (confirm the address, a new password):
                        one page for all languages too.

{{>name}} in a template is src/_name, put in before the texts: the landing
page and the invite share their styles and the platform animation this way.

Docs (public/docs) are English only and not built. No dependencies; the
publish script runs this before every deploy.
"""
import json
import re
import shutil
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
SRC, I18N, OUT = SITE / "src", SITE / "i18n", SITE / "public"
ORIGIN = "https://lovearound.me"
APP = "https://app.lovearound.me"  # the web app; phones and tablets get it instead of the downloads

LANGS = ["es", "en", "pt", "de", "fr", "it", "pl", "tr", "uk", "be", "ru", "id", "ko", "zh"]  # the first one is the default
NAMES = {"es": "Español", "en": "English", "pt": "Português", "de": "Deutsch", "fr": "Français",
         "it": "Italiano", "pl": "Polski", "tr": "Türkçe", "uk": "Українська", "be": "Беларуская",
         "ru": "Русский", "id": "Bahasa Indonesia", "ko": "한국어", "zh": "中文"}
LOCALES = {"es": "es_ES", "en": "en_US", "pt": "pt_BR", "de": "de_DE", "fr": "fr_FR", "it": "it_IT",
           "pl": "pl_PL", "tr": "tr_TR", "uk": "uk_UA", "be": "be_BY", "ru": "ru_RU", "id": "id_ID",
           "ko": "ko_KR", "zh": "zh_CN"}

# Sections that belong to the client-side pages, and the page each one is for.
CLIENT_PAGES = {"signin": "signin/index.html", "email": "confirm/email/index.html"}
# Texts a client-side page takes from another section, so they are written once.
CLIENT_BORROWS = {"email": ["signin.password_hint", "signin.short_password", "signin.weak_password",
                            "signin.offline", "signin.disabled"]}
# Where else a client-side page is served: /signin stays for the apps already out.
CLIENT_ALSO = {"signin/index.html": ["login/index.html"]}

# The invite page: once per language, and at /i/ in this one.
INVITE, INVITE_DEFAULT = "i/index.html", "en"


# Everything build.py writes, removed first so a dropped language leaves nothing.
GENERATED = ["index.html", "localized", "i", "signin", "login", "confirm", *LANGS]

PLACEHOLDER = re.compile(r"\{\{\s*([@\w.]+)\s*\}\}")
PARTIAL = re.compile(r"\{\{>\s*([\w.-]+)\s*\}\}")


def template(rel):
    """A page from src/, with its {{>name}} partials put in."""
    def part(m):
        path = SRC / f"_{m.group(1)}"
        if not path.exists():
            sys.exit(f"src/{rel}: no src/_{m.group(1)}")
        return path.read_text(encoding="utf-8").rstrip("\n")
    return PARTIAL.sub(part, (SRC / rel).read_text(encoding="utf-8"))


def script_json(value):
    """JSON to put inside <script>: nothing in it can close the tag."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        else:
            out[key] = v
    return out


def load():
    dicts = {}
    for lang in LANGS:
        with open(I18N / f"{lang}.json", encoding="utf-8") as f:
            dicts[lang] = json.load(f)
    keys = {lang: set(flatten(d)) for lang, d in dicts.items()}
    base = keys[LANGS[0]]
    errors = []
    for lang in LANGS[1:]:
        for k in sorted(base - keys[lang]):
            errors.append(f"{lang}.json: missing {k}")
        for k in sorted(keys[lang] - base):
            errors.append(f"{lang}.json: {k} is not in {LANGS[0]}.json")
    if errors:
        sys.exit("\n".join(errors))
    return dicts


# Typography for the landing page: no line break after a short preposition or
# conjunction, before a dash, inside a hyphenated word, or inside French
# quotes and before ; : ! ?. Only characters are added (NBSP, and WORD JOINER
# after a hyphen: Manrope has no U+2011, and a span would pick up the CSS of
# spans it lands in), so the text stays safe in attributes. Nothing is changed
# in <head> (title, link previews), inside tags in the text, or in <code>.
NBSP, WJ = "\u00a0", "\u2060"
SHORT_WORDS = {
    "ru": "а в во и к ко о об от до за из на не ни но по со с у".split(),
    "uk": "а в во і й к о об от до за із з зі на не ні але по у та".split(),
    "be": "а і й у ў ва з са за да на не ні па пра ад аб без але ці".split(),
    "pl": "a i o u w z we ze na do od po za że ku to nie dla".split(),
}
HYPHEN_LANGS = {"ru", "uk", "be"}


def typo_rules(lang):
    rules = [(re.compile(r" (?=[\u2014\u2013] )"), NBSP)]  # word<NBSP>— rest
    words = SHORT_WORDS.get(lang)
    if words:
        alt = "|".join(sorted(map(re.escape, words), key=len, reverse=True))
        rules.append((re.compile(rf"(?<![\w\u2060-])({alt}) (?=[\w«\"“(])", re.I), rf"\1{NBSP}"))
    if lang in HYPHEN_LANGS:
        rules.append((re.compile(r"(?<=\w)-(?=\w)"), "-" + WJ))
    if lang == "fr":
        rules.append((re.compile(r" (?=[;:!?»])"), NBSP))
        rules.append((re.compile(r"(?<=«) "), NBSP))
    def apply(text):
        for rx, rep in rules:
            text = rx.sub(rep, text)
        return text
    return apply


def typeset(value, apply, in_tag):
    if in_tag:
        return apply(value)
    out, code = [], 0
    for part in re.split(r"(<[^>]*>)", value):
        if part.startswith("<"):
            name = part[1:].split()[0].lower() if len(part) > 2 else ""
            code += name == "code"
            code -= name == "/code"
            out.append(part)
        else:
            out.append(part if code > 0 else apply(part))
    return "".join(out)


def render(template, strings, specials, used, where, typo=None):
    body = template.find("</head>")

    def sub(m):
        key = m.group(1)
        if key.startswith("@"):
            if key[1:] not in specials:
                sys.exit(f"{where}: unknown {{{{{key}}}}}")
            return specials[key[1:]]
        if key not in strings:
            sys.exit(f"{where}: no text for {{{{{key}}}}}")
        used.add(key)
        if typo is None or m.start() < body:
            return strings[key]
        before = template[:m.start()]
        return typeset(strings[key], typo, before.rfind("<") > before.rfind(">"))
    return PLACEHOLDER.sub(sub, template)


def lang_url(lang):
    return f"{ORIGIN}/{lang}"


def head(lang):
    """Canonical address, the other languages, and og:locale for one version."""
    lines = [f'<link rel="canonical" href="{lang_url(lang)}">']
    for other in LANGS:
        lines.append(f'<link rel="alternate" hreflang="{other}" href="{lang_url(other)}">')
    lines.append(f'<link rel="alternate" hreflang="x-default" href="{ORIGIN}/">')
    lines.append(f'<meta property="og:url" content="{lang_url(lang)}">')
    lines.append(f'<meta property="og:locale" content="{LOCALES[lang]}">')
    for other in LANGS:
        if other != lang:
            lines.append(f'<meta property="og:locale:alternate" content="{LOCALES[other]}">')
    return "\n".join(lines)


def lang_links(lang):
    def link(other):
        cur = ' aria-current="true"' if other == lang else ""
        return f'<a href="/{other}" hreflang="{other}" lang="{other}"{cur}>{NAMES[other]}</a>'
    return [link(other) for other in LANGS]


def lang_menu(lang, label):
    return (f'<details class="lang"><summary aria-label="{label}">{lang.upper()}'
            '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>'
            f'</summary><div class="lang-menu">{"".join(lang_links(lang))}</div></details>')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main():
    dicts = load()
    flat = {lang: flatten(d) for lang, d in dicts.items()}
    default = LANGS[0]
    used = set()

    for name in GENERATED:
        p = OUT / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()

    # The landing page, once per language.
    page_src = template("index.html")
    for lang in LANGS:
        strings = {k: v for k, v in flat[lang].items() if k.split(".")[0] not in CLIENT_PAGES}
        used.add("lang.label")
        page = render(page_src, strings, {
            "lang": lang,
            "home": f"/{lang}",
            "app": APP,
            "head": head(lang),
            "langmenu": lang_menu(lang, strings["lang.label"]),
        }, used, f"src/index.html ({lang})", typo_rules(lang))
        write(OUT / lang / "index.html", page)
        if lang == default:
            write(OUT / "index.html", page)
        else:
            write(OUT / "localized" / lang / "index.html", page)

    # The invite page, once per language, and at /i/ in INVITE_DEFAULT.
    page_src = template(INVITE)
    for lang in LANGS:
        strings = {k: v for k, v in flat[lang].items() if k.split(".")[0] not in CLIENT_PAGES}
        page = render(page_src, strings, {
            "lang": lang,
            "home": f"/{lang}",
            "app": APP,
            "langs": script_json(LANGS),
            "strings": script_json(dicts[lang]["invite"]),
        }, used, f"src/{INVITE} ({lang})", typo_rules(lang))
        write(OUT / lang / INVITE, page)
        if lang == INVITE_DEFAULT:
            write(OUT / INVITE, page)
    used.update(k for k in flat[default] if k.startswith("invite."))

    # The sign-in and email pages: every language in one page.
    for section, rel in CLIENT_PAGES.items():
        page_src = template(rel)
        borrowed = CLIENT_BORROWS.get(section, [])
        table = {lang: {**dicts[lang][section], **{k.split(".")[1]: flat[lang][k] for k in borrowed}} for lang in LANGS}
        strings = {k: v for k, v in flat[default].items() if k.startswith(section + ".")}
        page = render(page_src, strings, {
            "lang": default,
            "strings": script_json(table),
        }, set(), f"src/{rel}")
        for out in [rel, *CLIENT_ALSO.get(rel, [])]:
            write(OUT / out, page)
        used.update(k for k in flat[default] if k.startswith(section + "."))

    unused = sorted(set(flat[default]) - used)
    if unused:
        sys.exit("never used in src/: " + ", ".join(unused))
    print(f"built {', '.join(LANGS)} → {OUT.relative_to(SITE.parent)}")


if __name__ == "__main__":
    main()
