// README conformance. Each rule is one function of the parsed README, the manifest and the repo on disk, and says
// what to change when it fails. Rules are structural; the words are the author's.
use crate::manifest::{Kind, Manifest};
use std::path::Path;

pub struct Doc {
    pub lines: Vec<String>,
}

#[derive(Debug, Clone)]
pub struct Block {
    pub lang: String,
    pub body: String,
    /// The `##` section the block sits in, lowercased.
    pub section: String,
}

#[derive(Clone, Copy, PartialEq)]
enum Line {
    Prose,
    /// An opening or closing code fence.
    Fence,
    Code,
    /// Inside or on an HTML comment; GitHub does not show it.
    Comment,
}

impl Doc {
    pub fn new(text: &str) -> Doc {
        Doc { lines: text.lines().map(str::to_string).collect() }
    }

    /// What each line is, as GitHub renders it: fenced code, an HTML comment, or prose. A line that holds a whole
    /// comment and text besides stays prose.
    fn kinds(&self) -> Vec<Line> {
        let mut out = Vec::with_capacity(self.lines.len());
        let mut fence: Option<String> = None;
        let mut comment = false;
        for l in &self.lines {
            let t = l.trim_start();
            if let Some(f) = &fence {
                let closes =
                    t.starts_with(f.as_str()) && t.trim_start_matches(f.chars().next().unwrap()).trim().is_empty();
                out.push(if closes { Line::Fence } else { Line::Code });
                if closes {
                    fence = None;
                }
                continue;
            }
            if comment {
                comment = !l.contains("-->");
                out.push(Line::Comment);
                continue;
            }
            if t.starts_with("```") || t.starts_with("~~~") {
                let ch = t.chars().next().unwrap();
                fence = Some(t.chars().take_while(|c| *c == ch).collect());
                out.push(Line::Fence);
                continue;
            }
            if let Some(rest) = t.strip_prefix("<!--") {
                match rest.find("-->") {
                    None => {
                        comment = true;
                        out.push(Line::Comment);
                    }
                    Some(e) if rest[e + 3..].trim().is_empty() => out.push(Line::Comment),
                    Some(_) => out.push(Line::Prose),
                }
                continue;
            }
            out.push(Line::Prose);
        }
        out
    }

    /// Lines GitHub shows as prose (not code, not comments), with their index.
    fn prose(&self) -> Vec<(usize, &str)> {
        self.kinds()
            .into_iter()
            .zip(&self.lines)
            .enumerate()
            .filter(|(_, (k, _))| *k == Line::Prose)
            .map(|(i, (_, l))| (i, l.as_str()))
            .collect()
    }

    /// `(level, text)` of an ATX heading line (up to three spaces of indent, closing hashes dropped).
    fn heading(l: &str) -> Option<(usize, String)> {
        let lead = l.len() - l.trim_start_matches(' ').len();
        if lead > 3 {
            return None;
        }
        let l = &l[lead..];
        let hashes = l.chars().take_while(|c| *c == '#').count();
        let rest = &l[hashes..];
        (hashes > 0 && hashes <= 6 && (rest.is_empty() || rest.starts_with([' ', '\t'])))
            .then(|| (hashes, rest.trim().trim_end_matches('#').trim().to_string()))
    }

    /// `(level, text)` of each ATX heading outside code and comments.
    pub fn headings(&self) -> Vec<(usize, String)> {
        self.prose().into_iter().filter_map(|(_, l)| Doc::heading(l)).collect()
    }

    /// For each line, the `##` section it sits in, lowercased; empty before the first one.
    fn sections(&self) -> Vec<String> {
        let mut cur = String::new();
        self.kinds()
            .into_iter()
            .zip(&self.lines)
            .map(|(k, l)| {
                if k == Line::Prose
                    && let Some((lvl, t)) = Doc::heading(l)
                    && lvl <= 2
                {
                    cur = if lvl == 2 { t.to_lowercase() } else { String::new() };
                }
                cur.clone()
            })
            .collect()
    }

