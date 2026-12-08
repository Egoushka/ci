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

impl Doc {
    pub fn new(text: &str) -> Doc {
        Doc { lines: text.lines().map(str::to_string).collect() }
    }

    /// Lines outside fenced code, with their index.
    fn prose(&self) -> Vec<(usize, &str)> {
        let mut out = Vec::new();
        let mut fence: Option<String> = None;
        for (i, l) in self.lines.iter().enumerate() {
            let t = l.trim_start();
            if let Some(f) = &fence {
                if t.starts_with(f.as_str()) && t.trim_start_matches(f.chars().next().unwrap()).trim().is_empty() {
                    fence = None;
                }
                continue;
            }
            if t.starts_with("```") || t.starts_with("~~~") {
                let ch = t.chars().next().unwrap();
                fence = Some(t.chars().take_while(|c| *c == ch).collect());
                continue;
            }
            out.push((i, l.as_str()));
        }
        out
    }

    /// `(level, text)` of each ATX heading outside code.
    pub fn headings(&self) -> Vec<(usize, String)> {
        self.prose()
            .into_iter()
            .filter_map(|(_, l)| {
                let hashes = l.chars().take_while(|c| *c == '#').count();
                (hashes > 0 && hashes <= 6 && l[hashes..].starts_with(' ')).then(|| (hashes, l[hashes..].trim().trim_end_matches('#').trim().to_string()))
            })
            .collect()
    }