    pub fn blocks(&self) -> Vec<Block> {
        let kinds = self.kinds();
        let sections = self.sections();
        let mut out = Vec::new();
        let mut cur: Option<Block> = None;
        for (i, l) in self.lines.iter().enumerate() {
            match (kinds[i], cur.take()) {
                (Line::Fence, None) => {
                    let t = l.trim_start();
                    let ch = t.chars().next().unwrap();
                    let lang = t.trim_start_matches(ch).split_whitespace().next().unwrap_or("").to_lowercase();
                    cur = Some(Block { lang, body: String::new(), section: sections[i].clone() });
                }
                (Line::Fence, Some(b)) => out.push(b),
                (Line::Code, Some(mut b)) => {
                    b.body.push_str(l);
                    b.body.push('\n');
                    cur = Some(b);
                }
                (_, b) => cur = b,
            }
        }
        out
    }

    /// Text of every `src`, `srcset` and markdown link or image target.
    fn targets(&self) -> Vec<String> {
        let mut out = Vec::new();
        for (_, l) in self.prose() {
            for attr in ["src=\"", "srcset=\"", "href=\""] {
                let mut rest = l;
                while let Some(i) = rest.find(attr) {
                    rest = &rest[i + attr.len()..];
                    if let Some(j) = rest.find('"') {
                        out.push(rest[..j].to_string());
                        rest = &rest[j..];
                    }
                }
            }
            let mut rest = l;
            while let Some(i) = rest.find("](") {
                rest = &rest[i + 2..];
                if let Some(j) = rest.find(')') {
                    out.push(rest[..j].split_whitespace().next().unwrap_or("").to_string());
                    rest = &rest[j..];
                }
            }
        }
        out
    }
}

pub struct Finding {
    pub rule: &'static str,
    pub msg: String,
}

fn f(rule: &'static str, msg: impl Into<String>) -> Finding {
    Finding { rule, msg: msg.into() }
}

const SECTIONS_RUNNABLE: [&str; 4] = ["Quickstart", "What it does", "What it does not do", "Help and feedback"];
const SECTIONS_OTHER: [&str; 1] = ["Help and feedback"];

// Words that sell instead of saying. A stranger trusts the README that tells them what happens.
const HYPE: [&str; 12] = [
    "blazing",
    "revolutionary",
    "effortless",
    "seamless",
    "supercharge",
    "game-chang",
    "next-gen",
    "cutting-edge",
    "world-class",
    "lightning-fast",
    "magic",
    "unleash",
];

fn is_emoji(c: char) -> bool {
    matches!(c as u32, 0x1F000..=0x1FAFF | 0x2600..=0x27BF | 0x2B00..=0x2BFF | 0xFE0F)
}

pub fn banner_html(m: &Manifest) -> String {
    format!(
        "<picture>\n  <source media=\"(prefers-color-scheme: dark)\" srcset=\".github/readme/banner-dark.svg\">\n  <img alt=\"{}\" src=\".github/readme/banner-light.svg\" width=\"100%\">\n</picture>",
        crate::svg::esc(&format!("{}: {}", m.name, m.promise))
    )
}

pub fn demo_html(m: &Manifest) -> Option<String> {
    if let Some(img) = &m.demo_image {
        return Some(format!(
            "<img alt=\"{}\" src=\"{}\" width=\"100%\">",
            crate::svg::esc(m.demo_title.as_deref().unwrap_or("Demo")),
            img
        ));
    }
    (!m.demo_steps.is_empty() || m.demo_transcript.is_some()).then(|| {
        format!(
            "<picture>\n  <source media=\"(prefers-color-scheme: dark)\" srcset=\".github/readme/demo-dark.svg\">\n  <img alt=\"{}\" src=\".github/readme/demo-light.svg\">\n</picture>",
            crate::svg::esc(&format!("Terminal recording: {}", m.demo_title.as_deref().unwrap_or(&m.name)))
        )
    })
}

pub fn check(doc: &Doc, m: &Manifest, repo: &Path) -> Vec<Finding> {
    let mut out = Vec::new();
    // What GitHub shows: code and comments are out, so a snippet pasted inside a fence or a comment does not count.
    let prose = doc.prose();
    let text = prose.iter().map(|(_, l)| *l).collect::<Vec<_>>().join("\n");

    // hero: the generated banner, first thing on the page, both themes.
    let first = prose.iter().map(|(_, l)| l.trim()).find(|l| !l.is_empty()).unwrap_or("");
    let opens = ["<picture>", "<a ", "<p>", "<p ", "<div>", "<div "].iter().any(|o| first.starts_with(o));
    if !opens {
        out.push(f("hero", "the README opens with the banner <picture> (`readme-kit snippet banner` prints it)"));
    }
    if !text.contains(&banner_html(m)) {
        out.push(f("hero", "the banner block differs from the generated one; paste `readme-kit snippet banner`"));
    }

    // promise: the manifest's one line is the first paragraph after the hero and badges.
    let promise_ok = prose
        .iter()
        .map(|(_, l)| l.trim())
        .filter(|l| !l.is_empty() && !l.starts_with('<') && !l.starts_with("[!["))
        .take_while(|l| Doc::heading(l).is_none())
        .next()
        .is_some_and(|l| l == m.promise || l == format!("**{}**", m.promise));
    if !promise_ok {
        out.push(f(
            "promise",
            format!("the first paragraph is the promise from readme.toml, verbatim: \"{}\"", m.promise),
        ));
    }

    // demo: runnable kinds show the thing working, drawn from a recording or a real screenshot.
    if m.kind.runnable() {
        match demo_html(m) {
            None => out.push(f("demo", "a tool or library shows a demo: add [[demo.step]] commands (recorded), demo.transcript (a kept real run) or demo.image (a screenshot of the running product)")),
            Some(h) if !text.contains(&h) => out.push(f("demo", "the demo block differs from the generated one; paste `readme-kit snippet demo`")),
            _ => {}
        }
    }

    // sections: the same order everywhere, so a stranger knows where to look.
    let heads: Vec<String> = doc.headings().into_iter().filter(|(l, _)| *l == 2).map(|(_, t)| t).collect();
    let want: &[&str] = if m.kind.runnable() { &SECTIONS_RUNNABLE } else { &SECTIONS_OTHER };
    let mut at = 0;
    for w in want {
        match heads.iter().skip(at).position(|h| h.eq_ignore_ascii_case(w)) {
            Some(p) => at += p + 1,
            None if heads.iter().any(|h| h.eq_ignore_ascii_case(w)) => {
                out.push(f("sections", format!("`## {w}` is out of order; the order is {}", want.join(", "))))
            }
            None => out.push(f("sections", format!("missing `## {w}`"))),
        }
    }

    // quickstart: commands a stranger pastes, which CI runs in a clean container.
    if m.kind.runnable() {
        let qs: Vec<Block> =
            doc.blocks().into_iter().filter(|b| b.section == "quickstart" && is_shell(&b.lang)).collect();
        if qs.is_empty() {
            out.push(f("quickstart", "`## Quickstart` has a ```sh block with the commands to paste"));
        }
        if m.quickstart_image.is_none() {
            out.push(f(
                "quickstart",
                "readme.toml names [quickstart] image: the clean container the quickstart is proven in",
            ));
        }
    }

    // help: a stranger can ask, report and see how a bug report should look.
    let help = section_text(doc, "help and feedback").to_lowercase();
    if !help.is_empty() && !help.contains("/issues") && !help.contains("/discussions") {
        out.push(f("help", "`## Help and feedback` links the repo's issues or discussions"));
    }

    // badges: every badge is a link to what it measures; none floats unlinked.
    // An <img> counts as linked while an <a href> is open around it, across lines.
    let mut open_links = 0usize;
    for (i, l) in &prose {
        let mut at = 0;
        while let Some(p) = next_tag(l, at) {
            let end = l[p..].find('>').map(|e| p + e + 1).unwrap_or(l.len());
            let tag = l[p..end].to_lowercase();
            if tag.starts_with("<a ") || tag == "<a>" {
                open_links += 1;
            } else if tag.starts_with("</a") {
                open_links = open_links.saturating_sub(1);
            } else if tag.starts_with("<img") && is_badge(&tag) && open_links == 0 {
                out.push(f(
                    "badges",
                    format!("line {}: a badge links to what it measures (wrap it in <a href>)", i + 1),
                ));
            }
            at = end;
        }
        // Markdown: `[![alt](img)](link)` is linked; a bare `![alt](badge)` is not.
        let mut at = 0;
        while let Some(p) = l[at..].find("![").map(|p| p + at) {
            let close = l[p..].find(')').map(|e| p + e + 1).unwrap_or(l.len());
            let linked = p > 0 && l[..p].ends_with('[') && l[close..].starts_with("](");
            if is_badge(&l[p..close]) && !linked {
                out.push(f("badges", format!("line {}: a markdown badge links to what it measures", i + 1)));
            }
            at = close;
        }
    }

    // words: no emoji in headings, no hype.
    for (_, h) in doc.headings() {
        if h.chars().any(is_emoji) {
            out.push(f("words", format!("heading \"{h}\" carries an emoji; headings are words")));
        }
    }
    let words = prose.iter().map(|(_, l)| plain_words(l)).collect::<Vec<_>>().join("\n");
    for w in HYPE {
        if words.contains(w) {
            out.push(f("words", format!("\"{w}\" sells instead of saying; say what happens")));
        }
    }

    // links: every relative target exists.
    for t in doc.targets() {
        if t.is_empty() || t.contains("://") || t.starts_with('#') || t.starts_with("mailto:") || t.starts_with("data:")
        {
            continue;
        }
        let path = t.split(['#', '?']).next().unwrap_or("");
        if !path.is_empty() && !repo.join(path.trim_start_matches('/')).exists() {
            out.push(f("links", format!("{t}: no such file in the repo")));
        }
    }

    if m.kind == Kind::Profile && !text.contains("hrabovskyi.online") {
        out.push(f("help", "the profile links the site"));
    }
    out
}