    pub fn blocks(&self) -> Vec<Block> {
        let mut out = Vec::new();
        let mut section = String::new();
        let mut cur: Option<(String, String, String)> = None; // fence, lang, body
        for l in &self.lines {
            let t = l.trim_start();
            if let Some((fence, lang, body)) = &mut cur {
                if t.starts_with(fence.as_str()) && t.trim_start_matches(fence.chars().next().unwrap()).trim().is_empty() {
                    out.push(Block { lang: lang.clone(), body: body.clone(), section: section.clone() });
                    cur = None;
                } else {
                    body.push_str(l);
                    body.push('\n');
                }
                continue;
            }
            if t.starts_with("```") || t.starts_with("~~~") {
                let ch = t.chars().next().unwrap();
                let fence: String = t.chars().take_while(|c| *c == ch).collect();
                let lang = t[fence.len()..].split_whitespace().next().unwrap_or("").to_lowercase();
                cur = Some((fence, lang, String::new()));
                continue;
            }
            if let Some(h) = l.strip_prefix("## ") {
                section = h.trim().to_lowercase();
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
    "blazing", "revolutionary", "effortless", "seamless", "supercharge", "game-chang", "next-gen", "cutting-edge",
    "world-class", "lightning-fast", "magic", "unleash",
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
        return Some(format!("<img alt=\"{}\" src=\"{}\" width=\"100%\">", crate::svg::esc(m.demo_title.as_deref().unwrap_or("Demo")), img));
    }
    (!m.demo_steps.is_empty() || m.demo_transcript.is_some()).then(|| {
        format!(
            "<picture>\n  <source media=\"(prefers-color-scheme: dark)\" srcset=\".github/readme/demo-dark.svg\">\n  <img alt=\"{}\" src=\".github/readme/demo-light.svg\" width=\"100%\">\n</picture>",
            crate::svg::esc(&format!("Terminal recording: {}", m.demo_title.as_deref().unwrap_or(&m.name)))
        )
    })
}

pub fn check(doc: &Doc, m: &Manifest, repo: &Path) -> Vec<Finding> {
    let mut out = Vec::new();
    let text = doc.lines.join("\n");

    // hero: the generated banner, first thing on the page, both themes.
    let first = doc.lines.iter().map(|l| l.trim()).find(|l| !l.is_empty() && !l.starts_with("<!--")).unwrap_or("");
    if !first.starts_with("<picture>") && !first.starts_with("<a ") && !first.starts_with("<p") {
        out.push(f("hero", "the README opens with the banner <picture> (`readme-kit snippet banner` prints it)"));
    }
    if !text.contains(&banner_html(m)) {
        out.push(f("hero", "the banner block differs from the generated one; paste `readme-kit snippet banner`"));
    }

    // promise: the manifest's one line is the first paragraph after the hero and badges.
    let promise_ok = doc
        .prose()
        .iter()
        .map(|(_, l)| l.trim())
        .filter(|l| !l.is_empty() && !l.starts_with('<') && !l.starts_with("[!["))
        .find(|l| !l.starts_with('#'))
        .map(|l| l == m.promise || l == format!("**{}**", m.promise))
        .unwrap_or(false);
    if !promise_ok {
        out.push(f("promise", format!("the first paragraph is the promise from readme.toml, verbatim: \"{}\"", m.promise)));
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
            None if heads.iter().any(|h| h.eq_ignore_ascii_case(w)) => out.push(f("sections", format!("`## {w}` is out of order; the order is {}", want.join(", ")))),
            None => out.push(f("sections", format!("missing `## {w}`"))),
        }
    }

    // quickstart: commands a stranger pastes, which CI runs in a clean container.
    if m.kind.runnable() {
        let qs: Vec<Block> = doc.blocks().into_iter().filter(|b| b.section == "quickstart" && is_shell(&b.lang)).collect();
        if qs.is_empty() {
            out.push(f("quickstart", "`## Quickstart` has a ```sh block with the commands to paste"));
        }
        if m.quickstart_image.is_none() {
            out.push(f("quickstart", "readme.toml names [quickstart] image: the clean container the quickstart is proven in"));
        }
    }

    // help: a stranger can ask, report and see how a bug report should look.
    let help = section_text(doc, "help and feedback").to_lowercase();
    if !help.is_empty() && !help.contains("/issues") && !help.contains("/discussions") {
        out.push(f("help", "`## Help and feedback` links the repo's issues or discussions"));
    }

    // badges: every badge is a link to what it measures; none floats unlinked.
    for (i, l) in doc.prose() {
        let mut rest = l;
        while let Some(p) = rest.find("<img") {
            let tag_end = rest[p..].find('>').map(|e| p + e).unwrap_or(rest.len());
            let tag = &rest[p..tag_end];
            let badge = tag.contains("shields.io") || tag.contains("/badge.svg") || tag.contains("badgen.net");
            if badge && !rest[..p].contains("<a ") {
                out.push(f("badges", format!("line {}: a badge links to what it measures (wrap it in <a href>)", i + 1)));
            }
            rest = &rest[tag_end..];
        }
        if l.contains("[![") && !l.contains("](http") {
            out.push(f("badges", format!("line {}: a markdown badge links to what it measures", i + 1)));
        }
    }

    // words: no emoji in headings, no hype.
    for (_, h) in doc.headings() {
        if h.chars().any(is_emoji) {
            out.push(f("words", format!("heading \"{h}\" carries an emoji; headings are words")));
        }
    }
    let lower = doc.prose().iter().map(|(_, l)| l.to_lowercase()).collect::<Vec<_>>().join("\n");
    for w in HYPE {
        if lower.contains(w) {
            out.push(f("words", format!("\"{w}\" sells instead of saying; say what happens")));
        }
    }

    // links: every relative target exists.
    for t in doc.targets() {
        if t.is_empty() || t.contains("://") || t.starts_with('#') || t.starts_with("mailto:") || t.starts_with("data:") {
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

pub fn is_shell(lang: &str) -> bool {
    matches!(lang, "sh" | "bash" | "shell" | "console" | "zsh")
}

pub fn section_text(doc: &Doc, name: &str) -> String {
    let mut inside = false;
    let mut out = String::new();
    for l in &doc.lines {
        if let Some(h) = l.strip_prefix("## ") {
            inside = h.trim().eq_ignore_ascii_case(name);
            continue;
        }
        if inside {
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
            for l in b.body.lines() {
                if let Some(c) = l.strip_prefix("$ ") {
                    s.push_str(c);
                    s.push('\n');
                }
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
    fn each_broken_rule_is_named() {
        let m = manifest("tool");
        let g = good(&m);
        assert_eq!(rules(&g.replace("Does one thing.\n\n<picture>", "Does two things.\n\n<picture>"), &m), vec!["promise"]);
        assert_eq!(rules(&g.replace("## What it does not do", "## Limits"), &m), vec!["sections"]);
        assert_eq!(rules(&g.replace("```sh\necho hi\n```", "Run it."), &m), vec!["quickstart"]);
        assert_eq!(rules(&g.replace("## Quickstart", "## 🚀 Quickstart"), &m), vec!["sections", "quickstart", "words"]);
        assert_eq!(rules(&g.replace("A.", "A blazing fast thing."), &m), vec!["words"]);
        assert_eq!(rules(&g.replace("<a href=\"https://github.com/o/x/actions\">", ""), &m), vec!["badges"]);
        assert_eq!(rules(&g.replace("/issues", "/wiki"), &m), vec!["help"]);
        assert_eq!(rules(&format!("{g}\n![x](docs/missing.png)\n"), &m), vec!["links"]);
        assert!(rules(&g.replace("banner-dark.svg", "hero.svg"), &m).contains(&"hero"));
    }

    #[test]
    fn list_needs_only_help() {
        let m = manifest("list");
        let text = format!("{}\n\nDoes one thing.\n\n## Help and feedback\n\n[Issues](https://github.com/o/x/issues)\n", banner_html(&m));
        assert!(rules(&text, &m).is_empty());
    }

    #[test]
    fn quickstart_script_takes_console_prompts_only() {
        let d = Doc::new("## Quickstart\n\n```console\n$ echo a\na\n```\n\n```sh\necho b\n```\n\n## Other\n\n```sh\necho c\n```\n");
        assert_eq!(quickstart_script(&d), "set -euxo pipefail\necho a\necho b\n");
    }
}