fn next_tag(l: &str, from: usize) -> Option<usize> {
    l[from..].find('<').map(|p| p + from)
}

fn is_badge(s: &str) -> bool {
    s.contains("shields.io") || s.contains("/badge.svg") || s.contains("badgen.net")
}

/// A prose line lowercased, without inline code, link targets, URLs or HTML tags: the words a reader reads.
fn plain_words(l: &str) -> String {
    let mut out = String::new();
    let mut code = false;
    let mut chars = l.chars().peekable();
    while let Some(c) = chars.next() {
        match c {
            '`' => code = !code,
            _ if code => {}
            '<' => {
                for d in chars.by_ref() {
                    if d == '>' {
                        break;
                    }
                }
            }
            ']' if chars.peek() == Some(&'(') => {
                for d in chars.by_ref() {
                    if d == ')' {
                        break;
                    }
                }
            }
            _ => out.push(c),
        }
    }
    out.split_whitespace().filter(|w| !w.contains("://")).collect::<Vec<_>>().join(" ").to_lowercase()
}

pub fn is_shell(lang: &str) -> bool {
    matches!(lang, "sh" | "bash" | "shell" | "console" | "zsh")
}

pub fn section_text(doc: &Doc, name: &str) -> String {
    let name = name.to_lowercase();
    let kinds = doc.kinds();
    let mut out = String::new();
    for ((l, sec), k) in doc.lines.iter().zip(doc.sections()).zip(kinds) {
        if sec == name && k != Line::Comment && !(k == Line::Prose && Doc::heading(l).is_some_and(|(lvl, _)| lvl == 2))
        {
            out.push_str(l);
            out.push('\n');
        }
    }
    out
}

/// The quickstart as one script: shell blocks of `## Quickstart` in order. In a `console` block only `$ ` lines are
/// commands; the rest is output.
pub fn quickstart_script(doc: &Doc) -> String {
    let mut s = String::from("set -euxo pipefail\n");
    for b in doc.blocks().into_iter().filter(|b| b.section == "quickstart" && is_shell(&b.lang)) {
        if b.lang == "console" {
            // A command ending in `\` goes on to the next line, which carries no prompt.
            let mut more = false;
            for l in b.body.lines() {
                let cmd = if more { Some(l) } else { l.strip_prefix("$ ") };
                if let Some(c) = cmd {
                    s.push_str(c);
                    s.push('\n');
                }
                more = cmd.is_some_and(|c| c.trim_end().ends_with('\\'));
            }
        } else {
            s.push_str(&b.body);
        }
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::manifest::parse;

    fn manifest(kind: &str) -> Manifest {
        parse(
            &format!("name = \"x\"\npromise = \"Does one thing.\"\nkind = \"{kind}\"\n[[demo.step]]\ncmd = \"x --help\"\n[quickstart]\nimage = \"debian\"\n"),
            "t",
        )
        .unwrap()
    }

    fn good(m: &Manifest) -> String {
        format!(
            "{}\n\n<p><a href=\"https://github.com/o/x/actions\"><img src=\"https://github.com/o/x/actions/workflows/ci.yml/badge.svg\"></a></p>\n\nDoes one thing.\n\n{}\n\n## Quickstart\n\n```sh\necho hi\n```\n\n## What it does\n\nA.\n\n## What it does not do\n\nB.\n\n## Help and feedback\n\n[Issues](https://github.com/o/x/issues)\n",
            banner_html(m),
            demo_html(m).unwrap()
        )
    }

    /// A repo on disk holding the generated files a README links to.
    fn repo() -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("readme-kit-test-{}", std::process::id()));
        std::fs::create_dir_all(d.join(".github/readme")).unwrap();
        for f in ["banner-light", "banner-dark", "demo-light", "demo-dark"] {
            std::fs::write(d.join(format!(".github/readme/{f}.svg")), "<svg/>").unwrap();
        }
        d
    }

    fn rules(text: &str, m: &Manifest) -> Vec<&'static str> {
        check(&Doc::new(text), m, &repo()).into_iter().map(|f| f.rule).collect()
    }

    #[test]
    fn conforming_readme_passes() {
        let m = manifest("tool");
        assert!(rules(&good(&m), &m).is_empty(), "{:?}", rules(&good(&m), &m));
    }

    #[test]
    fn hero_is_the_generated_banner_first_and_outside_code() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(rules(&g.replace("banner-dark.svg", "hero.svg"), &m), vec!["hero", "links"]);
        assert_eq!(rules(&format!("Intro.\n\n{g}"), &m), vec!["hero", "promise"]);
        assert_eq!(rules(&format!("<pre>x</pre>\n\n{g}"), &m), vec!["hero"]);
        let fenced = g.replacen("<picture>", "```html\n<picture>", 1).replacen("</picture>", "</picture>\n```", 1);
        assert!(rules(&fenced, &m).contains(&"hero"));
        assert!(rules(&format!("<!-- generated -->\n{g}"), &m).is_empty());
    }

    #[test]
    fn promise_is_the_first_paragraph_before_any_heading() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(rules(&g.replace("\nDoes one thing.\n", "\nDoes two things.\n"), &m), vec!["promise"]);
        assert_eq!(rules(&g.replace("\nDoes one thing.\n", "\n# x\n\nDoes one thing.\n"), &m), vec!["promise"]);
        assert!(rules(&g.replace("\nDoes one thing.\n", "\n<!-- note\nmore -->\nDoes one thing.\n"), &m).is_empty());
    }

    #[test]
    fn demo_is_the_generated_block() {
        let m = manifest("tool");
        assert_eq!(rules(&good(&m).replace("demo-dark.svg", "other.svg"), &m), vec!["demo", "links"]);
        let none = parse(
            "name = \"x\"\npromise = \"Does one thing.\"\nkind = \"tool\"\n[quickstart]\nimage = \"debian\"\n",
            "t",
        )
        .unwrap();
        assert!(rules(&good(&m), &none).contains(&"demo"));
    }

    #[test]
    fn sections_are_present_and_in_order() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(rules(&g.replace("## What it does not do", "## Limits"), &m), vec!["sections"]);
        let swapped = g
            .replace("## What it does not do", "## TMP")
            .replace("## What it does\n", "## What it does not do\n")
            .replace("## TMP", "## What it does");
        assert_eq!(rules(&swapped, &m), vec!["sections"]);
        assert_eq!(rules(&g.replace("## Help and feedback", "## Help and feedback ##"), &m), Vec::<&str>::new());
    }

    #[test]
    fn quickstart_has_a_shell_block() {
        let m = manifest("tool");
        assert_eq!(rules(&good(&m).replace("```sh\necho hi\n```", "Run it."), &m), vec!["quickstart"]);
    }

    #[test]
    fn help_links_issues_or_discussions_outside_comments() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(rules(&g.replace("/issues", "/wiki"), &m), vec!["help"]);
        assert_eq!(
            rules(
                &g.replace(
                    "[Issues](https://github.com/o/x/issues)",
                    "<!-- https://github.com/o/x/issues -->\nAsk me."
                ),
                &m
            ),
            vec!["help"]
        );
    }

    #[test]
    fn badges_are_linked() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(
            rules(&g.replace("<a href=\"https://github.com/o/x/actions\">", "").replace("</a></p>", "</p>"), &m),
            vec!["badges"]
        );
        // A second, unlinked badge after a linked one on the same line.
        assert_eq!(rules(&g.replace("</a></p>", "</a><img src=\"https://img.shields.io/x\"></p>"), &m), vec!["badges"]);
        assert_eq!(rules(&format!("{g}\n![v](https://img.shields.io/x)\n"), &m), vec!["badges"]);
        assert!(rules(&format!("{g}\n[![v](https://img.shields.io/x)](https://x.org)\n"), &m).is_empty());
    }

    #[test]
    fn words_no_emoji_headings_no_hype_in_prose() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(rules(&g.replace("## Quickstart", "## 🚀 Quickstart"), &m), vec!["sections", "quickstart", "words"]);
        assert_eq!(rules(&g.replace("A.", "A blazing fast thing."), &m), vec!["words"]);
        assert!(
            rules(&g.replace("A.", "Set `magic = 1`, see https://x.org/magic and [the doc](https://x.org/magic)."), &m)
                .is_empty()
        );
    }

    #[test]
    fn links_resolve_in_the_repo() {
        let m = manifest("tool");
        assert_eq!(rules(&format!("{}\n![x](docs/missing.png)\n", good(&m)), &m), vec!["links"]);
        assert!(rules(&format!("{}\n```md\n![x](docs/missing.png)\n```\n", good(&m)), &m).is_empty());
    }

    #[test]
    fn profile_links_the_site() {
        let m = manifest("profile");
        let text = format!(
            "{}\n\nDoes one thing.\n\n## Help and feedback\n\n[Issues](https://github.com/o/x/issues)\n",
            banner_html(&m)
        );
        assert_eq!(rules(&text, &m), vec!["help"]);
    }

    #[test]
    fn list_needs_only_help() {
        let m = manifest("list");
        let text = format!(
            "{}\n\nDoes one thing.\n\n## Help and feedback\n\n[Issues](https://github.com/o/x/issues)\n",
            banner_html(&m)
        );
        assert!(rules(&text, &m).is_empty());
    }

    #[test]
    fn quickstart_script_takes_console_prompts_only() {
        let d = Doc::new(
            "## Quickstart\n\n```console\n$ echo a\na\n```\n\n```sh\necho b\n```\n\n## Other\n\n```sh\necho c\n```\n",
        );
        assert_eq!(quickstart_script(&d), "set -euxo pipefail\necho a\necho b\n");
    }

    #[test]
    fn quickstart_script_follows_console_continuations() {
        let d = Doc::new("## Quickstart\n\n```console\n$ echo a \\\n  b\na b\n```\n");
        assert_eq!(quickstart_script(&d), "set -euxo pipefail\necho a \\\n  b\n");
    }
}
